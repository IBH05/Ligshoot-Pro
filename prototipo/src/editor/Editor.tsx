import { invoke } from "@tauri-apps/api/core";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import type { Report } from "../types";
import { Icon } from "./icons";
import {
  commit, empty, hit, moved, nextStep, redo, textSize, undo, bounds,
  type History, type Item, type Point, type Tool,
} from "./model";
import { render } from "./render";
import "./editor.css";

const TOOLS: [Tool, string, string][] = [
  ["select", "v", "Seleccionar y mover"],
  ["arrow", "a", "Flecha"],
  ["rect", "r", "Rectángulo"],
  ["ellipse", "e", "Elipse"],
  ["pen", "d", "Lápiz"],
  ["highlight", "h", "Resaltador"],
  ["text", "t", "Texto"],
  ["step", "n", "Pasos numerados"],
  ["pixelate", "p", "Pixelar (se puede llegar a reconstruir)"],
  ["redact", "k", "Bloque sólido: la opción segura para secretos"],
];
const COLORS = ["#ff3b30", "#ff9500", "#ffcc00", "#34c759", "#0a84ff", "#bf5af2", "#ffffff", "#111111"];
/** Como en la app actual: estos no heredan el color de dibujo. */
const OWN_COLORS: Partial<Record<Tool, string>> = { highlight: "#ffcc00", redact: "#111111" };
const CLICK_TOOLS = new Set<Tool>(["select", "text", "step"]);

/** Volver a una captura no pierde lo anotado mientras la app siga abierta. */
const saved = new Map<number, History>();

interface Gesture {
  start: Point;
  /** Lo que se está dibujando o moviendo, aún fuera del historial. */
  item: Item;
  original?: Item;
}

export function Editor({ capture, onBack }: { capture: Report; onBack: () => void }) {
  const [base, setBase] = useState<HTMLCanvasElement | null>(null);
  const [history, setHistory] = useState(() => saved.get(capture.id) ?? empty);
  const [gesture, setGesture] = useState<Gesture | null>(null);
  const [tool, setTool] = useState<Tool>("arrow");
  const [drawing, setDrawing] = useState(COLORS[0]);
  const [own, setOwn] = useState(OWN_COLORS);
  const color = own[tool] ?? drawing;
  const setColor = (value: string) =>
    tool in own ? setOwn({ ...own, [tool]: value }) : setDrawing(value);
  const [width, setWidth] = useState(4);
  const [selected, setSelected] = useState<number | null>(null);
  const [typing, setTypingState] = useState<{ at: Point; text: string } | null>(null);
  // Quitar el cuadro dispara `blur`: la referencia evita añadirlo dos veces o tras Esc.
  const open = useRef(typing);
  const setTyping = (value: { at: Point; text: string } | null) => {
    open.current = value;
    setTypingState(value);
  };
  const [scale, setScale] = useState(1);
  const [notice, setNotice] = useState("");
  const canvas = useRef<HTMLCanvasElement>(null);
  const stage = useRef<HTMLDivElement>(null);
  const nextId = useRef(Math.max(0, ...history.items.map((i) => i.id)) + 1);

  useEffect(() => void saved.set(capture.id, history), [capture.id, history]);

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

  // Ajusta a la ventana sin ampliar más allá de un píxel de imagen por píxel real.
  useLayoutEffect(() => {
    const element = stage.current!;
    const fit = () =>
      setScale(Math.min(
        1 / devicePixelRatio,
        (element.clientWidth - 32) / capture.width,
        (element.clientHeight - 32) / capture.height,
      ));
    const observer = new ResizeObserver(fit);
    observer.observe(element);
    fit();
    return () => observer.disconnect();
  }, [capture]);

  const items = !gesture
    ? history.items
    : gesture.original
      ? history.items.map((i) => (i.id === gesture.item.id ? gesture.item : i))
      : [...history.items, gesture.item];

  useLayoutEffect(() => {
    if (!base || !canvas.current) return;
    const context = canvas.current.getContext("2d")!;
    render(context, base, items);
  });

  const current = items.find((i) => i.id === selected);

  function add(item: Item) {
    setHistory((h) => commit(h, [...h.items, item]));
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
    setHistory((h) => commit(h, h.items.filter((i) => i.id !== selected)));
    setSelected(null);
  }

  function restyle(change: Partial<Item>, key?: string) {
    if (selected === null) return;
    setHistory((h) => commit(h, h.items.map((i) => (i.id === selected ? { ...i, ...change } : i)), key));
  }

  function choose(next: Tool) {
    finishText();
    setTool(next);
    if (next !== "select") setSelected(null);
  }

  function position(event: React.PointerEvent): Point {
    const box = canvas.current!.getBoundingClientRect();
    const clamp = (value: number, max: number) => Math.max(0, Math.min(max, value));
    return [
      clamp(((event.clientX - box.left) * capture.width) / box.width, capture.width),
      clamp(((event.clientY - box.top) * capture.height) / box.height, capture.height),
    ];
  }

  function down(event: React.PointerEvent) {
    if (event.button !== 0 || !base) return;
    if (typing) return finishText();
    const point = position(event);
    if (tool === "text") {
      event.preventDefault(); // que el clic no le quite el foco al cuadro nuevo
      return setTyping({ at: point, text: "" });
    }
    if (tool === "step") {
      return add({ id: nextId.current++, kind: "step", points: [point], color, width, step: nextStep(history.items) });
    }
    event.currentTarget.setPointerCapture(event.pointerId);
    if (tool === "select") {
      const found = hit(history.items, point, 6 / scale);
      setSelected(found?.id ?? null);
      if (found) setGesture({ start: point, item: found, original: found });
      return;
    }
    const points: Point[] = [point, point];
    setGesture({ start: point, item: { id: nextId.current++, kind: tool, points, color, width } });
  }

  function move(event: React.PointerEvent) {
    if (!gesture) return;
    const point = position(event);
    const { start, original, item } = gesture;
    if (original) {
      setGesture({ ...gesture, item: moved(original, point[0] - start[0], point[1] - start[1]) });
    } else if (item.kind === "pen") {
      setGesture({ ...gesture, item: { ...item, points: [...item.points, point] } });
    } else {
      setGesture({ ...gesture, item: { ...item, points: [start, point] } });
    }
  }

  function up() {
    if (!gesture) return;
    const { item, original } = gesture;
    setGesture(null);
    if (original) {
      if (item.points[0][0] !== original.points[0][0] || item.points[0][1] !== original.points[0][1]) {
        setHistory((h) => commit(h, h.items.map((i) => (i.id === item.id ? item : i))));
      }
      return;
    }
    const box = bounds(item);
    if (box.width + box.height >= 4) add(item);
  }

  async function deliver(save: boolean) {
    if (!base) return;
    const output = document.createElement("canvas");
    output.width = base.width;
    output.height = base.height;
    const context = output.getContext("2d")!;
    render(context, base, history.items);
    const pixels = context.getImageData(0, 0, output.width, output.height).data;
    try {
      const path = await invoke<string | null>("export", new Uint8Array(pixels.buffer), {
        headers: { width: String(output.width), height: String(output.height), save: String(save) },
      });
      setNotice(path ? `Guardada en ${path}` : "Copiada al portapapeles");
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
          c: () => void deliver(false),
          s: () => void deliver(true),
        }[letter];
        if (run) {
          event.preventDefault();
          run();
        }
      } else if (event.key === "Delete" || event.key === "Backspace") {
        remove();
      } else if (event.key === "Escape") {
        if (selected !== null) setSelected(null);
        else onBack();
      } else {
        const found = TOOLS.find((t) => t[1] === letter);
        if (found) choose(found[0]);
      }
    };
    addEventListener("keydown", key);
    return () => removeEventListener("keydown", key);
  });

  useEffect(() => {
    if (!notice) return;
    const timer = setTimeout(() => setNotice(""), 4000);
    return () => clearTimeout(timer);
  }, [notice]);

  const outline = current && bounds(current);

  return (
    <div className="editor">
      <header>
        <button onClick={onBack}>← Volver</button>
        <button onClick={() => setHistory(undo)} disabled={!history.past.length} title="Ctrl+Z">Deshacer</button>
        <button onClick={() => setHistory(redo)} disabled={!history.future.length} title="Ctrl+Y">Rehacer</button>
        <span className="space" />
        {COLORS.map((value) => (
          <button
            key={value}
            className={`swatch${(current?.color ?? color) === value ? " active" : ""}`}
            style={{ background: value }}
            aria-label={`Color ${value}`}
            onClick={() => {
              setColor(value);
              restyle({ color: value });
            }}
          />
        ))}
        <input
          type="range" min="1" max="16" aria-label="Grosor" value={current?.width ?? width}
          onChange={(event) => {
            const value = Number(event.target.value);
            setWidth(value);
            restyle({ width: value }, `width-${selected}`);
          }}
        />
        <span className="space" />
        <button onClick={() => void deliver(true)} title="Ctrl+S">Guardar</button>
        <button className="primary" onClick={() => void deliver(false)} title="Ctrl+C">Copiar</button>
      </header>
      <nav>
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
      </nav>
      <div className="board" ref={stage}>
        <div className="paper" style={{ width: capture.width * scale, height: capture.height * scale }}>
          <canvas
            ref={canvas}
            width={capture.width}
            height={capture.height}
            style={{ cursor: CLICK_TOOLS.has(tool) ? (tool === "text" ? "text" : "default") : "crosshair" }}
            onPointerDown={down}
            onPointerMove={move}
            onPointerUp={up}
          />
          {outline && (
            <div
              className="outline"
              style={{
                left: outline.x * scale, top: outline.y * scale,
                width: outline.width * scale, height: outline.height * scale,
              }}
            />
          )}
          {typing && (
            <textarea
              autoFocus
              value={typing.text}
              rows={typing.text.split("\n").length}
              style={{
                left: typing.at[0] * scale, top: typing.at[1] * scale,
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
        {notice && <p className="toast" role="status">{notice}</p>}
      </div>
      <footer>
        {capture.width} × {capture.height} px · {Math.round(scale * devicePixelRatio * 100)} %
      </footer>
    </div>
  );
}
