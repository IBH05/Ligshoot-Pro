import { convertFileSrc, invoke } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";
import { ScanText, Settings as Gear, Timer } from "lucide-react";
import { useEffect, useState } from "react";
import { Logo } from "./controls";
import { Editor } from "./editor/Editor";
import { Glass } from "./Glass";
import { History } from "./History";
import { Settings } from "./Settings";
import { UpdateBanner } from "./Updates";
import type { Entry, State } from "./types";

function median(values: number[]) {
  if (!values.length) return null;
  const sorted = [...values].sort((a, b) => a - b);
  const middle = sorted.length >> 1;
  return sorted.length % 2 ? sorted[middle] : Math.round((sorted[middle - 1] + sorted[middle]) / 2);
}

function Stat({ label, value, unit }: { label: string; value: number | null; unit: string }) {
  return (
    <div className="stat">
      <span>{label}</span>
      <strong>
        {value ?? "—"}
        {value !== null && <small>{unit}</small>}
      </strong>
    </div>
  );
}

export function Home() {
  const [state, setState] = useState<State | null>(null);
  const [editing, setEditing] = useState<Entry | null>(null);
  const [entries, setEntries] = useState<Entry[]>([]);
  const [version, setVersion] = useState(0);
  const [configuring, setConfiguring] = useState(false);

  useEffect(() => {
    const refresh = () => void invoke<State>("state").then(setState);
    // El historial solo cambia cuando la app avisa: no hace falta releerlo cada vez.
    // Todo a la vez: con lo viejo se pediría la imagen de una captura que ya no está.
    const reload = () => void Promise.all([invoke<State>("state"), invoke<Entry[]>("history_list")])
      .then(([next, list]) => {
        setState(next);
        setEntries(list);
        setVersion((v) => v + 1);
      });
    reload();
    const unlisten = listen("changed", reload);
    // «Ajustes» en el menú de la isla.
    const settings = listen("open-settings", () => {
      setEditing(null);
      setConfiguring(true);
    });
    const opened = listen<Entry>("open-capture", (event) => {
      setConfiguring(false);
      setEditing(event.payload);
    });
    // Cerrar la ventana cierra también la captura que se estuviera editando.
    const hidden = listen("main-hidden", () => setEditing(null));
    const timer = setInterval(refresh, 3000);
    return () => {
      clearInterval(timer);
      void unlisten.then((stop) => stop());
      void settings.then((stop) => stop());
      void hidden.then((stop) => stop());
      void opened.then((stop) => stop());
    };
  }, []);

  if (!state) return null;
  if (editing) return <Editor key={editing.id} capture={editing} onBack={() => setEditing(null)} />;
  if (configuring) return <Settings onBack={() => setConfiguring(false)} />;
  const last = state.reports.at(-1);
  const saved: Entry | undefined =
    last?.temporary && last.entry !== null
      ? { id: last.entry, width: last.width, height: last.height, edited: false, temporary: true }
      : entries.find((entry) => entry.id === last?.entry);
  const visible = state.reports.flatMap((r) => (r.visibleMs === null ? [] : [r.visibleMs]));

  return (
    <main>
      <header className="topbar">
        <div className="brand">
          <Logo />
          <div>
            <h1>QuickSnap</h1>
            <p>Prototipo de la nueva interfaz</p>
          </div>
        </div>
        <Glass as="span" className="actions">
          <button className="round" onClick={() => setConfiguring(true)} aria-label="Ajustes" title="Ajustes">
            <Gear />
          </button>
          <button onClick={() => void invoke("capture_later")} title="Da tiempo a abrir un menú antes de capturar">
            <Timer /> En 5 s
          </button>
          <button className="primary" onClick={() => void invoke("capture")}>
            Capturar <kbd>{state.hotkey}</kbd>
          </button>
        </Glass>
      </header>
      <UpdateBanner />
      {state.hotkeyError && <p className="warning">{state.hotkeyError}</p>}

      <section className="stats">
        <Stat label="Hasta ver la selección (mediana)" value={median(visible)} unit="ms" />
        <Stat label="Última vez" value={last?.visibleMs ?? null} unit="ms" />
        <Stat label="De ello, capturar" value={last?.captureMs ?? null} unit="ms" />
        <Stat label="Memoria privada" value={state.memoryMb} unit="MB" />
      </section>

      {last ? (
        <section className="result">
          <div className="caption">
            <b>
              {last.width} × {last.height} px
            </b>
            <span>{last.error ?? (last.path ? `Guardada en ${last.path}` : last.pinned ? "Fijada en pantalla" : "Copiada al portapapeles")}
              {last.annotated && !last.temporary && " · con anotaciones (se ven en Editar)"}
            </span>
            {saved && (
              <button className="field edit" onClick={() => setEditing(saved)}>
                Editar
              </button>
            )}
          </div>
          {saved && <img src={`${convertFileSrc(`full/${saved.id}`, "shot")}?v=${version}`} alt="Última captura" />}
        </section>
      ) : entries.length > 0 ? null : (
        <section className="empty">
          <ScanText />
          <p>
            Pulsa <kbd>{state.hotkey}</kbd> desde cualquier programa.
          </p>
        </section>
      )}
      {entries.length > 0 && <History entries={entries} version={version} onOpen={setEditing} />}
    </main>
  );
}
