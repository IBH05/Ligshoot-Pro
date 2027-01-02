import { useState } from "react";
import { Glass } from "../Glass";
import { Advanced, useModels } from "./Advanced";

/** Los traductores de este equipo: qué hay descargado y si se usan siempre. */
export function Offline({ always, onAlways }: { always: boolean; onAlways: (value: boolean) => void }) {
  const { models, failure, ask } = useModels();
  const [other, setOther] = useState("");
  const languages = models?.languages ?? [];
  // El español siempre a la vista; los demás, en la lista hasta que se pidan.
  const shown = languages.filter((each) => each.code === "es" || each.installed || each.code === models?.target);
  const rest = languages.filter((each) => !shown.includes(each));
  const chosen = rest.find((each) => each.code === other);
  const button = (each: { code: string; size: number }) => (
    <button className="field" disabled={!!models?.target} onClick={() => ask({ cmd: "download", target: each.code })}>
      Descargar ({each.size} MB)
    </button>
  );
  return (
    <Glass className="offline arrive">
      <b>Traducir en este equipo</b>
      {!models && <p>{failure || "Consultando…"}</p>}
      {models && <Advanced models={models} ask={ask} />}
      {models && !models.supported && <p>Este equipo no puede usar los modelos rápidos.</p>}
      {models?.supported && (
        <section className="quick" aria-label="Traducción rápida">
          {shown.map((each) => (
            <div key={each.code}>
              <span>Rápida: {each.name}</span>
              {each.installed ? (
                <em>Descargado</em>
              ) : models.target === each.code ? (
                <em role="status">Descargando… {models.percent} %</em>
              ) : (
                button(each)
              )}
            </div>
          ))}
          {rest.length > 0 && (
            <div>
              <select aria-label="Añadir otro idioma" value={chosen ? other : ""} onChange={(e) => setOther(e.target.value)}>
                <option value="">Añadir otro idioma…</option>
                {rest.map((each) => (
                  <option key={each.code} value={each.code}>{each.name}</option>
                ))}
              </select>
              {chosen && button(chosen)}
            </div>
          )}
          <small>Traduce del inglés y al inglés, y entre los idiomas que descargues.</small>
        </section>
      )}
      {(models?.error || (models && failure)) && <p className="warning">{models.error || failure}</p>}
      <label>
        <input type="checkbox" checked={always} onChange={(e) => onAlways(e.target.checked)} />
        Traducir siempre sin internet (no envía el texto a Google)
      </label>
      <small>
        Avanzada: Hy-MT3 de Tencent (Apache 2.0) con llama.cpp (MIT). Rápida: Firefox Translations de Mozilla (MPL 2.0).
      </small>
    </Glass>
  );
}
