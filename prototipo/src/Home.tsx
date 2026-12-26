import { convertFileSrc, invoke } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";
import { useEffect, useState } from "react";
import { Editor } from "./editor/Editor";
import type { Report, State } from "./types";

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
  const [editing, setEditing] = useState<Report | null>(null);

  useEffect(() => {
    const refresh = () => void invoke<State>("state").then(setState);
    refresh();
    const unlisten = listen("changed", refresh);
    const timer = setInterval(refresh, 3000);
    return () => {
      clearInterval(timer);
      void unlisten.then((stop) => stop());
    };
  }, []);

  if (!state) return null;
  if (editing) return <Editor capture={editing} onBack={() => setEditing(null)} />;
  const last = state.reports.at(-1);
  const visible = state.reports.flatMap((r) => (r.visibleMs === null ? [] : [r.visibleMs]));

  return (
    <main>
      <header>
        <div>
          <h1>QuickSnap</h1>
          <p>Prototipo de la nueva interfaz</p>
        </div>
        <button className="primary" onClick={() => void invoke("capture")}>
          Capturar <kbd>{state.hotkey}</kbd>
        </button>
      </header>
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
            <span>{last.error ?? (last.path ? `Guardada en ${last.path}` : "Copiada al portapapeles")}</span>
            {last.width > 0 && (
              <button className="primary edit" onClick={() => setEditing(last)}>
                Editar
              </button>
            )}
          </div>
          <img src={convertFileSrc(`last/${last.id}`, "shot")} alt="Última captura" />
        </section>
      ) : (
        <section className="empty">
          <p>
            Pulsa <kbd>{state.hotkey}</kbd> desde cualquier programa.
          </p>
        </section>
      )}
    </main>
  );
}
