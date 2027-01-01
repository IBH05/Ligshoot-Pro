import { invoke } from "@tauri-apps/api/core";
import { Languages, ScanText } from "lucide-react";
import { useEffect, useState } from "react";
import { Row } from "./controls";
import { askEngine } from "./editor/engine";
import { month, type Days } from "./usage";

interface Service {
  on: boolean;
  hasKey: boolean;
  region: string;
  endpoint: string;
  limit: number;
  free: number;
}

interface View {
  translate: Service;
  read: Service;
  usage: Days | null;
}

type Name = "translate" | "read";

const SERVICES = [
  {
    icon: Languages, name: "translate" as Name, kind: "chars" as const, unit: "caracteres",
    title: "Traducir con Azure",
    help: "Envía a Microsoft solo el texto de la imagen, sin lo censurado.",
  },
  {
    icon: ScanText, name: "read" as Name, kind: "images" as const, unit: "imágenes",
    title: "Leer la imagen con Azure",
    help: "Envía a Microsoft la imagen, con las censuras puestas. Lo que no hayas tapado, va.",
  },
];

const number = (value: number) => value.toLocaleString("es");

/** Barras por día: una sola serie, así que el título la nombra y no hay leyenda. */
function Chart({ usage, kind, unit }: { usage: Days; kind: "chars" | "images"; unit: string }) {
  const [hover, setHover] = useState<number | null>(null);
  const { days, total } = month(usage, kind, new Date());
  const top = Math.max(1, ...days.map((d) => d.value));
  const shown = hover === null ? null : days[hover];
  return (
    <figure className="chart">
      <figcaption>
        {shown ? `Día ${shown.day}: ${number(shown.value)} ${unit}` : `Por día, este mes (máximo ${number(total ? top : 0)})`}
      </figcaption>
      <div className="bars" onPointerLeave={() => setHover(null)}>
        {days.map((d, i) => (
          <div key={d.day} className="slot" onPointerEnter={() => setHover(i)} title={`Día ${d.day}: ${number(d.value)} ${unit}`}>
            {d.value > 0 && <div className="bar" style={{ height: `${Math.max(4, (d.value / top) * 100)}%` }} />}
          </div>
        ))}
      </div>
      <details>
        <summary>Ver en tabla</summary>
        <table>
          <tbody>
            {days.filter((d) => d.value).map((d) => (
              <tr key={d.day}><th>Día {d.day}</th><td>{number(d.value)} {unit}</td></tr>
            ))}
            {!total && <tr><td>Sin envíos este mes</td></tr>}
          </tbody>
        </table>
      </details>
    </figure>
  );
}

export function Cloud() {
  const [view, setView] = useState<View | null>(null);
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);

  const load = () => invoke<View>("cloud_get").then(setView, (e) => setNotice(String(e)));
  useEffect(() => void load(), []);

  const change = (service: Name, value: Record<string, unknown>) => {
    setNotice("");
    return invoke<View>("cloud_set", { change: { service, ...value } })
      .then(setView, (error) => setNotice(String(error)));
  };

  async function test(service: Name) {
    setBusy(true);
    setNotice("Probando…");
    try {
      await askEngine({ cmd: "azure_test", service });
      setNotice("Azure respondió bien");
    } catch (error) {
      setNotice(String(error));
    } finally {
      setBusy(false);
      void load();
    }
  }

  if (!view) return notice ? <p className="warning">{notice}</p> : null;
  return (
    <>
      <h2>Nube (opcional)</h2>
      <p className="note" style={{ marginTop: 0 }}>
        Con tu cuenta de Azure. Crea los recursos en la capa gratuita <b>F0</b>: no puede cobrarte.
        Además, al llegar al tope de abajo QuickSnap deja de enviar y usa lo de siempre.
      </p>
      {notice && <p className="note" role="status">{notice}</p>}
      {view.usage === null && (
        <p className="warning" role="alert">
          El contador de uso está dañado y no se envía nada.{" "}
          <button onClick={() => void invoke<View>("cloud_reset_usage").then(setView)}>Poner a cero</button>
        </p>
      )}
      <div className="group">
      {SERVICES.map(({ icon, name, kind, unit, title, help }) => {
        const service = view[name];
        const used = view.usage ? month(view.usage, kind, new Date()).total : 0;
        const share = service.limit ? used / service.limit : 1;
        return (
          <section key={name} className="cloud" aria-label={title}>
            <Row icon={icon} tile="#0a84ff" title={title} text={<span>{help}</span>} control={`azure-${name}`}>
              <input id={`azure-${name}`} type="checkbox" checked={service.on}
                onChange={(e) => void change(name, { on: e.target.checked })} />
            </Row>
            <form
              onSubmit={(event) => {
                event.preventDefault();
                const form = event.currentTarget;
                const data = new FormData(form);
                const value: Record<string, unknown> = { limit: Number(data.get("limit")) || 0 };
                if (data.get("key")) value.key = data.get("key");
                if (name === "translate") value.region = data.get("region");
                else value.endpoint = data.get("endpoint");
                void change(name, value).then(() => (form.elements.namedItem("key") as HTMLInputElement).value = "");
              }}
            >
              <input name="key" type="password" autoComplete="off" aria-label={`Clave de ${title}`}
                placeholder={service.hasKey ? "Clave guardada (escribe otra para cambiarla)" : "Clave"} />
              {name === "translate" ? (
                <input name="region" defaultValue={service.region} aria-label="Región" placeholder="Región (p. ej. westeurope)" />
              ) : (
                <input name="endpoint" defaultValue={service.endpoint} aria-label="Dirección del recurso"
                  placeholder="https://tu-recurso.cognitiveservices.azure.com" />
              )}
              <label className="limit">
                Tope al mes
                <input name="limit" type="number" min={0} max={service.free} defaultValue={service.limit} />
              </label>
              <span className="actions">
                <button className="field">Guardar</button>
                <button type="button" className="field" disabled={!service.hasKey || busy} onClick={() => void test(name)}>
                  Probar
                </button>
                {service.hasKey && (
                  <button type="button" onClick={() => void change(name, { key: "" })}>Borrar clave</button>
                )}
              </span>
            </form>
            {view.usage && (
              <>
                <div className="meter-label">
                  <span>{number(used)} de {number(service.limit)} {unit} este mes</span>
                  <span>{share >= 1 ? "⛔ Tope alcanzado" : share >= 0.8 ? "⚠ Cerca del tope" : `${Math.round(share * 100)} %`}</span>
                </div>
                <div className={`meter${share >= 0.8 ? " near" : ""}`} role="meter" aria-label={`Uso de ${title}`}
                  aria-valuemin={0} aria-valuemax={service.limit} aria-valuenow={used}>
                  <div style={{ width: `${Math.min(100, share * 100)}%` }} />
                </div>
                <Chart usage={view.usage} kind={kind} unit={unit} />
              </>
            )}
          </section>
        );
      })}
      </div>
      <p className="note">
        El contador es el de este equipo; el de Azure manda. «Traducir sin internet» del editor apaga también la nube.
      </p>
    </>
  );
}
