import { useEffect, useState } from "react";
import { advancedOn, askEngine, setAdvanced, type Models } from "./engine";

/** Qué modelos hay y cómo va la descarga. Consultarlo arranca el motor. */
export function useModels() {
  const [models, setModels] = useState<Models | null>(null);
  const [failure, setFailure] = useState("");

  const ask = (request: Record<string, unknown>) => {
    setFailure("");
    void askEngine<Models>(request).then(setModels, (error) => setFailure(String(error)));
  };
  useEffect(() => ask({ cmd: "status" }), []);
  useEffect(() => {
    if (!models?.target) return;
    const timer = setTimeout(() => ask({ cmd: "status" }), 700);
    return () => clearTimeout(timer);
  }, [models]);
  return { models, failure, ask };
}

/** La traducción avanzada: descargarla, encenderla y quitarla. */
export function Advanced({ models, ask }: { models: Models; ask: (request: Record<string, unknown>) => void }) {
  const [on, setOn] = useState(advancedOn);
  const [removing, setRemoving] = useState(false);
  const { advanced, target, percent } = models;
  if (!advanced.supported) return <p>La traducción avanzada necesita Windows de 64 bits.</p>;
  const size = `${(advanced.size / 1000).toLocaleString("es", { maximumFractionDigits: 1 })} GB`;
  return (
    <section className="advanced" aria-label="Traducción avanzada">
      <div>
        <span>Traducción avanzada{advanced.light ? " (versión ligera)" : ""}</span>
        {target === "advanced" ? (
          <em role="status">{percent < 100 ? `Descargando… ${percent} %` : "Ajustando a tu equipo…"}</em>
        ) : advanced.installed ? (
          <button
            onBlur={() => setRemoving(false)}
            onClick={() => (removing ? (setRemoving(false), ask({ cmd: "remove" })) : setRemoving(true))}
          >
            {removing ? `¿Borrar ${size}?` : "Quitar"}
          </button>
        ) : (
          <button className="primary" disabled={!!target} onClick={() => ask({ cmd: "download", target: "advanced" })}>
            Descargar ({size})
          </button>
        )}
      </div>
      {advanced.installed && target !== "advanced" && (
        <label>
          <input
            type="checkbox" checked={on}
            onChange={(e) => (setAdvanced(e.target.checked), setOn(e.target.checked))}
          />
          Usarla con y sin internet
        </label>
      )}
      <small>
        Más natural, entiende un centenar de idiomas y no tiene límites. Todo en tu equipo: usa unos{" "}
        {(advanced.memory / 1000).toLocaleString("es", { maximumFractionDigits: 1 })} GB de memoria mientras traduce.
        {advanced.seconds !== null && ` En este equipo va con ${advanced.device === "gráfica" ? "la tarjeta gráfica" : "el procesador"}: unos ${advanced.seconds.toLocaleString("es")} s por frase.`}
      </small>
    </section>
  );
}
