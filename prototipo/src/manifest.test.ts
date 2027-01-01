import { expect, test } from "vitest";
// @ts-expect-error: es un script de publicación, sin tipos
import { keyId, manifest, notesFor } from "../instalador/manifiesto.mjs";

/** Como los de Tauri: un comentario y, en base64, algoritmo, clave y datos. */
const signed = (algorithm: string, key: string) => {
  const line = btoa(algorithm + key + "x".repeat(32));
  return btoa(`untrusted comment: prueba\n${line}\n`);
};

test("una firma de otra clave no se publica", () => {
  const release = { version: "1.0.0", notes: "", url: "https://a/b.exe", pubkey: signed("Ed", "11111111") };
  const good = manifest({ ...release, signature: signed("ED", "11111111") });
  expect(good.platforms["windows-x86_64"].url).toBe("https://a/b.exe");
  expect(() => manifest({ ...release, signature: signed("ED", "22222222") })).toThrow("clave");
  expect(() => manifest({ ...release, pubkey: "", signature: "" })).toThrow("Falta");
  expect(keyId("")).toBe("");
});

test("cada versión cuenta solo lo suyo", () => {
  const text = "# Novedades\n\n## 0.3.0\n\nDos.\n\n## 0.2.0\n\nUno.\n";
  expect(notesFor("0.2.0", text)).toBe("Uno.");
  expect(notesFor("0.3.0", text)).toBe("Dos.");
  expect(() => notesFor("0.4.0", text)).toThrow("0.4.0");
});
