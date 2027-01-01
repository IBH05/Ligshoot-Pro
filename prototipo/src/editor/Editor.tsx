import { invoke } from "@tauri-apps/api/core";
import {
  ChevronLeft, Copy, Download, EyeOff, Languages, Maximize, Minus, Pin as PinIcon, Plus, Redo2, ScanSearch, Undo2,
} from "lucide-react";
import { useEffect, useLayoutEffect, useRef, useState, type CSSProperties } from "react";
import { Segmented, Slider } from "../controls";
import { Glass } from "../Glass";
import type { Entry } from "../types";
import { Icon } from "./icons";
import {
  bounds, boxHandles, brushRadius, censorKey, clampZoom, commit, empty, handles, hides, hit, moved, nextStep, redo, resize,
  resizeBox, snapCrop, textSize, undo,
  type Box, type History, type Item, type Point, type Tool,
} from "./model";
import { render } from "./render";
import { loadStyle, saveStyle } from "./style";
import { load, store, type Translation, type Work, type Block, seal } from "./persist";
import { advancedRequest, askEngine, CANCELLED, LANGUAGES, savedLanguage, saveLanguage, type Halfway } from "./engine";
import { Offline } from "./Offline";
import { everything, position as textAt, rects, selectedText, wordAt, type Line, type Range, links } from "./textlayer";
import "./editor.css";

const TOOLS: [Tool, string, string][] = [
  ["select", "v", "Seleccionar y mover"],
  ["arrow", "a", "Flecha"],
  ["line", "l", "Línea"],
  ["rect", "r", "Rectángulo"],
  ["ellipse", "e", "Elipse"],
  ["pen", "d", "Lápiz"],
  ["highlight", "h", "Resaltador"],
  ["text", "t", "Texto"],
  ["step", "n", "Pasos numerados"],
  ["pixelate", "p", "Pixelar (se puede llegar a reconstruir)"],
  ["blur", "b", "Desenfocar (se puede llegar a reconstruir)"],
  ["redact", "k", "Bloque sólido: la opción segura; al cerrar la captura queda grabado"],
  ["erase", "m", "Borrador mágico: pinta lo que quieras quitar"],
  ["eyedropper", "i", "Cuentagotas"],
  ["crop", "c", "Recortar (Enter aplica)"],
  ["text-select", "o", "Seleccionar el texto de la imagen"],
];
const ZOOM_STEP = 1.2;
const COLORS = ["#ff3b30", "#ff9500", "#ffcc00", "#34c759", "#0a84ff", "#bf5af2", "#ffffff", "#111111"];
const CLICK_TOOLS = new Set<Tool>(["select", "text", "step"]);
/** Se dibujan juntando todos los puntos por donde pasa el ratón. */
const FREEHAND = new Set<Tool>(["pen", "erase"]);

/** Volver a la misma captura conserva el deshacer. Solo la última: cada
 *  traducción es una imagen entera y no pueden irse acumulando. */
const saved = new Map<number, { history: History; translations: Translation[] }>();
function remember(id: number, work: { history: History; translations: Translation[] }) {
  saved.clear();
  saved.set(id, work);
}

/** Lo que se está haciendo con el ratón, aún fuera del historial. */
type Gesture =
  | { type: "draw"; start: Point; item: Item }
  | { type: "move"; start: Point; item: Item; original: Item }
  | { type: "resize"; handle: number; item: Item; original: Item }
  | { type: "crop"; start: Point; handle: number | null; original: Box | null };

type Props = { capture: Entry; onBack: () => void };

/** Antes de dejar tocar nada, recupera lo que ya se hizo sobre esta captura. */
export function Editor(props: Props) {
  const id = props.capture.id;
  const [initial, setInitial] = useState<{ work: Work | null; problem: string } | null>(
    () => (saved.has(id) || props.capture.temporary ? { work: null, problem: "" } : null),
  );
  useEffect(() => {
    if (initial) return;
    load(id).then(
      (work) => setInitial({ work, problem: "" }),
      (error) => setInitial({ work: null, problem: `No se recuperaron las anotaciones: ${error}` }),
    );
  }, [id]);
  return initial && <Workspace {...props} {...initial} />;
}

function Workspace({ capture, onBack, work, problem }: Props & { work: Work | null; problem: string }) {
  const [base, setBase] = useState<HTMLCanvasElement | null>(null);
  const [history, setHistory] = useState<History>(
    () => saved.get(capture.id)?.history ?? (work ? { ...empty, doc: work.doc } : empty),
  );
  const [translations, setTranslations] = useState<Translation[]>(
    () => saved.get(capture.id)?.translations ?? work?.translations ?? [],
  );
  const [layer, setLayer] = useState<{ key: string; lines: Line[] } | null>(null);
  const [range, setRange] = useState<Range | null>(null);
  const [busy, setBusy] = useState("");
  const [partial, setPartial] = useState<Halfway | null>(null);
  const [target, setTarget] = useState(savedLanguage);
  // La traducción en marcha, para poder cortarla.
  const [running, setRunning] = useState<AbortController | null>(null);
  // Ya se ve la rápida y se está mejorando: se puede seguir trabajando.
  const [improving, setImproving] = useState("");
  const latest = useRef<AbortController | null>(null);
  // Cuántas se han terminado de mejorar: entonces se vuelven a guardar.
  const [improved, setImproved] = useState(0);
  useEffect(() => () => running?.abort(), [running]); // también al salir del editor
  const [offline, setOffline] = useState(() => localStorage.getItem("offline") === "1");
  const [panel, setPanel] = useState(false);
  const [hovered, setHovered] = useState<Block | null>(null);
  const selecting = useRef<[number, number] | null>(null);
  const [gesture, setGesture] = useState<Gesture | null>(null);
  const [preferred] = useState(loadStyle);
  const [tool, setTool] = useState<Tool>(preferred.tool);
  const beforeDropper = useRef<Tool>(preferred.tool);
  const [drawing, setDrawing] = useState(preferred.drawing);
  const [own, setOwn] = useState(preferred.own);
  const color = own[tool] ?? drawing;
  const setColor = (value: string) =>
    tool in own ? setOwn({ ...own, [tool]: value }) : setDrawing(value);
  const [width, setWidth] = useState(preferred.width);
  useEffect(() => saveStyle({ tool, drawing, own, width }), [tool, drawing, own, width]);
  const [selected, setSelected] = useState<number | null>(null);
  const [typing, setTypingState] = useState<{ at: Point; text: string } | null>(null);
  // Quitar el cuadro dispara `blur`: la referencia evita añadirlo dos veces o tras Esc.
  const open = useRef(typing);
  const setTyping = (value: { at: Point; text: string } | null) => {
    open.current = value;
    setTypingState(value);
  };
  const [zoom, setZoom] = useState<number | null>(null); // null = ajustar a la ventana
  const [room, setRoom] = useState({ width: 800, height: 500 });
  const [cropping, setCropping] = useState<Box | null>(null);
  const [panning, setPanning] = useState(false);
  const space = useRef(false);
  const pan = useRef<Point | null>(null);
  const anchor = useRef<{ point: Point; x: number; y: number } | null>(null);
  const paper = useRef<HTMLDivElement>(null);
  const [notice, setNotice] = useState(problem);
  const canvas = useRef<HTMLCanvasElement>(null);
  const stage = useRef<HTMLDivElement>(null);
  const nextId = useRef(Math.max(0, ...history.doc.items.map((i) => i.id)) + 1);

  const whole: Box = { x: 0, y: 0, width: capture.width, height: capture.height };
  const view = history.doc.crop ?? whole;
  // Zoom 1 = un píxel de la imagen por píxel real de pantalla.
  const fitted = clampZoom(Math.min(
    1,
    (room.width * devicePixelRatio) / view.width,
    (room.height * devicePixelRatio) / view.height,
  ));
  const level = zoom ?? fitted;
  const scale = level / devicePixelRatio; // píxel de imagen -> píxel CSS

  useEffect(
    () => remember(capture.id, { history, translations }),
    [capture.id, history, translations],
  );

  // Cada cambio va a disco al poco de hacerlo, y lo pendiente al salir.
  const onDisk = useRef({ doc: history.doc, improved });
  const pending = useRef<(() => void) | null>(null);
  useEffect(() => {
    if (capture.temporary || (history.doc === onDisk.current.doc && improved === onDisk.current.improved)) return;
    const run = () => {
      pending.current = null;
      onDisk.current = { doc: history.doc, improved };
      store(capture.id, { doc: history.doc, translations }).catch((error) =>
        setNotice(`No se guardaron las anotaciones: ${error}`));
    };
    pending.current = run;
    const timer = setTimeout(run, 300);
    return () => clearTimeout(timer);
  }, [history.doc, improved]);
  // Al cerrar la captura se escribe lo pendiente y se graba lo tapado.
  const covered = useRef(false);
  covered.current = !capture.temporary && history.doc.items.some((item) => item.kind === "redact");
  useEffect(() => () => {
    pending.current?.();
    if (!covered.current) return;
    saved.delete(capture.id); // la próxima vez se lee la imagen ya grabada
    void seal(capture.id).catch((error) => invoke("log_error", { message: `No se grabó lo tapado: ${error}` }));
  }, []);

  useEffect(() => {
    void invoke<ArrayBuffer>("last_image", { id: capture.id })
      .then((buffer) => {
        const image = document.createElement("canvas");
        image.width = capture.width;
        image.height = capture.height;
        const pixels = new ImageData(new Uint8ClampedArray(buffer), capture.width, capture.height);
        image.getContext("2d")!.putImageData(pixels, 0, 0);
        setBase(image);
      })
      .catch((error) => setNotice(String(error)));
  }, [capture]);

  useLayoutEffect(() => {
    const element = stage.current!;
    // Sin el relleno, que es de las barras, y contando las de desplazamiento: si no, parpadearía.
    const { paddingLeft, paddingRight, paddingTop, paddingBottom } = getComputedStyle(element);
    const measure = () => setRoom({
      width: element.offsetWidth - parseFloat(paddingLeft) - parseFloat(paddingRight),
      height: element.offsetHeight - parseFloat(paddingTop) - parseFloat(paddingBottom),
    });
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    measure();
    return () => observer.disconnect();
  }, []);

  // Con la rueda, el punto bajo el cursor se queda donde estaba.
  useLayoutEffect(() => {
    const held = anchor.current;
    if (!held) return;
    anchor.current = null;
    const box = paper.current!.getBoundingClientRect();
    stage.current!.scrollLeft += box.left + (held.point[0] - view.x) * scale - held.x;
    stage.current!.scrollTop += box.top + (held.point[1] - view.y) * scale - held.y;
  }, [scale]);

  function zoomBy(factor: number, x?: number, y?: number) {
    const next = clampZoom(level * factor);
    if (next === level) return;
    if (x !== undefined && y !== undefined) {
      const box = paper.current!.getBoundingClientRect();
      anchor.current = { point: [view.x + (x - box.left) / scale, view.y + (y - box.top) / scale], x, y };
    }
    setZoom(next);
  }

  useEffect(() => {
    const element = stage.current!;
    const wheel = (event: WheelEvent) => {
      if (!event.ctrlKey) return;
      event.preventDefault(); // si no, amplía la interfaz entera
      zoomBy(event.deltaY < 0 ? ZOOM_STEP : 1 / ZOOM_STEP, event.clientX, event.clientY);
    };
    element.addEventListener("wheel", wheel, { passive: false });
    return () => element.removeEventListener("wheel", wheel);
  });

  const items = !gesture || gesture.type === "crop"
    ? history.doc.items
    : gesture.type === "draw"
      ? [...history.doc.items, gesture.item]
      : history.doc.items.map((i) => (i.id === gesture.item.id ? gesture.item : i));

  useLayoutEffect(() => {
    if (!base || !canvas.current) return;
    const context = canvas.current.getContext("2d")!;
    const stroke = gesture?.type === "draw" && gesture.item.kind === "erase" ? gesture.item : null;
    render(context, shownBase!, stroke ? history.doc.items : items, view);
    if (stroke) {
      context.strokeStyle = "#5b8cff66";
      context.lineWidth = brushRadius(stroke.width) * 2;
      context.lineCap = context.lineJoin = "round";
      context.beginPath();
      stroke.points.forEach(([x, y], i) => (i ? context.lineTo(x, y) : context.moveTo(x, y)));
      context.stroke();
    }
  });

  // -- texto ----------------------------------------------------------
  const translation = history.doc.translation === null ? null : translations[history.doc.translation];
  const shownBase = partial?.image ?? translation?.image ?? base;
  const censors = censorKey(history.doc.items);
  const layerKey = `${history.doc.translation}:${censors}`;
  // Una traducción ya trae dónde quedó cada palabra, si las censuras no cambiaron.
  const given = translation && translation.censors === censors ? translation.lines : null;
  const lines: Line[] = given ?? (layer?.key === layerKey ? layer.lines : []);
  const picked = useRef(range);
  picked.current = range;

  /** La imagen con solo las censuras: es lo único que el motor puede leer. */
  function readable(image: HTMLCanvasElement) {
    const output = document.createElement("canvas");
    output.width = image.width;
    output.height = image.height;
    render(output.getContext("2d")!, image, history.doc.items.filter(hides), whole);
    return output;
  }

  // Al elegir la herramienta, o si cambia lo que se ve, se vuelve a leer.
  useEffect(() => {
    // El motor atiende de una en una: mirar el original no corta lo que se está mejorando.
    if (tool !== "text-select" || !shownBase || busy || running || given || layer?.key === layerKey) return;
    setRange(null);
    setBusy("Leyendo el texto…");
    askEngine({ cmd: "ocr", offline }, [readable(shownBase)])
      .then((found) => {
        setLayer({ key: layerKey, lines: found.lines });
        if (found.notice) setNotice(found.notice);
        else if (!found.lines.length) setNotice("No se detectó texto");
      })
      .catch((error) => {
        setLayer({ key: layerKey, lines: [] }); // no reintentar en bucle
        setNotice(String(error));
      })
      .finally(() => setBusy(""));
  }, [tool, shownBase, layerKey, busy, running]);

  function show(index: number | null) {
    setRange(null);
    setHistory((h) => commit(h, { translation: index }));
  }

  function showOriginal() {
    if (history.doc.translation === null || busy) return;
    show(null);
    if (history.doc.items.some(hides)) setNotice("Texto original: revisa que las censuras sigan en su sitio");
  }

  /** La traducción va dibujada sobre la imagen; las ya hechas no se repiten. */
  async function translate(target: string) {
    if (!base || busy) return;
    const known = translations.findIndex((t) => t.target === target && t.censors === censors);
    if (known >= 0) {
      if (known !== history.doc.translation) show(known);
      return;
    }
    running?.abort(); // la que se estuviera mejorando se queda como está
    const controller = new AbortController();
    latest.current = controller;
    setRunning(controller);
    setBusy("Traduciendo…");
    const index = translations.length;
    let usable = false;
    /** La primera vez la enseña; después la cambia en su sitio. */
    const place = ({ image, lines, blocks }: Pick<Translation, "lines" | "blocks"> & { image: HTMLCanvasElement | null }) => {
      const made: Translation = { image: image!, lines, blocks, target, censors };
      const again = usable;
      setTranslations((list) => (again ? list.map((old, i) => (i === index ? made : old)) : [...list, made]));
      setRange(null);
      if (again) return;
      show(index);
      setTool("text-select");
    };
    try {
      const found = await askEngine({ cmd: "translate", target, offline, advanced: advancedRequest() },
        [base, readable(base)], (next) => {
          if (!next.usable) {
            setPartial(next);
            return setBusy(`Traduciendo… ${next.done} de ${next.total}`);
          }
          // Mientras se elige texto no se mueve; el siguiente avance lo trae todo.
          if (!usable || !(picked.current || selecting.current)) place(next);
          usable = true;
          setBusy("");
          setImproving(`Mejorando la traducción… ${next.done} de ${next.total}`);
        }, controller.signal);
      place(found);
      if (usable) setImproved((count) => count + 1);
      if (found.notice) setNotice(found.notice);
    } catch (error) {
      if (usable) setImproved((count) => count + 1);
      setNotice(error !== CANCELLED ? String(error)
        : usable ? "La traducción se queda como está" : "Traducción cancelada");
    } finally {
      if (latest.current === controller) { // si no, lo que se ve ya es de otra
        setRunning(null);
        setPartial(null);
        setImproving("");
        if (!usable) setBusy("");
      }
    }
  }

  async function censor() {
    if (!base || busy) return;
    running?.abort();
    setBusy("Buscando datos sensibles…");
    try {
      // También en la original: al volver a ella el dato sigue tapado.
      const images = [readable(base)];
      if (translation) images.push(readable(translation.image));
      const { boxes } = await askEngine({ cmd: "censor", images: images.length }, images);
      const found: Item[] = boxes.map(([x, y, w, h]) => ({
        id: nextId.current++, kind: "redact", color: own.redact!, width: 4,
        points: [[x - 3, y - 2], [x + w + 3, y + h + 2]],
      }));
      if (found.length) setHistory((h) => commit(h, { items: [...h.doc.items, ...found] }));
      setNotice(found.length
        ? `${found.length === 1 ? "1 zona censurada" : `${found.length} zonas censuradas`} · comprueba que no falte nada`
        : "No se detectaron datos sensibles; revísalo igualmente");
    } catch (error) {
      setNotice(String(error));
    } finally {
      setBusy("");
    }
  }

  function copyText() {
    const text = selectedText(lines, range);
    if (!text) return false;
    void navigator.clipboard.writeText(text).then(
      () => setNotice("Texto copiado"),
      () => setNotice("No se pudo copiar el texto"),
    );
    return true;
  }

  const current = items.find((i) => i.id === selected);

  function add(item: Item) {
    setHistory((h) => commit(h, { items: [...h.doc.items, item] }));
  }

  function finishText() {
    const written = open.current;
    setTyping(null);
    if (written?.text.trim()) {
      add({ id: nextId.current++, kind: "text", points: [written.at], color, width, text: written.text.trimEnd() });
    }
  }

  function remove() {
    if (selected === null) return;
    setHistory((h) => commit(h, { items: h.doc.items.filter((i) => i.id !== selected) }));
    setSelected(null);
  }

  function restyle(change: Partial<Item>, key?: string) {
    if (selected === null) return;
    setHistory((h) =>
      commit(h, { items: h.doc.items.map((i) => (i.id === selected ? { ...i, ...change } : i)) }, key));
  }

  /** Toma el color que se ve y vuelve a la herramienta de antes. */
  function pick([x, y]: Point) {
    const inside = (v: number, size: number) => Math.min(size - 1, Math.max(0, Math.floor(v)));
    const pixel = canvas.current!.getContext("2d")!
      .getImageData(inside(x - view.x, view.width), inside(y - view.y, view.height), 1, 1).data;
    const value = `#${[...pixel.slice(0, 3)].map((v) => v.toString(16).padStart(2, "0")).join("")}`;
    const back = beforeDropper.current;
    if (back in own) setOwn({ ...own, [back]: value });
    else setDrawing(value);
    setTool(back);
    void navigator.clipboard.writeText(value).then(
      () => setNotice(`${value} copiado`),
      () => setNotice(`Color ${value}`),
    );
  }

  function choose(next: Tool) {
    finishText();
    if (next === "eyedropper" && tool !== "eyedropper") beforeDropper.current = tool;
    setTool(next);
    setCropping(null);
    if (next !== "select") setSelected(null);
  }

  function applyCrop() {
    if (!cropping) return;
    setHistory((h) => commit(h, { crop: cropping }));
    setZoom(null);
    choose("select");
  }

  function position(event: React.PointerEvent): Point {
    const box = canvas.current!.getBoundingClientRect();
    const clamp = (value: number, min: number, size: number) => Math.max(min, Math.min(min + size, value));
    return [
      clamp(view.x + ((event.clientX - box.left) * view.width) / box.width, view.x, view.width),
      clamp(view.y + ((event.clientY - box.top) * view.height) / box.height, view.y, view.height),
    ];
  }

  /** Índice del tirador bajo el punto, o -1. */
  function grabbed(points: Point[], [x, y]: Point) {
    const reach = 8 / scale;
    return points.findIndex(([hx, hy]) => Math.abs(hx - x) <= reach && Math.abs(hy - y) <= reach);
  }

  function down(event: React.PointerEvent) {
    if (event.button !== 0 || !base) return;
    if (typing) return finishText();
    const point = position(event);
    if (tool === "eyedropper") return pick(point);
    if (tool === "text-select") {
      const at = textAt(lines, point);
      event.currentTarget.setPointerCapture(event.pointerId);
      selecting.current = at;
      return setRange(null);
    }
    if (tool === "crop") {
      event.currentTarget.setPointerCapture(event.pointerId);
      const handle = cropping ? grabbed(boxHandles(cropping), point) : -1;
      return setGesture({ type: "crop", start: point, handle: handle < 0 ? null : handle, original: cropping });
    }
    // Los tiradores del objeto elegido mandan sobre la herramienta activa.
    const chosen = history.doc.items.find((i) => i.id === selected);
    const handle = chosen ? grabbed(handles(chosen), point) : -1;
    if (chosen && handle >= 0) {
      event.currentTarget.setPointerCapture(event.pointerId);
      return setGesture({ type: "resize", handle, item: chosen, original: chosen });
    }
    if (tool === "text") {
      event.preventDefault(); // que el clic no le quite el foco al cuadro nuevo
      return setTyping({ at: point, text: "" });
    }
    if (tool === "step") {
      return add({ id: nextId.current++, kind: "step", points: [point], color, width, step: nextStep(history.doc.items) });
    }
    event.currentTarget.setPointerCapture(event.pointerId);
    if (tool === "select") {
      const found = hit(history.doc.items, point, 6 / scale);
      setSelected(found?.id ?? null);
      if (found) setGesture({ type: "move", start: point, item: found, original: found });
      return;
    }
    const points: Point[] = [point, point];
    setSelected(null);
    setGesture({ type: "draw", start: point, item: { id: nextId.current++, kind: tool, points, color, width } });
  }

  function move(event: React.PointerEvent) {
    const [px, py] = position(event);
    const reading = tool === "text-select" || tool === "select";
    setHovered((reading && !selecting.current && !gesture && translation?.blocks?.find((b) =>
      px >= b.x && px <= b.x + b.width && py >= b.y && py <= b.y + b.height)) || null);
    if (selecting.current) {
      const to = textAt(lines, position(event));
      if (to) setRange([selecting.current, to]);
      return;
    }
    if (!gesture) return;
    const point = position(event);
    if (gesture.type === "crop") {
      const { start, handle, original } = gesture;
      const box = original && handle !== null
        ? resizeBox(original, handle, point)
        : {
            x: Math.min(start[0], point[0]), y: Math.min(start[1], point[1]),
            width: Math.abs(point[0] - start[0]), height: Math.abs(point[1] - start[1]),
          };
      return setCropping(snapCrop(box, view));
    }
    if (gesture.type === "resize") {
      return setGesture({ ...gesture, item: resize(gesture.original, gesture.handle, point) });
    }
    const { start, item } = gesture;
    if (gesture.type === "move") {
      setGesture({ ...gesture, item: moved(gesture.original, point[0] - start[0], point[1] - start[1]) });
    } else if (FREEHAND.has(item.kind)) {
      setGesture({ ...gesture, item: { ...item, points: [...item.points, point] } });
    } else {
      setGesture({ ...gesture, item: { ...item, points: [start, point] } });
    }
  }

  function up() {
    selecting.current = null;
    if (!gesture) return;
    setGesture(null);
    if (gesture.type === "crop") return;
    const { item } = gesture;
    if (gesture.type !== "draw") {
      if (JSON.stringify(item.points) !== JSON.stringify(gesture.original.points)) {
        setHistory((h) => commit(h, { items: h.doc.items.map((i) => (i.id === item.id ? item : i)) }));
      }
      return;
    }
    const box = bounds(item);
    if (box.width + box.height < 4) return;
    add(item);
    if (!FREEHAND.has(item.kind)) setSelected(item.id); // listo para ajustarlo
  }

  // Desplazar: botón central, o barra espaciadora y arrastrar.
  function panStart(event: React.PointerEvent) {
    if (event.button !== 1 && !(space.current && event.button === 0)) return;
    event.preventDefault();
    event.stopPropagation();
    pan.current = [event.clientX, event.clientY];
    event.currentTarget.setPointerCapture(event.pointerId);
  }

  function panMove(event: React.PointerEvent) {
    if (!pan.current) return;
    stage.current!.scrollLeft -= event.clientX - pan.current[0];
    stage.current!.scrollTop -= event.clientY - pan.current[1];
    pan.current = [event.clientX, event.clientY];
  }

  /** Lo que se ve, ya anotado; `null` si no se puede sacar todavía. */
  function result() {
    if (!base) return null;
    if (busy) {
      setNotice("Espera a que termine"); // no sacar nada a medias
      return null;
    }
    const output = document.createElement("canvas");
    output.width = view.width;
    output.height = view.height;
    const context = output.getContext("2d")!;
    render(context, shownBase!, history.doc.items, view);
    return output;
  }

  async function deliver(save: boolean, pin = false) {
    const output = result();
    if (!output) return;
    const context = output.getContext("2d")!;
    const pixels = context.getImageData(0, 0, output.width, output.height).data;
    try {
      const path = await invoke<string | null>("export", new Uint8Array(pixels.buffer), {
        headers: { width: String(output.width), height: String(output.height), save: String(save), pin: String(pin) },
      });
      setNotice(path ? `Guardada en ${path}` : pin ? "Fijada en pantalla" : "Copiada al portapapeles");
    } catch (error) {
      setNotice(String(error));
    }
  }

  async function lens() {
    const output = result();
    if (!output) return;
    // Lens no necesita más: así la subida es rápida.
    const shrink = Math.min(1, 1600 / Math.max(output.width, output.height));
    const small = document.createElement("canvas");
    small.width = Math.max(1, Math.round(output.width * shrink));
    small.height = Math.max(1, Math.round(output.height * shrink));
    const context = small.getContext("2d")!;
    context.imageSmoothingQuality = "high";
    context.drawImage(output, 0, 0, small.width, small.height);
    try {
      const png = await new Promise<Blob | null>((done) => small.toBlob(done, "image/png"));
      if (!png) throw "No se pudo preparar la imagen";
      await invoke("lens", new Uint8Array(await png.arrayBuffer()));
      setNotice("Abriendo Google Lens en el navegador…");
    } catch (error) {
      setNotice(String(error));
    }
  }

  useEffect(() => {
    const key = (event: KeyboardEvent) => {
      if (event.target instanceof HTMLTextAreaElement) return;
      const letter = event.key.toLowerCase();
      if (event.ctrlKey) {
        const run = {
          z: () => setHistory(event.shiftKey ? redo : undo),
          y: () => setHistory(redo),
          c: () => void (tool === "text-select" && copyText() ? null : deliver(false)),
          a: tool === "text-select" ? () => setRange(everything(lines)) : undefined,
          s: () => void deliver(true),
          h: () => void censor(),
          "0": () => setZoom(null),
          "1": () => setZoom(1),
          "+": () => zoomBy(ZOOM_STEP),
          "=": () => zoomBy(ZOOM_STEP),
          "-": () => zoomBy(1 / ZOOM_STEP),
        }[letter];
        if (run) {
          event.preventDefault();
          run();
        }
      } else if (event.key === " ") {
        event.preventDefault(); // no pulsar el botón enfocado
        space.current = true;
        setPanning(true);
      } else if (event.key === "Enter" && cropping) {
        event.preventDefault();
        applyCrop();
      } else if (event.key === "Delete" || event.key === "Backspace") {
        remove();
      } else if (event.key === "Escape") {
        if (running) running.abort();
        else if (cropping) setCropping(null);
        else if (selected !== null) setSelected(null);
        else onBack();
      } else {
        const found = TOOLS.find((t) => t[1] === letter);
        if (found) choose(found[0]);
      }
    };
    const release = (event: KeyboardEvent) => {
      if (event.key !== " ") return;
      event.preventDefault();
      space.current = false;
      setPanning(false);
    };
    addEventListener("keydown", key);
    addEventListener("keyup", release);
    return () => {
      removeEventListener("keydown", key);
      removeEventListener("keyup", release);
    };
  });

  useEffect(() => {
    if (!notice) return;
    const timer = setTimeout(() => setNotice(""), 4000);
    return () => clearTimeout(timer);
  }, [notice]);

  const outline = current && bounds(current);
  const place = (box: Box) => ({
    left: (box.x - view.x) * scale, top: (box.y - view.y) * scale,
    width: box.width * scale, height: box.height * scale,
  });
  const dots = tool === "crop" ? (cropping ? boxHandles(cropping) : []) : current ? handles(current) : [];
  const cursor = panning ? "grab"
    : tool === "text" || tool === "text-select" ? "text"
    : CLICK_TOOLS.has(tool) ? "default" : "crosshair";

  return (
    <div className="editor">
      <header>
        <Glass as="button" className="back" onClick={onBack} aria-label="Volver" title="Volver (Esc)"><ChevronLeft /></Glass>
        <Glass as="span" className="actions">
          <button className="round" onClick={() => setHistory(undo)} disabled={!history.past.length} aria-label="Deshacer" title="Deshacer (Ctrl+Z)">
            <Undo2 />
          </button>
          <button className="round" onClick={() => setHistory(redo)} disabled={!history.future.length} aria-label="Rehacer" title="Rehacer (Ctrl+Y)">
            <Redo2 />
          </button>
        </Glass>
        <span className="space" />
        <Glass as="span" className="actions">
          <button
            onClick={() => void censor()}
            disabled={!!busy}
            title="Tapar correos, teléfonos, tarjetas y claves (Ctrl+H)"
          >
            <EyeOff /> Censurar
          </button>
          <button
            onClick={() => void translate(target)}
            disabled={!!busy || history.doc.translation !== null}
            title="Traducir sobre la imagen. En línea envía el texto leído a Google."
          >
            <Languages /> Traducir
          </button>
          <select value={target} aria-label="Idioma" disabled={!!busy}
            onChange={(e) => {
              setTarget(e.target.value);
              saveLanguage(e.target.value);
              // Con la traducción a la vista, cambiar de idioma la rehace.
              if (history.doc.translation !== null) void translate(e.target.value);
            }}>
            {LANGUAGES.map(([code, name]) => (
              <option key={code} value={code}>{name}</option>
            ))}
          </select>
        </Glass>
        <Glass as="span" className="actions">
          <button className="round" onClick={() => void lens()} aria-label="Lens" title="Buscar con Google Lens: la imagen se envía a Google">
            <ScanSearch />
          </button>
          <button className="round" onClick={() => void deliver(false, true)} aria-label="Fijar" title="Dejarla encima de las demás ventanas">
            <PinIcon />
          </button>
          <button className="round" onClick={() => void deliver(true)} aria-label="Guardar" title="Guardar (Ctrl+S)"><Download /></button>
          <button className="primary" onClick={() => void deliver(false)} title="Ctrl+C"><Copy /> Copiar</button>
        </Glass>
      </header>
      <Glass as="nav">
        <div>
          {TOOLS.map(([value, letter, name]) => (
            <button
              key={value}
              className={tool === value ? "active" : ""}
              title={`${name} (${letter.toUpperCase()})`}
              aria-label={name}
              aria-pressed={tool === value}
              onClick={() => choose(value)}
            >
              <Icon tool={value} />
            </button>
          ))}
          <div className="style">
            {(COLORS.includes(color) ? COLORS : [...COLORS, color]).map((value) => (
              <button
                key={value}
                className={(current?.color ?? color) === value ? "tint active" : "tint"}
                style={{ "--ink": value } as CSSProperties}
                aria-label={`Color ${value}`}
                onClick={() => {
                  setColor(value);
                  restyle({ color: value });
                }}
              />
            ))}
          </div>
          <Slider
            min={1} max={16} aria-label="Grosor" title="Grosor" value={current?.width ?? width}
            onChange={(event) => {
              const value = Number(event.target.value);
              setWidth(value);
              restyle({ width: value }, `width-${selected}`);
            }}
          />
        </div>
      </Glass>
      <div
        className={`board${panning ? " panning" : ""}`}
        ref={stage}
        onPointerDownCapture={panStart}
        onPointerMove={panMove}
        onPointerUp={() => (pan.current = null)}
      >
        <div className="paper" ref={paper} style={{ width: view.width * scale, height: view.height * scale }}>
          <canvas
            ref={canvas}
            width={view.width}
            height={view.height}
            style={{ cursor, imageRendering: level >= 2 ? "pixelated" : "auto" }}
            onPointerDown={down}
            onPointerMove={move}
            onPointerUp={up}
            onPointerLeave={() => setHovered(null)}
            onDoubleClick={(event) => {
              const at = tool === "text-select" ? textAt(lines, position(event as never)) : null;
              if (at) setRange(wordAt(lines, at));
            }}
          />
          {hovered && translation && (
            <div className="original" role="tooltip" style={{
              left: (hovered.x - view.x) * scale,
              top: (hovered.y + hovered.height - view.y) * scale + 6,
              minWidth: Math.min(220, hovered.width * scale),
            }}>
              {hovered.original}
            </div>
          )}
          {tool === "text-select" &&
            lines.map((line, i) => <div key={i} className="textline" style={place(line)} />)}
          {tool === "text-select" &&
            rects(lines, range).map((box, i) => <div key={i} className="textpick" style={place(box)} />)}
          {outline && current.kind !== "arrow" && current.kind !== "line" && <div className="outline" style={place(outline)} />}
          {tool === "crop" && cropping && <div className="cropbox" style={place(cropping)} />}
          {dots.map(([x, y], i) => (
            <i key={i} className="dot" style={{ left: (x - view.x) * scale, top: (y - view.y) * scale }} />
          ))}
          {typing && (
            <textarea
              autoFocus
              value={typing.text}
              rows={typing.text.split("\n").length}
              style={{
                left: (typing.at[0] - view.x) * scale, top: (typing.at[1] - view.y) * scale,
                fontSize: textSize(width) * scale, color,
              }}
              onChange={(event) => setTyping({ ...typing, text: event.target.value })}
              onBlur={finishText}
              onKeyDown={(event) => {
                if (event.key === "Escape") setTyping(null);
                if (event.key === "Enter" && !event.shiftKey) {
                  event.preventDefault();
                  finishText();
                }
              }}
            />
          )}
        </div>
      </div>
      <footer>
        <Glass as="span" className="actions">
          <span>{view.width} × {view.height} px</span>
          {history.doc.crop && (
            <button onClick={() => setHistory((h) => commit(h, { crop: null }))}>Quitar recorte</button>
          )}
          <button onClick={() => setPanel(!panel)} aria-expanded={panel}>Traductor…</button>
        </Glass>
        <span className="space" />
        {cropping ? (
          <Glass as="span" className="actions arrive">
            <span>{cropping.width} × {cropping.height}</span>
            <button onClick={() => setCropping(null)}>Cancelar</button>
            <button className="primary" onClick={applyCrop}>Aplicar recorte</button>
          </Glass>
        ) : (translation || translations.length > 0) && (
          <Glass className="versions arrive">
            <Segmented
              label="Versión de la imagen" value={translation ? "translated" : "original"} disabled={!!busy}
              options={[["original", "Original"], ["translated", "Traducción"]]}
              onChange={(value) => (value === "original" ? showOriginal() : void translate(target))}
            />
          </Glass>
        )}
        <span className="space" />
        <Glass as="span" className="actions">
          <button className="round" onClick={() => zoomBy(1 / ZOOM_STEP)} title="Alejar (Ctrl −)" aria-label="Alejar"><Minus /></button>
          <button className="level" onClick={() => setZoom(1)} title="Tamaño real (Ctrl 1)" aria-label="Tamaño real">
            {Math.round(level * 100)} %
          </button>
          <button className="round" onClick={() => zoomBy(ZOOM_STEP)} title="Acercar (Ctrl +)" aria-label="Acercar"><Plus /></button>
          <button className="round" onClick={() => setZoom(null)} title="Ajustar a la ventana (Ctrl 0)" aria-label="Ajustar"><Maximize /></button>
        </Glass>
      </footer>
      {panel && (
        <Offline
          always={offline}
          onAlways={(value) => {
            localStorage.setItem("offline", value ? "1" : "0");
            setOffline(value);
          }}
        />
      )}
      {tool === "text-select" && links(lines).length > 0 && (
        <div className="links" aria-label="Enlaces en la imagen">
          {links(lines).slice(0, 4).map((link) => (
            <button key={link.url} title={`Abrir ${link.url}`}
              onClick={() => void invoke("open_link", { url: link.url }).catch((error) => setNotice(String(error)))}>
              {link.text} ↗
            </button>
          ))}
        </div>
      )}
      {(busy || notice || improving) && (
        <Glass as="p" className="toast arrive" role="status">
          <span>{busy || notice || improving}</span>
          {running && (busy || !notice) && (
            <button className="field" onClick={() => running.abort()} title="Esc">{busy ? "Cancelar" : "Dejar así"}</button>
          )}
        </Glass>
      )}
    </div>
  );
}
