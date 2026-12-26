// Abre el ejecutable real en Windows y lo maneja con ratón y teclado del sistema.
import { execFileSync, spawn } from "node:child_process";
import { mkdirSync, readdirSync } from "node:fs";
import { homedir } from "node:os";
import { join, resolve } from "node:path";
import { chromium } from "playwright-core";

const exe = resolve("src-tauri/target/release/quicksnap-prototipo.exe");
const script = resolve("e2e/windows.ps1");
const out = resolve("e2e/out");
mkdirSync(out, { recursive: true });

const flags = ["-NoProfile", "-ExecutionPolicy", "Bypass", "-File", script];
const system = (action, args = {}) =>
  execFileSync("powershell", [
    ...flags, "-Action", action,
    ...Object.entries(args).flatMap(([name, value]) => [`-${name}`, String(value)]),
  ], { encoding: "utf8" }).trim();
const desktop = (name) => JSON.parse(system("screen", { Path: join(out, `${name}.png`) }));
const sleep = (ms) => new Promise((done) => setTimeout(done, ms));

let failures = 0;
function check(ok, what) {
  console.log(`${ok ? "ok   " : "FALLA"} ${what}`);
  if (!ok) failures++;
}
async function until(what, test, timeout = 15000) {
  const end = Date.now() + timeout;
  for (;;) {
    const value = await test().catch(() => null);
    if (value) return value;
    if (Date.now() > end) throw new Error(`Tiempo agotado: ${what}`);
    await sleep(200);
  }
}

const RED = { X: 100, Y: 100, X2: 300, Y2: 200 };
let app, target, browser;
try {
  target = spawn("powershell", [...flags, "-Action", "target",
    ...Object.entries(RED).flatMap(([n, v]) => [`-${n}`, String(v)])], { stdio: ["ignore", "pipe", "inherit"] });
  await new Promise((done, fail) => {
    target.stdout.once("data", done);
    target.once("exit", () => fail(new Error("No se abrió la ventana de prueba")));
  });

  // Necesita la variante compilada con `--config e2e/tauri.e2e.json`.
  app = spawn(exe, [], { stdio: "ignore" });
  browser = await until("conectar con WebView2", () => chromium.connectOverCDP("http://127.0.0.1:9222"), 40000);
  const pages = await until("las ventanas", async () => {
    const found = {};
    for (const page of browser.contexts().flatMap((c) => c.pages())) {
      const label = await page.evaluate(() => window.__TAURI_INTERNALS__.metadata.currentWindow.label);
      found[label] = page;
    }
    return found.main && found["overlay-0"] ? found : null;
  });
  const { main } = pages;
  const overlay = pages["overlay-0"];
  const errors = [];
  for (const page of [main, overlay]) {
    page.on("pageerror", (e) => errors.push(e.message));
    page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
  }
  const state = () => main.evaluate(() => window.__TAURI_INTERNALS__.invoke("state"));
  const shown = () => overlay.evaluate(() => {
    const image = document.querySelector(".shot");
    return image && image.complete && image.naturalWidth;
  });
  await main.locator("h1").waitFor();
  check((await state()).hotkeyError === null, "el atajo global se registró");

  // --- atajo, selección con el ratón y copiar -------------------------
  system("clear");
  system("hotkey");
  const width = await until("la selección tras el atajo", shown);
  await sleep(600);
  const screen = desktop("1-seleccion");
  check(width === screen.width, `el overlay muestra la pantalla (${width} de ${screen.width} px)`);
  // De la primera a la última columna de la ventana roja, ambas incluidas.
  system("drag", { X: RED.X, Y: RED.Y, X2: RED.X + RED.X2 - 1, Y2: RED.Y + RED.Y2 - 1 });
  await overlay.locator(".toolbar").waitFor({ timeout: 8000 });
  await sleep(400);
  desktop("2-region");
  system("enter");
  const report = await until("la captura copiada", async () => (await state()).reports.at(-1));
  check(!report.error, `sin error al copiar ${report.error ?? ""}`);
  check(report.width === RED.X2 && report.height === RED.Y2, `región de ${report.width}×${report.height}`);
  const copied = JSON.parse(system("clipboard"));
  check(copied.width === RED.X2 && copied.height === RED.Y2, `portapapeles ${copied.width}×${copied.height}`);
  check(copied.red === RED.X2 * RED.Y2, `recorte exacto: ${copied.red} de ${RED.X2 * RED.Y2} píxeles rojos`);

  // --- Escape cancela --------------------------------------------------
  system("hotkey");
  await until("la segunda selección", shown);
  await sleep(600);
  system("escape");
  await until("que Escape cierre", async () => !(await shown()), 5000);
  check((await state()).reports.length === 1, "Escape cancela sin capturar");

  // --- editor: anotar, copiar y guardar ---------------------------------
  target.kill();
  await main.getByRole("button", { name: "Editar" }).click();
  const canvas = main.locator(".paper canvas");
  await canvas.waitFor();
  await until("la imagen en el editor", () =>
    canvas.evaluate((c) => c.getContext("2d").getImageData(5, 5, 1, 1).data[0] === 255));
  await main.keyboard.press("k");
  const box = await canvas.boundingBox();
  await main.mouse.move(box.x + box.width * 0.25, box.y + box.height * 0.25);
  await main.mouse.down();
  await main.mouse.move(box.x + box.width * 0.75, box.y + box.height * 0.75, { steps: 5 });
  await main.mouse.up();
  system("clear");
  await main.getByRole("button", { name: "Copiar" }).click();
  await main.getByRole("status").waitFor();
  const edited = JSON.parse(system("clipboard"));
  check(edited.width === RED.X2 && edited.height === RED.Y2, `el editor copia ${edited.width}×${edited.height}`);
  check(edited.red > 0 && edited.red < RED.X2 * RED.Y2 * 0.8, `la anotación va en la copia (${edited.red} rojos)`);
  await main.screenshot({ path: join(out, "3-editor.png") });

  const folder = join(homedir(), "Pictures", "QuickSnap prototipo");
  await main.getByRole("button", { name: "Guardar" }).click();
  await until("el archivo guardado", async () => readdirSync(folder).some((f) => f.endsWith(".png")), 8000);
  check(true, "guarda un PNG en Imágenes");

  const { memoryMb, reports } = await state();
  console.log(`dato  capturar ${reports[0].captureMs} ms, selección visible ${reports[0].visibleMs} ms, memoria ${memoryMb} MB`);
  check(errors.length === 0, `sin errores en las ventanas ${errors.join(" | ")}`);
} catch (error) {
  failures++;
  console.log(`FALLA ${error.message}`);
  try { desktop("error"); } catch { /* sin escritorio no hay foto */ }
  console.log(`dato  la app ${app?.exitCode === null ? "sigue abierta" : `terminó con código ${app?.exitCode}`}`);
  try {
    console.log(execFileSync("powershell", ["-NoProfile", "-Command",
      "Get-CimInstance Win32_Process | Where-Object Name -match 'quicksnap|msedgewebview2' | " +
      "ForEach-Object { 'proc ' + $_.Name + ' :: ' + ($_.CommandLine -replace '.*(--remote-debugging-port=\\d+).*', '$1' -replace '^(.{120}).*', '$1') }; " +
      "Get-NetTCPConnection -State Listen -LocalPort 9222 -ErrorAction SilentlyContinue | " +
      "ForEach-Object { 'puerto 9222 escucha en ' + $_.LocalAddress }; exit 0"], { encoding: "utf8" }));
  } catch (problem) {
    console.log(`dato  sin lista de procesos: ${problem.message}`);
  }
} finally {
  await browser?.close().catch(() => undefined);
  app?.kill();
  target?.kill();
}
process.exit(failures ? 1 : 0);
