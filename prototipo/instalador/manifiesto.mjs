// El archivo que consultan las apps instaladas para saber si hay una versión nueva.
//   node instalador/manifiesto.mjs <instalador.exe> <carpeta web> <clave pública>
// Escribe latest.json junto al instalador y, en la salida, las novedades.
import { readFileSync, writeFileSync } from "node:fs";
import { basename, dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

/** A qué clave pertenece: lo dicen los bytes 2 a 10 de una clave o de una firma. */
export function keyId(text) {
  const line = Buffer.from(text.trim(), "base64").toString("utf8").split("\n")[1] ?? "";
  return Buffer.from(line, "base64").subarray(2, 10).toString("hex");
}

/** Lo que NOVEDADES.md cuenta de una versión. */
export function notesFor(version, text) {
  const section = text.split(/^## /m).slice(1).find((part) => part.split("\n")[0].trim() === version);
  const notes = section?.split("\n").slice(1).join("\n").trim();
  if (!notes) throw new Error(`NOVEDADES.md no cuenta nada de la versión ${version}`);
  return notes;
}

export function manifest({ version, notes, url, signature, pubkey, date = new Date() }) {
  if (!keyId(pubkey)) throw new Error("Falta la clave pública en tauri.conf.json");
  // Con otra clave, las apps ya instaladas rechazarían esta versión y las siguientes.
  if (keyId(signature) !== keyId(pubkey)) throw new Error("La firma no es de la clave pública de tauri.conf.json");
  return {
    version, notes, pub_date: date.toISOString(),
    platforms: { "windows-x86_64": { signature: signature.trim(), url } },
  };
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const [setup, folder, pubkey] = process.argv.slice(2);
  const near = (name) => readFileSync(new URL(name, import.meta.url), "utf8");
  const { version } = JSON.parse(near("../package.json"));
  const notes = notesFor(version, near("../NOVEDADES.md"));
  const data = manifest({
    version, notes, pubkey: pubkey ?? JSON.parse(near("../src-tauri/tauri.conf.json")).plugins.updater.pubkey,
    url: `${folder}/${encodeURIComponent(basename(setup))}`,
    signature: readFileSync(`${setup}.sig`, "utf8"),
  });
  writeFileSync(join(dirname(setup), "latest.json"), JSON.stringify(data, null, 2));
  console.log(notes);
}
