import { useEffect, useState } from "react";
import { askEngine, type Models } from "./engine";

const DIRECTIONS = [["es", "Inglés → español"], ["en", "Español → inglés"]];

/** El traductor sin internet: qué hay descargado y si se usa siempre. */
export function Offline({ always, onAlways }: { always: boolean; onAlways: (value: boolean) => void }) {
  const [models, setModels] = useState<Models | null>(null);
  const [failure, setFailure] = useState("");

  const ask = (request: Record<string, unknown>) =>
    askEngine<Models>(request).then(setModels, (error) => setFailure(String(error)));

  // Consultar arranca el motor: por eso solo al abrir este panel.
  useEffect(() => void ask({ cmd: "status" }), []);
  useEffect(() => {
    if (!models?.target) return;
    const timer = setTimeout(() => void ask({ cmd: "status" }), 700);
    return () => clearTimeout(timer);
  }, [models]);

  return (
    <div className="offline">
      <b>Traductor sin internet</b>
      {!models && <p>{failure || "Consultando…"}</p>}
      {models && !models.supported && <p>Este equipo no puede usarlo.</p>}
      {models?.supported &&
        DIRECTIONS.map(([code, name]) => (
          <div key={code}>
            <span>{name}</span>
            {models.installed[code] ? (
              <em>Descargado</em>
            ) : models.target === code ? (
              <em>Descargando… {models.percent} %</em>
            ) : (
              <button disabled={!!models.target} onClick={() => void ask({ cmd: "download", target: code })}>
                Descargar ({models.size} MB)
              </button>
            )}
          </div>
        ))}
      {models?.error && <p className="warning">{models.error}</p>}
      <label>
        <input type="checkbox" checked={always} onChange={(e) => onAlways(e.target.checked)} />
        Traducir siempre sin internet (no envía el texto a Google)
      </label>
      <small>Modelos OPUS-MT de Helsinki-NLP (CC-BY-4.0). Los comparte la app actual.</small>
    </div>
  );
}
