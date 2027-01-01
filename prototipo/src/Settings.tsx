import { invoke } from "@tauri-apps/api/core";
import {
  BookA, ChevronLeft, Cpu, FileText, FolderDown, History, Keyboard, Layers, PanelTop, Power, SpellCheck, SunMoon, WandSparkles, Zap,
} from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { Cloud } from "./Cloud";
import { Advanced, useModels } from "./editor/Advanced";
import { Row, Segmented, Slider } from "./controls";
import { Glass } from "./Glass";
import { hotkeyText } from "./hotkey";
import { savedLook, saveLook, type Look } from "./look";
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

type Shortcut = "hotkey" | "correctHotkey" | "quickHotkey";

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

/** Solo de la interfaz: se guarda en ella y se aplica al momento en todas las ventanas. */
function Appearance() {
  const [look, setLook] = useState(savedLook);
  const change = (value: Partial<Look>) => {
    const next = { ...look, ...value };
    setLook(next);
    saveLook(next);
  };
  return (
    <>
      <h2>Aspecto</h2>
      <div className="group">
        <Row icon={SunMoon} tile="#5856d6" title="Tema" text={<span>La barra de captura es siempre oscura.</span>}>
          <Segmented
            label="Tema" value={look.theme} onChange={(theme) => change({ theme })}
            options={[["system", "Auto"], ["light", "Claro"], ["dark", "Oscuro"]]}
          />
        </Row>
        <Row icon={Layers} tile="#32ade6" title="Cristal" text={<span>{look.glass >= 100 ? "Opaco, sin desenfoque." : "De casi transparente a opaco."}</span>}>
          <Slider aria-label="Opacidad del cristal" min={0} max={100} step={5} value={look.glass}
            onChange={(e) => change({ glass: Number(e.target.value) })} />
        </Row>
      </div>
    </>
  );
}

export function Settings({ onBack }: { onBack: () => void }) {
  const [view, setView] = useState<View | null>(null);
  const [error, setError] = useState("");
  const [translator, setTranslator] = useState(false);
  // Qué atajo se está grabando.
  const [recording, setRecording] = useState<Shortcut | null>(null);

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

  /** El botón que enseña un atajo y, al pulsarlo, graba otro. */
  const record = (which: Shortcut, asking: string, label?: string, disabled?: boolean): ReactNode => (
    <button
      className="field" aria-label={label} disabled={disabled}
      onClick={() => setRecording(recording ? null : which)}
      onBlur={() => setRecording(null)}
    >
      {recording === which ? asking : <kbd>{view![which]}</kbd>}
    </button>
  );

  return (
    <main className="settings">
      <header className="topbar">
        <div className="brand">
          <Glass as="button" className="back" onClick={onBack} aria-label="Volver" title="Volver"><ChevronLeft /></Glass>
          <h1>Ajustes</h1>
        </div>
      </header>
      {error && <p className="warning" role="alert">{error}</p>}
      {view && (
        <>
          <h2 style={{ marginTop: 0 }}>Captura</h2>
          <div className="group">
            <Row icon={Keyboard} tile="#8e8e93" title="Atajo para capturar" text={<span>Funciona desde cualquier programa.</span>}>
              {record("hotkey", "Pulsa la combinación… (Esc cancela)")}
            </Row>
            <Row icon={Zap} tile="#ff9500" title="Después de capturar" text={<span>Al copiar o guardar la región elegida.</span>}>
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
            </Row>
            <Row icon={FolderDown} tile="#0a84ff" title="Carpeta de las capturas guardadas" text={<span className="path">{view.saveDir}</span>}>
              <span className="actions">
                {view.customDir && <button onClick={() => change({ defaultDir: true })}>Restablecer</button>}
                <button className="field" onClick={() => run("settings_pick_folder")}>Cambiar…</button>
              </span>
            </Row>
            <Row icon={History} tile="#af52de" title="Historial"
              text={
                <span>
                  {view.historyLimit
                    ? "Al pasar del límite, la siguiente captura borra las más antiguas."
                    : "Las nuevas no se guardan en disco. Las ya guardadas siguen hasta que las borres."}
                </span>
              }>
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
            </Row>
          </div>
          <Appearance />
          <h2>Windows</h2>
          <div className="group">
            <Row icon={Power} tile="#34c759" title="Abrir al iniciar Windows" control="autostart"
              text={<span>Se queda en la bandeja. Si mueves el programa, vuelve a activarlo.</span>}>
              <input
                id="autostart" type="checkbox" checked={view.autostart}
                onChange={(e) => change({ autostart: e.target.checked })}
              />
            </Row>
            <Row icon={PanelTop} tile="#1c1c1e" title="Isla dinámica" control="island"
              text={<span>Arriba en la pantalla: música, batería y botón para capturar.</span>}>
              <input
                id="island" type="checkbox" checked={view.island}
                onChange={(e) => change({ island: e.target.checked })}
              />
            </Row>
          </div>
          <h2>Corrector</h2>
          <div className="group">
            <Row icon={SpellCheck} tile="#30b0c7" title="Corregir texto con atajos" control="speller"
              text={<span>Selecciona texto en cualquier programa. Se revisa en tu equipo, sin internet.</span>}>
              {record("correctHotkey", "Pulsa la combinación…", "Atajo del corrector")}
              <input
                id="speller" type="checkbox" checked={view.speller}
                onChange={(e) => change({ speller: e.target.checked })}
              />
            </Row>
            <Row icon={WandSparkles} tile="#5856d6" title="Corrección rápida"
              text={<span>Corrige en el sitio la selección o la línea hasta el cursor. Se deshace con Ctrl+Z.</span>}>
              {record("quickHotkey", "Pulsa la combinación…", "Atajo de corrección rápida", !view.speller)}
            </Row>
            {view.dictionary.length > 0 && (
              <Row icon={BookA} tile="#a2845e" title="Mi diccionario"
                text={<span>Palabras que no se marcan como falta. Pulsa una para quitarla.</span>}>
                <span className="actions tags">
                  {view.dictionary.map((word) => (
                    <button key={word} className="field" title="Quitar" onClick={() => change({ forgetWord: word })}>
                      {word} ×
                    </button>
                  ))}
                </span>
              </Row>
            )}
          </div>
          <h2>Traducción en tu equipo</h2>
          <div className="group">
            {translator ? (
              <Translator />
            ) : (
              <Row icon={Cpu} tile="#ff2d55" title="Traducción avanzada"
                text={<span>Un modelo gratuito, sin límites y sin cuentas. Se usa si no enciendes la nube de abajo.</span>}>
                <button className="field" onClick={() => setTranslator(true)}>Configurar…</button>
              </Row>
            )}
          </div>
          <Cloud />
          <h2>Ayuda</h2>
          <div className="group">
            <Row icon={FileText} tile="#8e8e93" title="Registro de errores"
              text={<span>El archivo registro.log: equipo, tiempos y fallos, nunca tus capturas.</span>}>
              <button
                className="field"
                onClick={() => void invoke("open_log").catch((reason) => setError(String(reason)))}
              >
                Abrir carpeta
              </button>
            </Row>
          </div>
          <UpdateSettings enabled={view.updates} onChange={(updates) => change({ updates })} />
        </>
      )}
    </main>
  );
}
