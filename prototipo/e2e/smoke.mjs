// Abre el ejecutable real en Windows y lo maneja con ratón y teclado del sistema.
import { execFileSync, spawn } from "node:child_process";
import { connect } from "node:net";
import { mkdirSync, readdirSync, readFileSync, rmSync, writeFileSync, existsSync } from "node:fs";
import { homedir } from "node:os";
import { join, resolve } from "node:path";
import { chromium } from "playwright-core";

const exe = resolve("src-tauri/target/release/quicksnap-prototipo.exe");
const script = resolve("e2e/windows.ps1");
const out = resolve("e2e/out");
mkdirSync(out, { recursive: true });
// En la prueba no se abre el navegador: la app apunta aquí lo que abriría.
const opened = join(out, "abiertos.txt");
rmSync(opened, { force: true });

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

/** Abre la ventana de prueba y espera a que esté en pantalla. */
async function open(area, text) {
  const args = Object.entries(area).flatMap(([n, v]) => [`-${n}`, String(v)]);
  if (text) args.push("-Text", text);
  const child = spawn("powershell", [...flags, "-Action", "target", ...args], {
    stdio: ["ignore", "pipe", "inherit"],
  });
  await new Promise((done, fail) => {
    child.stdout.once("data", done);
    child.once("exit", () => fail(new Error("No se abrió la ventana de prueba")));
  });
  // «lista» llega antes de que se pinte: se espera a verla en la pantalla.
  const expected = text ? "255,255,255" : "255,0,0";
  let color = "";
  await until("la ventana de prueba en pantalla", async () => {
    color = system("pixel", { X: area.X + 5, Y: area.Y + 5 });
    return color === expected;
  }, 30000).catch((error) => {
    console.log(`dato  en su sitio se ve el color ${color}`);
    throw error;
  });
  return child;
}
const errors = [];

/** Abre la app y se conecta a sus ventanas. */
async function start(args = []) {
  // Necesita la variante compilada con `--config e2e/tauri.e2e.json`.
  // El motor de texto se cierra a los 20 s sin uso (5 min fuera de la prueba).
  app = spawn(exe, args, { stdio: "ignore", env: { ...process.env, QUICKSNAP_ENGINE_IDLE_SECS: "20", QUICKSNAP_OPEN_LOG: opened } });
  browser = await until("conectar con WebView2", () => chromium.connectOverCDP("http://127.0.0.1:9222"), 40000);
  let seen = [];
  const pages = await until("las ventanas", async () => {
    const found = {};
    seen = [];
    for (const page of browser.contexts().flatMap((c) => c.pages())) {
      // Una página a medio cargar no debe ocultar a las demás.
      const label = await page
        .evaluate(() => window.__TAURI_INTERNALS__.metadata.currentWindow.label)
        .catch((error) => `error: ${error.message.split("\n")[0]}`);
      seen.push(`${page.url()} -> ${label}`);
      found[label] = page;
    }
    return found.main && found["overlay-0"] ? found : null;
  }, 60000).catch((error) => {
    console.log(`dato  páginas vistas: ${seen.join(" | ") || "ninguna"}`);
    throw error;
  });
  for (const page of [pages.main, pages["overlay-0"]]) {
    page.on("pageerror", (e) => errors.push(e.message));
    page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
  }
  return { main: pages.main, overlay: pages["overlay-0"] };
}
try {
  target = await open(RED);

  let { main, overlay } = await start();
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
  // Windows Server viene sin transparencias: se mira también el cristal que vería un equipo normal.
  const glass = await overlay.evaluate(async () => {
    const root = document.documentElement;
    const plain = root.hasAttribute("data-solid");
    const filter = () => getComputedStyle(document.querySelector(".toolbar .glass"), "::before").backdropFilter;
    const now = filter();
    root.removeAttribute("data-solid");
    const full = filter();
    root.toggleAttribute("data-solid", plain);
    const map = new Image();
    map.src = document.querySelector("feImage").getAttribute("href");
    return { plain, now, full, map: await map.decode().then(() => map.naturalWidth > 0, () => false) };
  });
  check(glass.full.startsWith("url(") && glass.map && (glass.now === "none") === glass.plain,
    `la barra es de cristal (${glass.plain ? "aquí opaca: Windows sin transparencias" : "con desenfoque"})`);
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

  // --- OCR y traducción con el motor de verdad ---------------------------
  const TEXT = { X: 100, Y: 100, X2: 700, Y2: 220 };
  target = await open(TEXT, "The weather is very nice today|and the garden looks beautiful");
  await main.getByRole("button", { name: /Volver/ }).click();
  system("hotkey");
  await until("la selección del texto", shown);
  await sleep(600);
  system("drag", { X: TEXT.X, Y: TEXT.Y, X2: TEXT.X + TEXT.X2 - 1, Y2: TEXT.Y + TEXT.Y2 - 1 });
  await overlay.locator(".toolbar").waitFor({ timeout: 8000 });
  system("enter");
  await until("la captura del texto", async () => (await state()).reports.length === 2);
  target.kill();
  await main.getByRole("button", { name: "Editar" }).click();
  await main.locator(".paper canvas").waitFor();
  await sleep(500);
  let started = Date.now();
  await main.keyboard.press("o");
  await main.locator(".textline").first().waitFor({ timeout: 90000 });
  console.log(`dato  primera lectura de texto: ${Date.now() - started} ms`);
  system("clear");
  await main.keyboard.press("Control+a");
  await main.keyboard.press("Control+c");
  const read = await until("el texto en el portapapeles", async () => system("clipboardtext"), 5000);
  check(/weather/i.test(read) && /garden/i.test(read), `el OCR lee: ${read.replace(/\s+/g, " ")}`);
  await main.screenshot({ path: join(out, "4-texto.png") });

  // La traducción en línea es de un tercero: si no contesta, no es un fallo de la app.
  started = Date.now();
  await main.getByRole("button", { name: "Traducir" }).click();
  const original = main.getByRole("button", { name: "Original" });
  await until("la traducción", async () =>
    (await original.count()) || !(await main.getByRole("button", { name: "Traducir" }).isDisabled()), 90000);
  if (await original.count()) {
    system("clear");
    await main.keyboard.press("o");
    await main.locator(".textline").first().waitFor({ timeout: 30000 });
    await main.keyboard.press("Control+a");
    await main.keyboard.press("Control+c");
    const translated = await until("la traducción copiada", async () => system("clipboardtext"), 5000);
    check(/jard[ií]n|tiempo|hoy/i.test(translated), `traduce (${Date.now() - started} ms): ${translated.replace(/\s+/g, " ")}`);
    const paragraph = await main.locator(".textline").first().boundingBox();
    await main.mouse.move(paragraph.x + paragraph.width / 2, paragraph.y + paragraph.height / 2);
    const tip = await main.getByRole("tooltip").innerText({ timeout: 5000 });
    check(/weather|garden/i.test(tip), "sobre la traducción se ve el original");
    await main.screenshot({ path: join(out, "5-traduccion.png") });
    const version = (name) => main.getByRole("button", { name, exact: true });
    await version("Original").click();
    await until("volver al original", async () => (await version("Original").getAttribute("aria-pressed")) === "true", 5000);
    await version("Traducción").click();
    await until("volver a la traducción", async () => (await version("Traducción").getAttribute("aria-pressed")) === "true", 5000);
    check(true, "alterna entre original y traducción");
  } else {
    console.log(`dato  sin traducción en línea: ${await main.getByRole("status").textContent().catch(() => "?")}`);
  }

  // --- censura automática ------------------------------------------------
  const SECRET = { X: 100, Y: 100, X2: 700, Y2: 220 };
  target = await open(SECRET, "Escribe a ana.perez@ejemplo.com|antes del viernes por favor");
  await main.getByRole("button", { name: /Volver/ }).click();
  system("hotkey");
  await until("la selección del correo", shown);
  await sleep(600);
  system("drag", { X: SECRET.X, Y: SECRET.Y, X2: SECRET.X + SECRET.X2 - 1, Y2: SECRET.Y + SECRET.Y2 - 1 });
  await overlay.locator(".toolbar").waitFor({ timeout: 8000 });
  system("enter");
  await until("la captura del correo", async () => (await state()).reports.length === 3);
  target.kill();
  await main.getByRole("button", { name: "Editar" }).click();
  await main.locator(".paper canvas").waitFor();
  await sleep(500);
  await main.getByRole("button", { name: "Censurar" }).click();
  await main.getByRole("status").filter({ hasText: /censurad|detectaron/ }).waitFor({ timeout: 60000 });
  await main.keyboard.press("o");
  await main.locator(".textline").first().waitFor({ timeout: 30000 });
  system("clear");
  await main.keyboard.press("Control+a");
  await main.keyboard.press("Control+c");
  const rest = await until("el texto que queda", async () => system("clipboardtext"), 5000);
  check(!/ejemplo|perez/i.test(rest) && /viernes/i.test(rest), `tras censurar solo se lee: ${rest.replace(/\s+/g, " ")}`);
  await main.screenshot({ path: join(out, "6-censura.png") });

  // --- traductor sin internet --------------------------------------------
  const panel = main.locator(".offline");
  await main.getByRole("button", { name: "Traductor…" }).click();
  await panel.locator("div").first().waitFor({ timeout: 30000 });
  const spanish = panel.locator("div").filter({ hasText: "Inglés → español" });
  if (await spanish.getByRole("button").count()) {
    const begun = Date.now();
    await spanish.getByRole("button").click();
    await until("la descarga del modelo", async () =>
      (await spanish.getByText("Descargado").count()) || (await panel.locator(".warning").count()), 240000);
    console.log(`dato  descarga del modelo: ${Math.round((Date.now() - begun) / 1000)} s`);
  }
  // La descarga es de un tercero; si llega, la traducción sin internet debe funcionar.
  if (await spanish.getByText("Descargado").count()) {
    check(true, "el modelo se descarga y pasa la verificación");
    await panel.getByRole("checkbox").check();
    await main.getByRole("button", { name: "Traductor…" }).click();
    await main.getByRole("button", { name: /Volver/ }).click();
    target = await open(TEXT, "The weather is very nice today|and the garden looks beautiful");
    system("hotkey");
    await until("la selección en inglés", shown);
    await sleep(600);
    system("drag", { X: TEXT.X, Y: TEXT.Y, X2: TEXT.X + TEXT.X2 - 1, Y2: TEXT.Y + TEXT.Y2 - 1 });
    await overlay.locator(".toolbar").waitFor({ timeout: 8000 });
    // Ya se ha leído texto hoy: la zona se va leyendo sola mientras se decide.
    await sleep(2500);
    system("clear");
    const asked = Date.now();
    await overlay.keyboard.press("t");
    await overlay.getByText("Texto copiado").waitFor({ timeout: 30000 });
    const took = Date.now() - asked;
    const ahead = system("clipboardtext");
    check(/weather/i.test(ahead), `lee una zona ya marcada en ${took} ms: ${ahead.replace(/\s+/g, " ")}`);
    await overlay.keyboard.press("Escape");
    system("enter");
    await until("la cuarta captura", async () => (await state()).reports.length === 4);
    target.kill();
    await main.getByRole("button", { name: "Editar" }).click();
    await main.locator(".paper canvas").waitFor();
    await sleep(500);
    await main.getByRole("button", { name: "Traducir" }).click();
    await main.getByRole("button", { name: "Original" }).waitFor({ timeout: 90000 });
    await main.locator(".textline").first().waitFor({ timeout: 30000 });
    system("clear");
    await main.keyboard.press("Control+a");
    await main.keyboard.press("Control+c");
    const local = await until("la traducción local", async () => system("clipboardtext"), 5000);
    check(/jard[ií]n|tiempo|hoy/i.test(local), `traduce sin internet: ${local.replace(/\s+/g, " ")}`);
    // Con muchos párrafos, los primeros llegan antes que el resultado.
    const parts = await main.evaluate(async () => {
      const page = document.createElement("canvas");
      [page.width, page.height] = [1200, 1500];
      const context = page.getContext("2d");
      context.fillStyle = "#fff";
      context.fillRect(0, 0, 1200, 1500);
      context.fillStyle = "#000";
      context.font = "22px Arial";
      const things = ["garden", "kitchen", "window", "station", "library", "market"];
      for (let i = 0; i < 24; i++) context.fillText(`The ${things[i % 6]} number ${i + 1} is closed today because the workers are still painting the walls`,
        40, 50 + i * 60);
      const one = context.getImageData(0, 0, 1200, 1500).data;
      const both = new Uint8Array(one.length * 2);
      both.set(one);
      both.set(one, one.length);
      const tauri = window.__TAURI_INTERNALS__;
      const read = (buffer) => JSON.parse(new TextDecoder().decode(
        new Uint8Array(buffer, 4, new DataView(buffer).getUint32(0, true))));
      const seen = [];
      const id = tauri.transformCallback(({ message }) => message && seen.push(read(message)));
      const answer = read(await tauri.invoke("text_engine", both, { headers: {
        request: JSON.stringify({ cmd: "translate", target: "es", offline: true, width: 1200, height: 1500 }),
        progress: `__CHANNEL__:${id}`,
      } }));
      return { seen: seen.map((m) => `${m.done} de ${m.total}`), lines: answer.lines.length };
    });
    // Cancelar al llegar los primeros: el motor no se cierra y atiende lo siguiente.
    // Con párrafos largos: si son cortos, acaba antes de que llegue el aviso.
    const cut = await main.evaluate(async () => {
      const tauri = window.__TAURI_INTERNALS__;
      const [width, height] = [1700, 2000];
      const page = document.createElement("canvas");
      [page.width, page.height] = [width, height];
      const context = page.getContext("2d");
      context.fillStyle = "#fff";
      context.fillRect(0, 0, width, height);
      context.fillStyle = "#000";
      context.font = "18px Arial";
      const things = ["garden", "kitchen", "window", "station", "library", "market"];
      for (let i = 0; i < 40; i++) {
        const thing = `${things[i % 6]} number ${i + 1}`;
        context.fillText(`The old ${thing} was closed for several months because the roof was damaged by the storm. `
          + "The workers finished the repairs last week and everybody in the town was very happy about it.", 40, 40 + i * 49);
      }
      const one = context.getImageData(0, 0, width, height).data;
      const both = new Uint8Array(one.length * 2);
      both.set(one);
      both.set(one, one.length);
      const id = crypto.randomUUID();
      const begun = Date.now();
      let asked = 0;
      const channel = tauri.transformCallback(() => {
        if (asked) return;
        asked = Date.now();
        void tauri.invoke("text_cancel", { id });
      });
      const error = await tauri.invoke("text_engine", both, { headers: {
        request: JSON.stringify({ cmd: "translate", target: "es", offline: true, id, width, height }),
        progress: `__CHANNEL__:${channel}`,
      } }).then(() => "terminó", String);
      const ended = Date.now();
      const next = await tauri.invoke("text_engine", new Uint8Array(0), { headers: {
        request: JSON.stringify({ cmd: "ping", id: crypto.randomUUID() }),
      } }).then(() => "responde", String);
      return { error, first: asked - begun, ms: ended - asked, next, after: Date.now() - ended };
    });
    check(cut.error === "Cancelado" && cut.next === "responde",
      `cancelar corta la traducción: ${cut.error} a los ${cut.ms} ms (el primer avance, a los ${cut.first}); después ${cut.next} en ${cut.after} ms`);
    check(parseInt(parts.seen[0]) < 24 && parts.lines >= 20, `traduce por partes: ${parts.seen.join(", ")}`);
  } else {
    console.log(`dato  no se descargó el modelo: ${await panel.innerText()}`);
  }

  const { memoryMb, reports } = await state();
  console.log(execFileSync("powershell", ["-NoProfile", "-Command",
    "Get-CimInstance Win32_Process | Where-Object Name -match 'quicksnap|msedgewebview2|motor' | " +
    "ForEach-Object { 'dato  ' + $_.Name + ' ' + $_.ProcessId + ' hijo de ' + $_.ParentProcessId + ': ' + " +
    "[int]($_.PrivatePageCount / 1MB) + ' MB' }"], { encoding: "utf8" }).trimEnd());
  console.log(`dato  capturar ${reports[0].captureMs} ms, selección visible ${reports[0].visibleMs} ms, memoria ${memoryMb} MB`);
  // --- el motor se cierra sin uso y vuelve cuando hace falta --------------
  const engine = () => execFileSync("tasklist", ["/FI", "IMAGENAME eq motor.exe"], { encoding: "utf8" })
    .includes("motor.exe");
  await until("que el motor se cierre", async () => !engine(), 60000);
  console.log(`dato  memoria con el motor cerrado ${(await state()).memoryMb} MB`);
  check(true, "el motor se cierra tras un rato sin uso");
  await main.getByRole("button", { name: "Censurar" }).click();
  await main.getByRole("status").filter({ hasText: /censurad|detectaron/ }).waitFor({ timeout: 90000 });
  check(engine(), "vuelve a abrirse al pedirle algo");

  // --- historial: sigue ahí al reiniciar ---------------------------------
  const before = (await state()).reports.length;
  await main.getByRole("button", { name: /Volver/ }).click();
  const thumbs = main.locator(".history li");
  await until("el historial completo", async () => (await thumbs.count()) === before);
  await browser.close().catch(() => undefined);
  app.kill();
  await sleep(4000);
  ({ main, overlay } = await start());
  const kept = main.locator(".history li");
  await kept.first().waitFor({ timeout: 20000 });
  check((await kept.count()) === before, `tras reiniciar quedan ${await kept.count()} de ${before} capturas`);
  await until("las miniaturas", () => main.evaluate(() =>
    [...document.querySelectorAll(".history img")].every((i) => i.complete && i.naturalWidth > 0)));
  check(true, "las miniaturas se ven");
  await main.screenshot({ path: join(out, "7-historial.png") });
  // La más antigua es la ventana roja de la primera captura.
  await kept.last().locator(".thumb").click();
  const old = main.locator(".paper canvas");
  await old.waitFor();
  await until("la captura antigua en el editor", () =>
    old.evaluate((c) => c.width === 300 && c.getContext("2d").getImageData(5, 5, 1, 1).data[0] === 255));
  check(true, "una captura antigua se abre en el editor");
  // En la primera captura se tapó el centro con un bloque: al salir del editor
  // quedó grabado en el disco y dejó de ser una anotación.
  const oldest = (await main.evaluate(() => window.__TAURI_INTERNALS__.invoke("history_list"))).at(-1);
  const burnt = await main.evaluate(async (id) => {
    const rgba = new Uint8Array(await window.__TAURI_INTERNALS__.invoke("last_image", { id }));
    return rgba[(100 * 300 + 150) * 4];
  }, oldest.id);
  check(burnt === 17 && !oldest.edited, "el bloque puesto en el editor queda grabado en la imagen guardada");
  await main.getByRole("button", { name: /Volver/ }).click();
  await kept.first().hover();
  await kept.first().locator(".delete").click();
  await until("que se borre", async () => (await kept.count()) === before - 1, 5000);
  check(true, "se puede borrar una captura");

  // --- selección: ventana, teclado y color --------------------------------
  const sizeShown = () => overlay.locator(".size").innerText().catch(() => "");
  const sizeIs = (text) => until(`una región de ${text}`, async () => (await sizeShown()) === text, 5000);
  const press = (code) => system("hotkey", { Text: String(code) });
  const count = async () => (await state()).reports.length;
  const select = async () => {
    system("hotkey");
    await until("la selección", shown);
    await sleep(600);
  };
  const center = { X: RED.X + 150, Y: RED.Y + 100 };
  const click = () => system("drag", { ...center, X2: center.X, Y2: center.Y });
  target = await open(RED);

  await select();
  click();
  await sizeIs("300 × 200");
  check(true, "un clic elige la ventana que hay debajo");
  await overlay.keyboard.press("Shift+ArrowRight");
  await overlay.keyboard.press("Control+Shift+ArrowDown");
  await sizeIs("301 × 210");
  await overlay.keyboard.press("Shift+ArrowLeft");
  await overlay.keyboard.press("Control+Shift+ArrowUp");
  await sizeIs("300 × 200");
  check(true, "las flechas cambian el tamaño de la región");
  let had = await count();
  system("clear");
  press(13);
  await until("la copia de la ventana", async () => (await count()) === had + 1);
  const picked = JSON.parse(system("clipboard"));
  check(picked.red === 60000 && picked.width === 300, `la ventana sale exacta (${picked.red} píxeles rojos)`);

  await select();
  press(82); // R
  await sizeIs("300 × 200");
  check(true, "R repite la última región");
  press(27);
  await until("que Esc suelte la región", async () => (await overlay.locator(".toolbar").count()) === 0, 5000);
  check(await shown() > 0, "Esc suelta la región sin cerrar");
  press(13);
  await sizeIs(`${screen.width} × ${screen.height}`);
  check(true, "Enter elige el monitor");
  press(27);
  await until("que suelte otra vez", async () => (await overlay.locator(".toolbar").count()) === 0, 5000);
  press(65); // A
  await sizeIs(`${screen.width} × ${screen.height}`);
  check(true, "A elige todos los monitores");
  press(27);
  await sleep(300);
  press(27);
  await until("que se cierre", async () => !(await shown()), 5000);

  await select();
  system("drag", { ...center, X2: center.X, Y2: center.Y }); // deja el ratón sobre el rojo
  press(27);
  await sleep(300);
  system("clear");
  had = await count();
  press(67); // C
  const color = await until("el color en el portapapeles", async () => system("clipboardtext"), 5000);
  check(color === "#ff0000" && (await count()) === had, `C copia el color (${color})`);
  // Repetir y copiar; de paso vuelve a mostrar la ventana principal.
  await select();
  press(82); // R
  await sizeIs("300 × 200");
  press(13);
  await until("la copia repetida", async () => (await count()) === had + 1);
  target.kill();

  // --- anotar sin salir de la captura --------------------------------------
  target = await open(RED);
  await select();
  press(82); // R: la misma región de la ventana roja
  await sizeIs("300 × 200");
  press(54); // 6: bloque
  await until("la herramienta elegida", async () => (await overlay.locator(".tool.active").count()) === 1, 5000);
  system("drag", { X: RED.X + 50, Y: RED.Y + 50, X2: RED.X + 249, Y2: RED.Y + 149 });
  await overlay.locator(".drawn").waitFor({ timeout: 5000 });
  press(50); // 2: un rectángulo, que sí se podrá cambiar después
  await until("el rectángulo elegido", async () =>
    (await overlay.getByRole("button", { name: "Rectángulo" }).getAttribute("aria-pressed")) === "true", 5000);
  system("drag", { X: RED.X + 10, Y: RED.Y + 10, X2: RED.X + 40, Y2: RED.Y + 40 });
  desktop("11-anotando");
  had = await count();
  system("clear");
  press(13);
  await until("la copia anotada", async () => (await count()) === had + 1);
  target.kill();
  const marked = JSON.parse(system("clipboard"));
  check(marked.width === 300 && marked.red > 30000 && marked.red < 45000,
    `copia ya anotada, sin abrir el editor (${marked.red} de 60000 píxeles rojos)`);
  const latest = (await state()).reports.at(-1);
  const kept2 = await main.evaluate(() => window.__TAURI_INTERNALS__.invoke("history_list"));
  // La imagen guardada, sin las anotaciones encima: el centro y un rojo de fuera.
  const inHistory = await main.evaluate(async (id) => {
    const rgba = new Uint8Array(await window.__TAURI_INTERNALS__.invoke("last_image", { id }));
    const at = (x, y) => [...rgba.slice((y * 300 + x) * 4, (y * 300 + x) * 4 + 3)].join();
    return { middle: at(150, 100), corner: at(280, 180), edge: at(10, 25) };
  }, latest.entry);
  check(inHistory.middle === "17,17,17" && inHistory.corner === "255,0,0",
    `el historial guarda lo tapado ya tapado (${inHistory.middle} en el centro)`);
  check(inHistory.edge === "255,0,0" && latest.annotated && kept2.find((e) => e.id === latest.entry)?.edited,
    "y el resto de anotaciones, aparte para seguir editándolas");

  // --- fijar encima -------------------------------------------------------
  const pinPage = () => until("la ventana fijada", async () => {
    for (const page of browser.contexts().flatMap((c) => c.pages())) {
      const label = await page.evaluate(() => window.__TAURI_INTERNALS__.metadata.currentWindow.label).catch(() => "");
      if (label.startsWith("pin-") && !page.isClosed()) return page;
    }
    return null;
  });
  const pixel = () => system("pixel", { X: center.X, Y: center.Y });
  target = await open(RED);
  await select();
  press(82); // R: la misma región de la ventana roja
  await sizeIs("300 × 200");
  had = await count();
  press(70); // F
  await until("la captura fijada", async () => (await count()) === had + 1);
  target.kill();
  const pinned = await pinPage();
  await until("la imagen fijada en pantalla", async () => pixel() === "255,0,0");
  check(true, "F deja la captura fijada en su sitio, sin la ventana original");
  desktop("7-fijada");
  await pinned.keyboard.press("Escape").catch(() => undefined);
  await until("que la fijada se cierre", async () => pixel() !== "255,0,0", 5000);
  check(true, "Esc cierra la captura fijada");

  // --- temporizador --------------------------------------------------------
  await main.evaluate(() => window.__TAURI_INTERNALS__.invoke("capture_later"));
  let begun = Date.now();
  await until("la selección tras la cuenta atrás", shown, 20000);
  const waited = Date.now() - begun;
  check(waited > 4000, `el temporizador captura a los ${(waited / 1000).toFixed(1)} s`);
  await sleep(600);
  press(27);
  await until("que se cierre", async () => !(await shown()), 5000);
  await main.evaluate(() => window.__TAURI_INTERNALS__.invoke("capture_later"));
  await sleep(1500);
  system("hotkey"); // el atajo, durante la cuenta
  await sleep(5000);
  check(!(await shown()), "repetir el atajo cancela la cuenta atrás");

  // --- Lens y enlaces -------------------------------------------------------
  const openedLines = () => {
    try { return readFileSync(opened, "utf8").split(/\r?\n/).filter(Boolean); } catch { return []; }
  };
  target = await open(TEXT, "Visita www.ejemplo.com|o escribe a ana@ejemplo.com");
  system("hotkey");
  await until("la selección de los enlaces", shown);
  await sleep(600);
  had = await count();
  system("drag", { X: TEXT.X, Y: TEXT.Y, X2: TEXT.X + TEXT.X2 - 1, Y2: TEXT.Y + TEXT.Y2 - 1 });
  await overlay.locator(".toolbar").waitFor({ timeout: 8000 });
  system("enter");
  await until("la captura con enlaces", async () => (await count()) === had + 1);
  target.kill();
  await main.getByRole("button", { name: "Editar" }).click();
  await main.locator(".paper canvas").waitFor();
  await sleep(500);
  await main.getByRole("button", { name: "Lens" }).click();
  const page = await until("la página de Lens", async () => openedLines().find((l) => l.endsWith(".html")), 8000);
  const html = readFileSync(page, "utf8");
  check(html.includes("lens.google.com") && html.includes('atob("iVBOR'), "Lens prepara la página con la imagen");
  await main.keyboard.press("o");
  const link = main.locator(".links button").filter({ hasText: "www.ejemplo.com" });
  await link.waitFor({ timeout: 90000 });
  await link.click();
  await until("el enlace abierto", async () => openedLines().includes("https://www.ejemplo.com"), 5000);
  check(true, "abre el enlace leído en la imagen");
  await main.screenshot({ path: join(out, "8-enlaces.png") });
  await main.getByRole("button", { name: /Volver/ }).click();

  // --- isla dinámica ------------------------------------------------------
  const island = () => execFileSync("tasklist", ["/FI", "IMAGENAME eq isla.exe"], { encoding: "utf8" })
    .includes("isla.exe");
  // Lo mismo que hace la isla al pulsar su botón: escribir en el canal.
  const tell = (message) => new Promise((done, fail) => {
    const pipe = connect(`\\\\.\\pipe\\QuickSnapPrototipo-${app.pid}`, () => pipe.end(message, done));
    pipe.on("error", fail);
  });
  await until("la isla abierta", async () => island(), 8000);
  check(true, "la isla se abre con la app");
  desktop("10-isla");
  await tell("--capture");
  await until("la selección pedida por la isla", shown, 8000);
  check(true, "el botón de la isla abre la selección");
  await sleep(600);
  press(27);
  await until("que se cierre", async () => !(await shown()), 5000);
  await tell("--island-off");
  await until("la isla cerrada", async () => !island(), 8000);
  const off = await main.evaluate(() => window.__TAURI_INTERNALS__.invoke("settings_get"));
  check(off.island === false, "«Ocultar» en la isla la apaga en los ajustes");
  await main.evaluate(() => window.__TAURI_INTERNALS__.invoke("settings_set", { change: { island: true } }));
  await until("la isla de vuelta", async () => island(), 8000);
  check(true, "se vuelve a encender desde los ajustes");

  // --- corrector ----------------------------------------------------------
  const typed = join(out, "caja.txt");
  writeFileSync(typed, "");
  writeFileSync(`${typed}.teclas`, "");
  const textbox = spawn("powershell", [...flags, "-Action", "textbox", "-X", "80", "-Y", "300", "-X2", "700", "-Y2", "40",
    "-Text", "Ayer fuimos a el cine", "-Path", typed], { stdio: ["ignore", "pipe", "inherit"] });
  await new Promise((done, fail) => {
    textbox.stdout.once("data", done);
    textbox.once("exit", () => fail(new Error("No se abrió la caja de texto")));
  });
  await sleep(1000);
  system("drag", { X: 400, Y: 315, X2: 400, Y2: 315 }); // un clic: la caja delante
  await sleep(300);
  system("clear");
  system("hotkey", { Text: "17,18,67" }); // Ctrl+Alt+C
  const speller = await until("la ventana del corrector", async () => {
    for (const page of browser.contexts().flatMap((c) => c.pages())) {
      const label = await page.evaluate(() => window.__TAURI_INTERNALS__.metadata.currentWindow.label).catch(() => "");
      if (label === "corrector") return page;
    }
    return null;
  }, 20000);
  speller.on("pageerror", (e) => errors.push(e.message));
  const written = () => speller.getByLabel("Texto").inputValue();
  await until("el texto seleccionado en el corrector", async () => (await written()) === "Ayer fuimos a el cine")
    .catch((error) => {
      desktop("11-corrector-falla");
      const log = readFileSync(join(process.env.LOCALAPPDATA, "com.quicksnap.prototipo", "registro.log"), "utf8");
      console.log(`dato  registro: ${log.split("\n").filter((l) => l.includes("corrector")).join(" | ")}`);
      console.log(`dato  la caja recibió: ${existsSync(`${typed}.teclas`) ? readFileSync(`${typed}.teclas`, "utf8") : "nada"}`);
      throw error;
    });
  check(true, "el atajo trae lo seleccionado en otro programa");
  const asked = Date.now();
  await speller.getByText("1 por revisar").waitFor({ timeout: 60000 });
  console.log(`dato  primera revisión: ${Date.now() - asked} ms`);
  desktop("11-corrector");
  await speller.getByRole("button", { name: "Corregir todo" }).click();
  await speller.getByRole("button", { name: "Reemplazar" }).click();
  await until("la caja corregida", async () => readFileSync(typed, "utf8") === "Ayer fuimos al cine", 10000);
  check(true, "«Reemplazar» deja el texto corregido donde estaba");
  // La app lo restaura poco después de pegar.
  await until("el portapapeles restaurado", async () => system("clipboardtext") === "", 5000);
  check(true, "el portapapeles queda como estaba");
  textbox.kill();

  // Corrección rápida: sin selección, corrige la línea hasta el cursor.
  const second = join(out, "caja-rapida.txt");
  writeFileSync(second, "");
  writeFileSync(`${second}.teclas`, "");
  const quickbox = spawn("powershell", [...flags, "-Action", "textbox", "-X", "80", "-Y", "300", "-X2", "700", "-Y2", "40",
    "-Text", "Manana vamos a el cine", "-Path", second], { stdio: ["ignore", "pipe", "inherit"] });
  await new Promise((done, fail) => {
    quickbox.stdout.once("data", done);
    quickbox.once("exit", () => fail(new Error("No se abrió la caja de texto")));
  });
  await sleep(1000);
  system("drag", { X: 400, Y: 315, X2: 400, Y2: 315 });
  await sleep(300);
  system("hotkey", { Text: "35" }); // Fin: cursor al final, nada seleccionado
  system("rich", { Path: second });
  system("hotkey", { Text: "119" }); // F8
  await until("la línea corregida en su sitio", async () => readFileSync(second, "utf8").endsWith("vamos al cine"), 30000)
    .catch((error) => {
      const log = readFileSync(join(process.env.LOCALAPPDATA, "com.quicksnap.prototipo", "registro.log"), "utf8");
      console.log(`dato  registro: ${log.split("\n").filter((l) => /correc/.test(l)).join(" | ")}`);
      console.log(`dato  la caja recibió: ${readFileSync(`${second}.teclas`, "utf8")}`);
      console.log(`dato  la caja tiene: ${readFileSync(second, "utf8")}`);
      throw error;
    });
  console.log(`dato  corregido con F8: ${readFileSync(second, "utf8")}`);
  check(true, "F8 corrige la línea sin abrir ventana");
  await until("el portapapeles con formato y archivos", async () => system("richread") === "lo de antes|True|1", 5000)
    .catch((error) => {
      console.log(`dato  portapapeles: ${system("richread")}`);
      throw error;
    });
  check(true, "F8 conserva el texto con formato y los archivos copiados");
  quickbox.kill();
  await tell("--correct 0");
  await until("el corrector en blanco desde la isla", async () => (await written()) === "", 8000);
  check(true, "el menú de la isla abre el corrector");
  await speller.evaluate(() => window.__TAURI_INTERNALS__.invoke("plugin:window|hide")).catch(() => {});

  // --- después de capturar y registro --------------------------------------
  const afterCapture = (value) => main.evaluate(
    (afterCapture) => window.__TAURI_INTERNALS__.invoke("settings_set", { change: { afterCapture } }), value);
  await afterCapture("editor");
  target = await open(RED);
  await select();
  system("drag", { X: RED.X, Y: RED.Y, X2: RED.X + RED.X2 - 1, Y2: RED.Y + RED.Y2 - 1 });
  await sizeIs("300 × 200");
  had = await count();
  press(13);
  await until("la captura para el editor", async () => (await count()) === had + 1);
  await until("el editor con esa captura", () =>
    main.locator(".paper canvas").evaluate((c) => c.width === 300 && c.height === 200), 10000);
  check(true, "«Abrir en el editor» abre la captura al copiarla");
  await main.getByRole("button", { name: /Volver/ }).click();
  await afterCapture("window");
  target.kill();
  const journal = readFileSync(join(process.env.LOCALAPPDATA, "com.quicksnap.prototipo", "registro.log"), "utf8");
  check(/monitores: \d+×\d+ .* al \d+ %/.test(journal) && /procesador: \S/.test(journal) && /captura 300×200/.test(journal),
    "el registro apunta monitores, escalado, procesador y capturas");
  for (const line of journal.split("\n").filter((l) => l.includes("monitores:")).slice(0, 1)) console.log(`dato  ${line}`);

  // --- nube: clave cifrada y consumo contado -------------------------------
  const call = (command, args) => main.evaluate(
    ([command, args]) => window.__TAURI_INTERNALS__.invoke(command, args), [command, args]);
  const secret = "clave-inventada-para-la-prueba";
  await call("cloud_set", { change: { service: "translate", key: secret, region: "westeurope" } });
  const vault = readFileSync(join(process.env.APPDATA, "com.quicksnap.prototipo", "nube.json"), "utf8");
  check(!vault.includes(secret) && !vault.includes(Buffer.from(secret).toString("base64")),
    "la clave de Azure se guarda cifrada");
  // Con una clave falsa Azure la rechaza, pero el envío ya quedó contado.
  const answer = await main.evaluate(async () => {
    const reply = await window.__TAURI_INTERNALS__.invoke("text_engine", new Uint8Array(0), {
      headers: { request: JSON.stringify({ cmd: "azure_test", service: "translate" }) },
    }).then(() => "sin error", String);
    return reply;
  });
  console.log(`dato  Azure con clave falsa: ${answer}`);
  const usage = Object.values((await call("cloud_get")).usage).reduce((sum, day) => sum + (day.chars ?? 0), 0);
  check(answer !== "sin error" && usage === 5, "el motor descifra la clave, la prueba falla y se cuentan 5 caracteres");
  await call("cloud_set", { change: { service: "translate", key: "" } });

  // --- ajustes -----------------------------------------------------------
  const openSettings = () => main.getByRole("button", { name: "Ajustes" }).click();
  const settings = () => main.evaluate(() => window.__TAURI_INTERNALS__.invoke("settings_get"));
  await openSettings();
  await main.locator(".settings kbd").first().click();
  await main.keyboard.press("Control+Alt+K");
  await until("el atajo nuevo", async () => (await settings()).hotkey === "Ctrl+Alt+K", 5000);
  await main.getByRole("combobox", { name: "Capturas en el historial" }).selectOption("0");
  await main.locator("#autostart").click(); // cambia cuando Windows confirma
  await until("el arranque con Windows", async () => (await settings()).autostart, 5000);
  const run = () => execFileSync("reg", ["query", "HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run"],
    { encoding: "utf8" });
  check(run().includes("--oculto"), "queda apuntado al inicio de Windows, en la bandeja");
  await main.screenshot({ path: join(out, "8-ajustes.png") });
  for (const [name, theme] of [["Claro", "light"], ["Oscuro", "dark"]]) {
    await main.getByRole("button", { name }).click();
    const seen = await Promise.all([main, overlay].map((page) => page.evaluate(() => document.documentElement.dataset.theme)));
    check(seen.join() === `${theme},dark`, `tema ${name.toLowerCase()}: cambia la ventana y la captura sigue oscura`);
  }
  await main.getByRole("button", { name: /Volver/ }).click();

  const stored = await main.locator(".history li").count();
  const captures = (await state()).reports.length;
  target = await open(RED);
  system("hotkey", { Text: "17,18,75" }); // Ctrl, Alt, K
  await until("la selección con el atajo nuevo", shown);
  check(true, "el atajo nuevo abre la selección");
  await sleep(600);
  system("drag", { X: RED.X, Y: RED.Y, X2: RED.X + RED.X2 - 1, Y2: RED.Y + RED.Y2 - 1 });
  await overlay.locator(".toolbar").waitFor({ timeout: 8000 });
  system("enter");
  await until("la captura sin historial", async () => (await state()).reports.length === captures + 1);
  target.kill();
  await main.getByRole("button", { name: "Editar" }).click();
  const loose = main.locator(".paper canvas");
  await until("la captura sin guardar en el editor", () =>
    loose.evaluate((c) => c.width === 300 && c.getContext("2d").getImageData(5, 5, 1, 1).data[0] === 255));
  await main.getByRole("button", { name: /Volver/ }).click();
  check((await main.locator(".history li").count()) === stored, "sin historial no se guarda, pero se puede editar");

  // --- zoom con la rueda: lo elegido ampliado también es exacto ----------
  target = await open(RED);
  system("hotkey", { Text: "17,18,75" });
  await until("la selección para ampliar", shown);
  await sleep(600);
  const badge = overlay.locator(".zoom");
  // Sobre la esquina de la ventana roja, que se queda donde está.
  system("wheel", { X: RED.X, Y: RED.Y, X2: 3 });
  await until("el zoom", async () => (await badge.count()) && /^4×/.test(await badge.innerText()), 5000);
  desktop("9-zoom");
  // A 4 aumentos, del píxel 100 al 149 y del 100 al 119 de la captura.
  system("drag", { X: RED.X, Y: RED.Y, X2: RED.X + 195, Y2: RED.Y + 75 });
  await overlay.locator(".toolbar").waitFor({ timeout: 8000 });
  system("clear");
  system("enter");
  await until("la captura ampliada", async () => (await state()).reports.length === captures + 2);
  target.kill();
  const near = JSON.parse(system("clipboard"));
  check(near.width === 50 && near.height === 20 && near.red === 1000,
    `con zoom, la región es exacta: ${near.width}×${near.height}, ${near.red} rojos`);

  const opened = (await state()).reports.map((report) => report.visibleMs).filter(Boolean);
  console.log(`dato  selección visible en cada captura: ${opened.join(", ")} ms`);

  // Los ajustes siguen tras reiniciar, y con --oculto no aparece la ventana.
  await browser.close().catch(() => undefined);
  app.kill();
  await sleep(4000);
  ({ main, overlay } = await start(["--oculto"]));
  const after = await settings();
  check(after.hotkey === "Ctrl+Alt+K" && after.historyLimit === 0 && after.autostart,
    "los ajustes siguen tras reiniciar");
  const visible = () => main.evaluate(() =>
    window.__TAURI_INTERNALS__.invoke("plugin:window|is_visible", { label: "main" }));
  check((await visible()) === false, "con --oculto arranca en la bandeja");
  await main.evaluate(() => window.__TAURI_INTERNALS__.invoke("settings_set", { change: { autostart: false } }));
  check(!run().includes("--oculto"), "se quita del inicio de Windows");

  check(errors.length === 0, `sin errores en las ventanas ${errors.join(" | ")}`);
} catch (error) {
  failures++;
  console.log(`FALLA ${error.message}`);
  try { desktop("error"); } catch { /* sin escritorio no hay foto */ }
  try {
    const log = readFileSync(join(process.env.APPDATA, "QuickSnap", "quicksnap.log"), "utf8");
    console.log(log.split("\n").slice(-30).map((line) => `dato  ${line}`).join("\n"));
  } catch { /* el motor no llegó a arrancar */ }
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
