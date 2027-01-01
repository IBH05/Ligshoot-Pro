import { invoke } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";
import { useEffect, useRef, useState } from "react";
import { Glass } from "./Glass";
import { apply, applyAll, pieces, type Match } from "./corrections";

interface Selection {
  serial: number;
  text: string;
  canReplace: boolean;
}

interface Answer {
  lang: string;
  matches: Match[];
}

export function Speller() {
  const [selection, setSelection] = useState<Selection>({ serial: 0, text: "", canReplace: false });
  const [text, setText] = useState("");
  const [lang, setLang] = useState("auto");
  const [answer, setAnswer] = useState<Answer | null>(null);
  const [ignored, setIgnored] = useState<string[]>([]);
  const [caret, setCaret] = useState(-1);
  const [error, setError] = useState("");
  const [round, setRound] = useState(0);
  const backdrop = useRef<HTMLDivElement>(null);
  const area = useRef<HTMLTextAreaElement>(null);
  const latest = useRef(0);

  useEffect(() => {
    const load = () => void invoke<Selection>("speller_selection").then((next) => {
      setSelection(next);
      setText(next.text);
      setAnswer(null);
      setIgnored([]);
      setError("");
      area.current?.focus();
    });
    load();
    const unlisten = listen("speller-open", load);
    return () => void unlisten.then((stop) => stop());
  }, []);

  useEffect(() => {
    const close = (event: KeyboardEvent) => event.key === "Escape" && void invoke("speller_close");
    addEventListener("keydown", close);
    return () => removeEventListener("keydown", close);
  }, []);

  // Se revisa al dejar de escribir un momento.
  useEffect(() => {
    const turn = ++latest.current;
    if (!text.trim()) {
      setAnswer(null);
      return;
    }
    const timer = setTimeout(() => {
      void invoke<Answer>("speller_check", { text, lang }).then(
        (found) => turn === latest.current && (setAnswer(found), setError("")),
        (reason) => turn === latest.current && setError(String(reason)),
      );
    }, 400);
    return () => clearTimeout(timer);
  }, [text, lang, round]);

  const word = (m: Match) => text.slice(m.from, m.to);
  const matches = (answer?.matches ?? []).filter((m) => !ignored.includes(word(m)));
  const change = (next: string, rest: Match[] = []) => {
    // Las posiciones viejas no sirven para el texto nuevo.
    setAnswer(answer && { ...answer, matches: rest });
    setText(next);
  };
  const fix = (m: Match, replacement: string) => {
    const next = apply(text, answer!.matches, m, replacement);
    change(next.text, next.matches);
  };
  const run = (command: string) => void invoke(command, { text }).catch((reason) => setError(String(reason)));
  const current = matches.find((m) => caret >= m.from && caret <= m.to);

  return (
    <main className="speller">
      <header>
        <h1>Corregir texto</h1>
        <select aria-label="Idioma" value={lang} onChange={(e) => setLang(e.target.value)}>
          <option value="auto">Automático</option>
          <option value="es">Español</option>
          <option value="en-US">English</option>
        </select>
      </header>
      <div className="writing">
        <div className="marks" ref={backdrop} aria-hidden="true">
          {pieces(text, matches).map((piece, i) =>
            piece.match ? (
              <mark key={i} className={piece.match.spelling ? "spelling" : ""}>
                {piece.text}
              </mark>
            ) : (
              piece.text
            ),
          )}
          {"\n"}
        </div>
        <textarea
          ref={area}
          aria-label="Texto"
          spellCheck={false}
          placeholder="Escribe o pega aquí el texto que quieras revisar."
          value={text}
          onChange={(e) => change(e.target.value)}
          onSelect={(e) => setCaret(e.currentTarget.selectionStart)}
          onScroll={(e) => backdrop.current && (backdrop.current.scrollTop = e.currentTarget.scrollTop)}
        />
      </div>
      {error && <p className="warning" role="alert">{error}</p>}
      <p className="note" role="status">
        {!text.trim()
          ? "Selecciona texto en cualquier programa y usa el atajo, o escríbelo aquí."
          : !answer
            ? "Revisando…"
            : matches.length
              ? `${matches.length} por revisar`
              : "No se encontraron faltas."}
      </p>
      <ul>
        {(current ? [current, ...matches.filter((m) => m !== current)] : matches).map((m) => (
          <li key={`${m.from}-${m.to}`} className={m === current ? "current" : ""}>
            <b>{word(m)}</b>
            <span>{m.message}</span>
            <div>
              {m.replacements.map((r) => (
                <button key={r} className="suggestion" onClick={() => fix(m, r)}>
                  {r || "(quitar)"}
                </button>
              ))}
              <button onClick={() => setIgnored([...ignored, word(m)])}>Ignorar</button>
              {m.spelling && (
                <button
                  onClick={() => void invoke("speller_learn", { word: word(m) }).then(() => setRound(round + 1))}
                >
                  Añadir al diccionario
                </button>
              )}
            </div>
          </li>
        ))}
      </ul>
      <Glass as="footer" className="actions">
        <button disabled={!matches.length} onClick={() => change(applyAll(text, matches))}>
          Corregir todo
        </button>
        <button disabled={!text} onClick={() => run("speller_copy")}>Copiar</button>
        {selection.canReplace && (
          <button className="primary" disabled={!text} onClick={() => run("speller_replace")}>
            Reemplazar
          </button>
        )}
      </Glass>
    </main>
  );
}
