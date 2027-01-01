import { useCallback, type ComponentProps, type ElementType, type Ref } from "react";

/* Cristal para lo que flota sobre el contenido: barras, menús y avisos. Lo que
 * hay detrás se desenfoca y, junto al borde, se curva como en un cristal grueso. */

const BEZEL = 16; // ancho del borde que curva
const DEPTH = 24; // cuánto lo desplaza, en píxeles
const SVG = "http://www.w3.org/2000/svg";

/** Hacia dónde mirar en cada punto: rojo, horizontal; verde, vertical; gris, recto. */
function bend(width: number, height: number, radius: number) {
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  const context = canvas.getContext("2d")!;
  const image = context.createImageData(width, height);
  const bezel = Math.min(BEZEL, width / 2, height / 2);
  for (let y = 0, at = 0; y < height; y++) {
    for (let x = 0; x < width; x++, at += 4) {
      const dx = x + 0.5 - width / 2;
      const dy = y + 0.5 - height / 2;
      const qx = Math.abs(dx) - (width / 2 - radius);
      const qy = Math.abs(dy) - (height / 2 - radius);
      const corner = qx > 0 && qy > 0;
      const length = corner ? Math.hypot(qx, qy) : Math.max(qx, qy);
      const inside = Math.min(1, Math.max(0, (radius - length) / bezel));
      const force = 127 * (1 - inside) ** 2.2;
      const nx = corner ? qx / length : qx > qy ? 1 : 0;
      const ny = corner ? qy / length : qx > qy ? 0 : 1;
      image.data[at] = 128 - force * nx * Math.sign(dx);
      image.data[at + 1] = 128 - force * ny * Math.sign(dy);
      image.data[at + 2] = 128;
      image.data[at + 3] = 255;
    }
  }
  context.putImageData(image, 0, 0);
  return canvas.toDataURL();
}

let holder: SVGSVGElement | null = null;
let next = 0;

function node(name: string, attributes: Record<string, string | number>) {
  const element = document.createElementNS(SVG, name);
  for (const [key, value] of Object.entries(attributes)) element.setAttribute(key, String(value));
  return element;
}

/** Pone la curva a `element` y la rehace si cambia de tamaño. Devuelve cómo quitarla. */
function lens(element: HTMLElement) {
  if (!holder) {
    holder = node("svg", { width: 0, height: 0, "aria-hidden": "true", style: "position:absolute" }) as SVGSVGElement;
    document.body.append(holder);
  }
  let filter: SVGElement | null = null;
  let size = "";
  const fit = () => {
    const width = element.offsetWidth;
    const height = element.offsetHeight;
    if (!width || !height || size === `${width}×${height}`) return;
    size = `${width}×${height}`;
    const radius = Math.min(parseFloat(getComputedStyle(element).borderTopLeftRadius) || 0, width / 2, height / 2);
    const area = { x: 0, y: 0, width, height };
    // Otro nombre cada vez: con el mismo, el navegador no vuelve a pintar.
    const id = `lens-${next++}`;
    const fresh = node("filter", {
      id, ...area, filterUnits: "userSpaceOnUse", primitiveUnits: "userSpaceOnUse", "color-interpolation-filters": "sRGB",
    });
    fresh.append(
      node("feGaussianBlur", { in: "SourceGraphic", stdDeviation: 5, result: "soft" }),
      node("feImage", { href: bend(width, height, radius), ...area, preserveAspectRatio: "none", result: "map" }),
      node("feDisplacementMap", {
        in: "soft", in2: "map", scale: DEPTH * 2, xChannelSelector: "R", yChannelSelector: "G", result: "bent",
      }),
      node("feColorMatrix", { in: "bent", type: "saturate", values: 1.9 }),
    );
    holder!.append(fresh);
    filter?.remove();
    filter = fresh;
    element.style.setProperty("--lens", `url(#${id})`);
  };
  // El brillo sigue al ratón.
  const shine = (event: PointerEvent) => {
    const box = element.getBoundingClientRect();
    element.style.setProperty("--x", `${event.clientX - box.left}px`);
    element.style.setProperty("--y", `${event.clientY - box.top}px`);
  };
  const observer = new ResizeObserver(fit);
  observer.observe(element);
  element.addEventListener("pointermove", shine);
  fit();
  return () => {
    observer.disconnect();
    element.removeEventListener("pointermove", shine);
    filter?.remove();
  };
}

type Props<T extends ElementType> = { as?: T; ref?: Ref<HTMLElement> } & Omit<ComponentProps<T>, "as" | "ref">;

export function Glass<T extends ElementType = "div">({ as, ref, className, ...rest }: Props<T>) {
  const Tag: ElementType = as ?? "div";
  const attach = useCallback((element: HTMLElement) => {
    if (typeof ref === "function") ref(element);
    else if (ref) ref.current = element;
    const stop = lens(element);
    return () => {
      stop();
      if (ref && typeof ref !== "function") ref.current = null;
    };
  }, []);
  return <Tag ref={attach} className={className ? `glass ${className}` : "glass"} {...rest} />;
}
