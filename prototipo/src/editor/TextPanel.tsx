import { useState } from "react";
import { translateText } from "./engine";

type Props = {
  /** Lo seleccionado sobre la imagen o, sin selección, todo lo leído. */
  source: string;
  partial: boolean;
  target: string;
  language: string;
  offline: boolean;
  onNotice: (message: string) => void;
};

/** El texto de la imagen y, debajo, su traducción. */
export function TextPanel({ source, partial, target, language, offline, onNotice }: Props) {
  // Lo corregido a mano vale mientras se siga mirando el mismo texto.
  const [edit, setEdit] = useState({ of: "", text: "" });
  const text = edit.of === source ? edit.text : source;
  const [done, setDone] = useState<{ key: string; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const key = JSON.stringify([text, target, offline]);
  const translation = done?.key === key ? done.text : "";

  async function translate() {
    setBusy(true);
    try {
      setDone({ key, text: await translateText(text, target, offline) });
    } catch (error) {
      onNotice(String(error));
    } finally {
      setBusy(false);
    }
  }

  const copy = (value: string) =>
    void navigator.clipboard.writeText(value).then(
      () => onNotice("Texto copiado"),
      () => onNotice("No se pudo copiar el texto"),
    );

  return (
    <aside className="textpanel" aria-label="Texto de la imagen">
      <div className="title">
        <b>{partial ? "Lo seleccionado" : "Texto de la imagen"}</b>
        <button onClick={() => copy(text)} disabled={!text}>Copiar</button>
      </div>
      <textarea aria-label="Texto leído" value={text} spellCheck={false}
        placeholder="Aquí aparece lo que se lea"
        onChange={(event) => setEdit({ of: source, text: event.target.value })} />
      <div className="title">
        <b>{language}</b>
        <button onClick={() => copy(translation)} disabled={!translation}>Copiar</button>
      </div>
      <textarea aria-label="Traducción" value={translation} readOnly spellCheck={false}
        placeholder={busy ? "Traduciendo…" : ""} />
      <button className="primary" onClick={() => void translate()} disabled={busy || !text.trim()}>
        {busy ? "Un momento…" : "Ver traducción"}
      </button>
    </aside>
  );
}
