import { convertFileSrc, invoke } from "@tauri-apps/api/core";
import { useState } from "react";
import type { Entry } from "./types";

const when = new Intl.DateTimeFormat("es", { dateStyle: "medium", timeStyle: "short" });

/** Las capturas guardadas: abrir en el editor, borrar una o todas. */
export function History({ entries, onOpen }: { entries: Entry[]; onOpen: (entry: Entry) => void }) {
  const [confirming, setConfirming] = useState(false);
  const remove = (id: number | null) => void invoke("history_delete", { id });

  return (
    <section className="history">
      <div className="caption">
        <b>Historial</b>
        <span>{entries.length === 1 ? "1 captura" : `${entries.length} capturas`} en este equipo</span>
        <button
          className={confirming ? "edit danger" : "edit"}
          onClick={() => {
            if (confirming) remove(null);
            setConfirming(!confirming);
          }}
          onBlur={() => setConfirming(false)}
        >
          {confirming ? "¿Borrar todas? Pulsa otra vez" : "Borrar todo"}
        </button>
      </div>
      <ul>
        {entries.map((entry) => {
          const date = when.format(entry.id);
          return (
            <li key={entry.id}>
              <button className="thumb" onClick={() => onOpen(entry)} title="Abrir en el editor">
                <img src={convertFileSrc(`mini/${entry.id}`, "shot")} alt={`Captura del ${date}`} loading="lazy" />
                <span>{date}</span>
                <small>
                  {entry.width} × {entry.height}
                  {entry.edited && " · editada"}
                </small>
              </button>
              <button className="delete" onClick={() => remove(entry.id)} aria-label={`Borrar la captura del ${date}`}>
                ✕
              </button>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
