// Instala de verdad en Windows, actualiza desde la app y desinstala.
//   node instalador/probar.mjs <carpeta con los dos instaladores y la clave>
// Los instaladores se compilan con e2e/tauri.e2e.json (puerto de depuración) y
// buscan las versiones nuevas en este equipo.
import { execFileSync, spawn, spawnSync } from "node:child_process";
import { createReadStream, existsSync, mkdirSync, readdirSync, readFileSync, statSync, writeFileSync } from "node:fs";
import { createServer } from "node:http";
import { join, resolve } from "node:path";
import { chromium } from "playwright-core";
import { manifest } from "./manifiesto.mjs";

const folder = resolve(process.argv[2]);
const out = resolve("e2e/out");
mkdirSync(out, { recursive: true });
const setups = readdirSync(folder).filter((name) => name.endsWith("-setup.exe")).sort();
const [before, after] = setups.map((name) => ({
  file: join(folder, name), name, version: name.split("_")[1],
  signature: readFileSync(join(folder, `${name}.sig`), "utf8"),
}));
const pubkey = readFileSync(join(folder, "clave.pub"), "utf8").trim();

const local = process.env.LOCALAPPDATA;
const home = join(local, "QuickSnap");
const data = join(local, "com.quicksnap.prototipo");
const models = join(process.env.APPDATA, "QuickSnap", "models");
const exe = join(home, "quicksnap-prototipo.exe");
const sleep = (ms) => new Promise((done) => setTimeout(done, ms));
const powershell = (command) =>
  execFileSync("powershell", ["-NoProfile", "-Command", command], { encoding: "utf8" }).trim();

let failures = 0;
function check(ok, what) {
  console.log(`${ok ? "ok   " : "FALLA"} ${what}`);
  if (!ok) failures++;
}
async function until(what, test, timeout = 30000) {
  const end = Date.now() + timeout;
  for (;;) {
    const value = await Promise.resolve().then(test).catch(() => null);
    if (value) return value;
    if (Date.now() > end) throw new Error(`Tiempo agotado: ${what}`);
    await sleep(250);
  }
}

/** Los programas abiertos de la carpeta de instalación, con su número de proceso. */
const running = () => powershell(
  `Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -like '${home}\\*' } | ForEach-Object { "$($_.Name)=$($_.ProcessId)" }`,
).split(/\r?\n/).filter(Boolean);
const registered = (name) => powershell(
  `(Get-ItemProperty 'HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\QuickSnap' -ErrorAction SilentlyContinue).${name}`);
const autostart = () => powershell(
  `(Get-ItemProperty 'HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Run' -ErrorAction SilentlyContinue).'QuickSnap Prototipo'`);
const installed = () => ["quicksnap-prototipo.exe", "isla.exe", "motor/motor.exe", "corrector/runtime/bin/java.exe", "uninstall.exe"]
  .filter((name) => !existsSync(join(home, name)));

async function connect() {
  const browser = await until("conectar con la app", () => chromium.connectOverCDP("http://127.0.0.1:9222"), 90000);
  const main = await until("la ventana principal", async () => {
    for (const page of browser.contexts().flatMap((c) => c.pages())) {
      const label = await page.evaluate(() => window.__TAURI_INTERNALS__.metadata.currentWindow.label).catch(() => "");
      if (label === "main") return page;
    }
  }, 60000);
  await main.locator("h1").waitFor();
  return { browser, main, invoke: (...args) => main.evaluate((args) => window.__TAURI_INTERNALS__.invoke(...args), args) };
}
/** Abre el motor de texto y lo deja abierto. */
const wakeEngine = ({ main }) => main.evaluate(() => window.__TAURI_INTERNALS__.invoke("text_engine", new Uint8Array(0), {
  headers: { request: JSON.stringify({ cmd: "ping" }) },
}).then(() => true));

// El «GitHub» de la prueba.
let answer = null;
const server = createServer((request, response) => {
  if (request.url === "/latest.json") {
    response.statusCode = answer ? 200 : 404;
    return response.end(answer ? JSON.stringify(answer) : "");
  }
  const found = [before, after].find((s) => request.url === `/${s.name}`);
  response.setHeader("Content-Length", statSync(found.file).size);
  createReadStream(found.file).pipe(response);
}).listen(8765, "127.0.0.1");

try {
  console.log(`dato  ${setups.map((n) => `${n}: ${Math.round(statSync(join(folder, n)).size / 1048576)} MB`).join(" · ")}`);

  // --- instalar ----------------------------------------------------------
  let begun = Date.now();
  const install = spawnSync(before.file, ["/S"]);
  console.log(`dato  instalar: ${Math.round((Date.now() - begun) / 1000)} s`);
  check(install.status === 0 && !installed().length, `instala (${install.status}) ${installed()}`);
  // El equipo de la prueba ya es administrador: lo que vale es lo que el instalador declara.
  check(readFileSync(before.file).subarray(0, 1 << 20).includes('requestedExecutionLevel level="asInvoker"'), "no pide permisos de administrador");
  check(registered("DisplayVersion") === before.version, `Windows la apunta como ${registered("DisplayVersion")}`);
  const shortcut = join(process.env.APPDATA, "Microsoft/Windows/Start Menu/Programs/QuickSnap.lnk");
  check(existsSync(shortcut), "sale en el menú Inicio");

  spawn(exe, [], { stdio: "ignore", detached: true }).unref();
  let app = await connect();
  let status = await app.invoke("update_status");
  check(status.current === before.version && status.unavailable === null && !status.updated, `abre la ${status.current}`);
  await app.invoke("settings_set", { change: { autostart: true, historyLimit: 25 } });
  check(autostart().includes(exe), "el arranque con Windows apunta a la instalada");
  check(await wakeEngine(app), "el motor instalado responde");
  const old = await until("la isla y el motor", () => {
    const names = running();
    return names.some((n) => n.startsWith("isla")) && names.some((n) => n.startsWith("motor")) && names;
  });
  writeFileSync(join(home, "motor", "_internal", "de-otra-version.txt"), "");

  // --- buscar y actualizar -------------------------------------------------
  status = await app.invoke("update_check");
  check(/publicada/.test(status.error ?? ""), `sin nada publicado: ${status.error}`);
  const release = (setup, version, signature) => manifest({
    version, notes: "Lo nuevo.", url: `http://127.0.0.1:8765/${setup.name}`, signature, pubkey,
  });
  const rejects = async (what, offer) => {
    answer = offer;
    status = await app.invoke("update_check");
    check(status.version === offer.version, `encuentra la ${status.version}`);
    await app.invoke("update_install");
    status = await app.invoke("update_status");
    check(/firma/.test(status.error ?? "") && status.percent === null && registered("DisplayVersion") === before.version,
      `rechaza ${what}: ${status.error}`);
  };
  await rejects("la firma de otro archivo", release(after, after.version, before.signature));
  await rejects("una versión vieja anunciada como nueva", release(before, "0.9.5", before.signature));

  answer = release(after, after.version, after.signature);
  await app.main.getByRole("button", { name: "Ajustes" }).click();
  await app.main.getByText(`Versión ${before.version}`).waitFor();
  await app.invoke("update_check");
  await app.main.getByRole("button", { name: /Volver/ }).click();
  await app.main.getByText(`Hay una versión nueva: ${after.version}`).waitFor();
  await app.main.screenshot({ path: join(out, "instalador-aviso.png") });
  begun = Date.now();
  await app.main.getByRole("button", { name: /Actualizar|Reintentar/ }).click();
  await until("que la app se cierre", () => !running().includes(old.find((n) => n.startsWith("quicksnap"))), 120000);
  await sleep(1500);
  const flags = ["-NoProfile", "-ExecutionPolicy", "Bypass", "-File", resolve("e2e/windows.ps1")];
  execFileSync("powershell", [...flags, "-Action", "screen", "-Path", join(out, "instalador-progreso.png")]);
  await until("la versión nueva", () => registered("DisplayVersion") === after.version && !installed().length
    && running().some((n) => n.startsWith("quicksnap")), 180000);
  app = await connect();
  console.log(`dato  actualizar, hasta verla abierta: ${Math.round((Date.now() - begun) / 1000)} s`);
  status = await app.invoke("update_status");
  check(status.current === after.version && status.updated, `se vuelve a abrir sola y es la ${status.current}`);
  await app.main.getByText(`se actualizó a la versión ${after.version}`).waitFor({ timeout: 5000 });
  await app.main.screenshot({ path: join(out, "instalador-actualizada.png") });
  check(!running().some((n) => old.includes(n)), "no queda abierto nada de la anterior");
  check(!existsSync(join(home, "motor", "_internal", "de-otra-version.txt")), "no quedan restos de la anterior");
  const settings = await app.invoke("settings_get");
  check(settings.historyLimit === 25 && settings.autostart, "conserva los ajustes");
  check(await wakeEngine(app), "el motor nuevo responde");
  status = await app.invoke("update_check");
  check(status.version === null && status.checked, "ya no anuncia ninguna");

  // --- desinstalar, con todo abierto ------------------------------------
  mkdirSync(join(models, "prueba"), { recursive: true });
  spawnSync(join(home, "uninstall.exe"), ["/S"]);
  await until("que se desinstale", () => !existsSync(home) && !registered("DisplayVersion"), 60000).catch(() => null);
  check(!existsSync(home), `no deja nada en su carpeta ${existsSync(home) ? readdirSync(home) : ""}`);
  check(!running().length && !registered("DisplayVersion") && !existsSync(shortcut) && !autostart(), "ni programas, ni accesos, ni el arranque");
  check(existsSync(data) && existsSync(models), "las capturas y los modelos se conservan");

  spawnSync(after.file, ["/S"]);
  check(!installed().length, "se puede volver a instalar");
  spawnSync(join(home, "uninstall.exe"), ["/S", "/DELETEAPPDATA"]);
  await until("que se borren los datos", () => !existsSync(home) && !existsSync(data) && !existsSync(models), 60000).catch(() => null);
  check(!existsSync(data) && !existsSync(models), "si se pide, borra también los datos y los modelos");
} catch (error) {
  failures++;
  console.log(`FALLA ${error.stack}`);
  console.log(`dato  abiertos: ${running().join(", ")}`);
  const log = join(data, "registro.log");
  if (existsSync(log)) console.log(readFileSync(log, "utf8").split("\n").slice(-25).join("\n"));
  powershell(`Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -like '${home}\\*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }`);
}
server.close();
process.exit(failures ? 1 : 0);
