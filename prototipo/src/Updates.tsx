import { invoke } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";
import { BellRing, RefreshCw } from "lucide-react";
import { useEffect, useState } from "react";
import { Row } from "./controls";

interface Status {
  current: string;
  /** Por qué esta copia no se actualiza sola. */
  unavailable: string | null;
  version: string | null;
  notes: string | null;
  checked: boolean;
  /** Descargado, de 0 a 100, mientras se actualiza. */
  percent: number | null;
  error: string | null;
  /** Primera vez que se abre tras actualizarse. */
  updated: boolean;
}

function useStatus() {
  const [status, setStatus] = useState<Status | null>(null);
  useEffect(() => {
    void invoke<Status>("update_status").then(setStatus);
    const stop = listen<Status>("update", (event) => setStatus(event.payload));
    return () => void stop.then((done) => done());
  }, []);
  return [status, setStatus] as const;
}

const progress = (percent: number) =>
  percent < 100 ? `Descargando… ${percent} %` : "Instalando… QuickSnap se cierra y vuelve a abrirse solo.";

/** «Ahora no» dura hasta cerrar la app; se avisa otra vez si sale otra versión. */
let dismissed = "";

/** En la ventana principal, solo si hay algo que decir. */
export function UpdateBanner() {
  const [status] = useStatus();
  const [, redraw] = useState(0);
  if (!status) return null;
  const { version, percent, error, notes, updated, current } = status;
  const close = (what: string) => {
    dismissed = what;
    redraw((n) => n + 1);
  };
  if (!version) {
    if (!updated || dismissed === current) return null;
    return (
      <section className="update" role="status">
        <b>QuickSnap se actualizó a la versión {current}</b>
        <button onClick={() => close(current)}>Cerrar</button>
      </section>
    );
  }
  if (dismissed === version && percent === null) return null;
  return (
    <section className="update" role="status">
      <div>
        <b>Hay una versión nueva: {version}</b>
        {percent !== null ? <span>{progress(percent)}</span> : error ? <span className="warning">{error}</span>
          : notes && <details><summary>Qué trae</summary><p>{notes}</p></details>}
        {percent !== null && <progress value={percent} max={100} aria-label="Descarga" />}
      </div>
      {percent === null && (
        <span className="actions">
          <button onClick={() => close(version)}>Ahora no</button>
          <button className="primary" onClick={() => void invoke("update_install")}>
            {error ? "Reintentar" : "Actualizar"}
          </button>
        </span>
      )}
    </section>
  );
}

/** En los ajustes: qué versión es, si se busca sola y el botón de mirar ya. */
export function UpdateSettings({ enabled, onChange }: { enabled: boolean; onChange: (on: boolean) => void }) {
  const [status, setStatus] = useStatus();
  const [asking, setAsking] = useState(false);
  if (!status) return null;
  const { current, unavailable, version, percent, error, checked } = status;
  const check = () => {
    setAsking(true);
    void invoke<Status>("update_check").then(setStatus).finally(() => setAsking(false));
  };
  return (
    <>
      <h2>Versión {current}</h2>
      {unavailable ? <p className="note" style={{ marginTop: 0 }}>{unavailable}</p> : (
        <div className="group">
          <Row icon={BellRing} tile="#ff3b30" title="Avisar de versiones nuevas" control="updates"
            text={<span>Lo pregunta a GitHub al abrir y cada 6 horas, sin enviar datos tuyos. Nada se instala sin que lo pidas.</span>}>
            <input id="updates" type="checkbox" checked={enabled} onChange={(e) => onChange(e.target.checked)} />
          </Row>
          <Row icon={RefreshCw} tile="#8e8e93" title={version ? `Hay una versión nueva: ${version}` : "Buscar ahora"}
            text={
              <span role="status">
                {percent !== null ? progress(percent) : error ? error
                  : version ? "Tus capturas y ajustes se conservan."
                    : checked ? "Tienes la última versión." : "También se puede mirar en cualquier momento."}
              </span>
            }>
            {version ? (
              <button className="primary" disabled={percent !== null} onClick={() => void invoke("update_install")}>
                Actualizar
              </button>
            ) : (
              <button className="field" disabled={asking} onClick={check}>{asking ? "Buscando…" : "Buscar"}</button>
            )}
          </Row>
        </div>
      )}
    </>
  );
}
