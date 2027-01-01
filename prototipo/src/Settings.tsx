import { invoke } from "@tauri-apps/api/core";
import { useEffect, useState } from "react";
import { Cloud } from "./Cloud";
import { Advanced, useModels } from "./editor/Advanced";
import { hotkeyText } from "./hotkey";
import { UpdateSettings } from "./Updates";

interface View {
  hotkey: string;
  saveDir: string;
  customDir: boolean;
  historyLimit: number;
  autostart: boolean;
  island: boolean;
  afterCapture: string;
  speller: boolean;
  correctHotkey: string;
  quickHotkey: string;
  dictionary: string[];
  updates: boolean;
}

const LIMITS = [0, 25, 50, 100, 250, 500];

/** Aparte: consultarlo arranca el motor de texto. */
function Translator() {
  const { models, failure, ask } = useModels();
  return (
    <div className="translator">
      {!models && <p className="note">{failure || "Consultando…"}</p>}
      {models && <Advanced models={models} ask={ask} />}
      {(models?.error || (models && failure)) && <p className="warning" role="alert">{models.error || failure}</p>}
    </div>
  );
}

export function Settings({ onBack }: { onBack: () => void }) {
  const [view, setView] = useState<View | null>(null);
  const [error, setError] = useState("");
  const [translator, setTranslator] = useState(false);
  // Qué atajo se está grabando.
  const [recording, setRecording] = useState<"hotkey" | "correctHotkey" | "quickHotkey" | null>(null);

  const run = (command: string, args?: Record<string, unknown>) => {
    setError("");
    void invoke<View>(command, args).then(setView, (reason) => setError(String(reason)));
  };
  const change = (value: Record<string, unknown>) => run("settings_set", { change: value });
  useEffect(() => run("settings_get"), []);

  useEffect(() => {
    if (!recording) return;
    const take = (event: KeyboardEvent) => {
      // Windows solo avisa de Impr Pant al soltarla.
      if (event.type === "keyup" && event.code !== "PrintScreen") return;
      event.preventDefault();
      if (event.code === "Escape") return setRecording(null);
      const text = hotkeyText(event);
      if (!text) return;
      setRecording(null);
      change({ [recording]: text });
    };
    addEventListener("keydown", take);
    addEventListener("keyup", take);
    return () => {
      removeEventListener("keydown", take);
      removeEventListener("keyup", take);
    };
  }, [recording]);

  return (
    <main className="settings">
      <header>
        <h1>Ajustes</h1>
        <button onClick={onBack}>← Volver</button>
      </header>
      {error && <p className="warning" role="alert">{error}</p>}
      {view && (
        <>
          <section>
            <div>
              <b>Atajo para capturar</b>
              <span>Funciona desde cualquier programa.</span>
            </div>
            <button
              className="field"
              onClick={() => setRecording(recording ? null : "hotkey")}
              onBlur={() => setRecording(null)}
            >
              {recording === "hotkey" ? "Pulsa la combinación… (Esc cancela)" : <kbd>{view.hotkey}</kbd>}
            </button>
          </section>
          <section>
            <div>
              <b>Después de capturar</b>
              <span>Al copiar o guardar la región elegida.</span>
            </div>
            <select
              aria-label="Después de capturar"
              value={view.afterCapture}
              onChange={(e) => change({ afterCapture: e.target.value })}
            >
              <option value="window">Mostrar la ventana</option>
              <option value="editor">Abrir en el editor</option>
              <option value="quiet">No abrir nada</option>
              <option value="save">Copiar y guardar un archivo, sin abrir nada</option>
            </select>
          </section>
          <section>
            <div>
              <b>Carpeta de las capturas guardadas</b>
              <span className="path">{view.saveDir}</span>
            </div>
            <span className="actions">
              {view.customDir && <button onClick={() => change({ defaultDir: true })}>Restablecer</button>}
              <button className="field" onClick={() => run("settings_pick_folder")}>Cambiar…</button>
            </span>
          </section>
          <section>
            <div>
              <b>Historial</b>
              <span>
                {view.historyLimit
                  ? "Al pasar del límite, la siguiente captura borra las más antiguas."
                  : "Las nuevas no se guardan en disco. Las ya guardadas siguen hasta que las borres."}
              </span>
            </div>
            <select
              aria-label="Capturas en el historial"
              value={view.historyLimit}
              onChange={(e) => change({ historyLimit: Number(e.target.value) })}
            >
              {[...new Set([...LIMITS, view.historyLimit])].sort((a, b) => a - b).map((limit) => (
                <option key={limit} value={limit}>
                  {limit ? `${limit} capturas` : "Desactivado"}
                </option>
              ))}
            </select>
          </section>
          <section>
            <label htmlFor="autostart">
              <b>Abrir al iniciar Windows</b>
              <span>Se queda en la bandeja. Si mueves el programa, vuelve a activarlo.</span>
            </label>
            <input
              id="autostart" type="checkbox" checked={view.autostart}
              onChange={(e) => change({ autostart: e.target.checked })}
            />
          </section>
          <section>
            <label htmlFor="island">
              <b>Isla dinámica</b>
              <span>Arriba en la pantalla: música, batería y botón para capturar.</span>
            </label>
            <input
              id="island" type="checkbox" checked={view.island}
              onChange={(e) => change({ island: e.target.checked })}
            />
          </section>
          <section>
            <label htmlFor="speller">
              <b>Corregir texto con atajos</b>
              <span>Selecciona texto en cualquier programa. Se revisa en tu equipo, sin internet.</span>
            </label>
            <span className="actions">
              <button
                className="field"
                aria-label="Atajo del corrector"
                onClick={() => setRecording(recording ? null : "correctHotkey")}
                onBlur={() => setRecording(null)}
              >
                {recording === "correctHotkey" ? "Pulsa la combinación…" : <kbd>{view.correctHotkey}</kbd>}
              </button>
              <input
                id="speller" type="checkbox" checked={view.speller}
                onChange={(e) => change({ speller: e.target.checked })}
              />
            </span>
          </section>
          <section>
            <div>
              <b>Corrección rápida</b>
              <span>Corrige en el sitio la selección o la línea hasta el cursor. Se deshace con Ctrl+Z.</span>
            </div>
            <button
              className="field"
              aria-label="Atajo de corrección rápida"
              disabled={!view.speller}
              onClick={() => setRecording(recording ? null : "quickHotkey")}
              onBlur={() => setRecording(null)}
            >
              {recording === "quickHotkey" ? "Pulsa la combinación…" : <kbd>{view.quickHotkey}</kbd>}
            </button>
          </section>
          {view.dictionary.length > 0 && (
            <section>
              <div>
                <b>Mi diccionario</b>
                <span>Palabras que no se marcan como falta. Pulsa una para quitarla.</span>
              </div>
              <span className="actions words">
                {view.dictionary.map((word) => (
                  <button key={word} className="field" title="Quitar" onClick={() => change({ forgetWord: word })}>
                    {word} ×
                  </button>
                ))}
              </span>
            </section>
          )}
          <h2>Traducción en tu equipo</h2>
          {translator ? (
            <Translator />
          ) : (
            <section>
              <div>
                <b>Traducción avanzada</b>
                <span>Un modelo gratuito, sin límites y sin cuentas. Se usa si no enciendes la nube de abajo.</span>
              </div>
              <button className="field" onClick={() => setTranslator(true)}>Configurar…</button>
            </section>
          )}
          <Cloud />
          <section>
            <div>
              <b>Registro de errores</b>
              <span>El archivo registro.log: equipo, tiempos y fallos, nunca tus capturas.</span>
            </div>
            <button
              className="field"
              onClick={() => void invoke("open_log").catch((reason) => setError(String(reason)))}
            >
              Abrir carpeta
            </button>
          </section>
          <UpdateSettings enabled={view.updates} onChange={(updates) => change({ updates })} />
        </>
      )}
    </main>
  );
}
