import type { LucideIcon } from "lucide-react";
import type { CSSProperties, InputHTMLAttributes, ReactNode } from "react";

type Option<T extends string> = [value: T, name: string];

/** Opciones a la vista con una pastilla que se desliza a la elegida. */
export function Segmented<T extends string>({ label, options, value, disabled, onChange }: {
  label: string; options: Option<T>[]; value: T; disabled?: boolean; onChange: (value: T) => void;
}) {
  const at = options.findIndex(([option]) => option === value);
  return (
    <div className="segmented" role="group" aria-label={label} style={{ "--count": options.length, "--at": at } as CSSProperties}>
      {options.map(([option, name]) => (
        <button key={option} type="button" aria-pressed={option === value} disabled={disabled} onClick={() => onChange(option)}>
          {name}
        </button>
      ))}
    </div>
  );
}

/** Deslizador con lo recorrido en color. */
export function Slider({ value, min, max, ...rest }: InputHTMLAttributes<HTMLInputElement> & { value: number; min: number; max: number }) {
  const share = ((value - min) / (max - min)) * 100;
  return <input type="range" {...{ min, max, value }} style={{ "--share": `${share}%` } as CSSProperties} {...rest} />;
}

/** Una fila de los ajustes: icono, qué es y su control. Con `control`, pulsar el texto también lo cambia. */
export function Row({ icon: Glyph, tile, title, text, control, children }: {
  icon: LucideIcon; tile: string; title: ReactNode; text: ReactNode; control?: string; children?: ReactNode;
}) {
  const Words = control ? "label" : "div";
  return (
    <section className="row">
      <i className="tile" style={{ backgroundColor: tile }}><Glyph /></i>
      <Words className="words" htmlFor={control}>
        <b>{title}</b>
        {text}
      </Words>
      {children}
    </section>
  );
}

/** El icono de la app. */
export const Logo = () => (
  <svg viewBox="0 0 64 64" aria-hidden="true">
    <defs>
      <linearGradient id="logo" x2="0.4" y2="1"><stop stopColor="#6fb0ff" /><stop offset="1" stopColor="#0a5ce0" /></linearGradient>
    </defs>
    <rect x="1" y="1" width="62" height="62" rx="16" fill="url(#logo)" />
    <rect x="1.5" y="1.5" width="61" height="61" rx="15.5" fill="none" stroke="#fff" strokeOpacity="0.38" />
    <path d="M17 26v-6a3 3 0 0 1 3-3h6M38 17h6a3 3 0 0 1 3 3v6M47 38v6a3 3 0 0 1-3 3h-6M26 47h-6a3 3 0 0 1-3-3v-6"
      fill="none" stroke="#fff" strokeWidth="5" strokeLinecap="round" strokeLinejoin="round" />
  </svg>
);
