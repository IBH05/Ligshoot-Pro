import { Glass } from "../Glass";
import { Advanced, useModels } from "./Advanced";

const DIRECTIONS = [["es", "Inglés → español"], ["en", "Español → inglés"]];

/** Los traductores de este equipo: qué hay descargado y si se usan siempre. */
export function Offline({ always, onAlways }: { always: boolean; onAlways: (value: boolean) => void }) {
  const { models, failure, ask } = useModels();
  return (
    <Glass className="offline arrive">
      <b>Traducir en este equipo</b>
      {!models && <p>{failure || "Consultando…"}</p>}
      {models && <Advanced models={models} ask={ask} />}
      {models && !models.supported && <p>Este equipo no puede usar los modelos rápidos.</p>}
      {models?.supported &&
        DIRECTIONS.map(([code, name]) => (
          <div key={code}>
            <span>Rápida: {name.toLowerCase()}</span>
            {models.installed[code] ? (
              <em>Descargado</em>
            ) : models.target === code ? (
              <em>Descargando… {models.percent} %</em>
            ) : (
              <button className="field" disabled={!!models.target} onClick={() => ask({ cmd: "download", target: code })}>
                Descargar ({models.size} MB)
              </button>
            )}
          </div>
        ))}
      {(models?.error || (models && failure)) && <p className="warning">{models.error || failure}</p>}
      <label>
        <input type="checkbox" checked={always} onChange={(e) => onAlways(e.target.checked)} />
        Traducir siempre sin internet (no envía el texto a Google)
      </label>
      <small>
        Avanzada: Hy-MT3 de Tencent (Apache 2.0) con llama.cpp (MIT). Rápida: OPUS-MT de Helsinki-NLP (CC-BY-4.0).
      </small>
    </Glass>
  );
}
