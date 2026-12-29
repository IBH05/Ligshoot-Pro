import { convertFileSrc, invoke } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { colorFor, COLORS, finish, share, TOOLS, WIDTH } from "./annotate";
import { Icon } from "./editor/icons";
import { bounds, nextStep, type Item, type Kind, type Point } from "./editor/model";
import { render } from "./editor/render";
import type { Rect, Selection, Shot } from "./types";

const LOUPE_PIXELS = 15;
const LOUPE_SIZE = 135;
const ARROWS: Record<string, [number, number]> = {
  ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1],
};

export function Overlay({ index }: { index: number }) {
  const [shot, setShot] = useState<Shot | null>(null);
  const [selection, setSelection] = useState<Selection | null>(null);
  const image = useRef<HTMLImageElement>(null);
  const loupe = useRef<HTMLCanvasElement>(null);
  const pressed = useRef(false);
  const pending = useRef(false);
  const queued = useRef(false);
  const layer = useRef<HTMLCanvasElement>(null);
  const toolbar = useRef<HTMLDivElement>(null);
  const [items, setItems] = useState<Item[]>([]);
  const [drawing, setDrawing] = useState<Item | null>(null);
  const [tool, setTool] = useState<Kind | null>(null);
  const [color, setColor] = useState(() => localStorage.getItem("overlayColor") ?? COLORS[0]);
  const [width, setWidth] = useState(360);
  const [problem, setProblem] = useState("");
  // Lo que las teclas necesitan saber, siempre al día.
  const now = useRef({ items, tool, rect: null as Rect | null });
  // El monitor como lienzo: de él salen los píxeles de lo que se dibuja.
  const base = useRef<HTMLCanvasElement | null>(null);

  function done(save: boolean, pin: boolean) {
    const { items, rect } = now.current;
    if (rect) void finish(rect, items, save, pin).catch((error) => setProblem(String(error)));
  }

  useEffect(() => {
    const clear = () => {
      setItems([]);
      setDrawing(null);
      setTool(null);
      setProblem("");
      base.current = null;
    };
    const unlisten = [
      listen<Item[]>("annotations", (event) => setItems(event.payload)),
      listen<Shot>("shot", (event) => {
        clear();
        setSelection(null);
        setShot(event.payload);
      }),
      listen<Selection>("selection", (event) => {
        // Sin región no quedan dibujos.
        if (!event.payload.pending && !event.payload.dragging) {
          setItems([]);
          setTool(null);
        }
        setSelection(event.payload);
      }),
      listen("closed", () => {
        clear();
        setShot(null);
        setSelection(null);
      }),
    ];
    const key = (event: KeyboardEvent) => {
      const letter = event.key.toLowerCase();
      const step = ARROWS[event.key];
      const picked = TOOLS.find(([, digit]) => digit === event.key);
      if (event.ctrlKey && letter === "z") {
        event.preventDefault();
        share(now.current.items.slice(0, -1));
      } else if (picked && pending.current && !event.ctrlKey) {
        setTool((current) => (current === picked[0] ? null : picked[0]));
      } else if (step) {
        event.preventDefault();
        const far = event.ctrlKey ? 10 : 1;
        void invoke("arrow", { dx: step[0] * far, dy: step[1] * far, resize: event.shiftKey });
      } else if (event.key === "Escape") {
        // Un paso cada vez: deja la herramienta, suelta la región y cierra.
        if (now.current.tool) setTool(null);
        else void (pending.current ? invoke("choose", { what: "none" }) : invoke("cancel"));
      } else if (event.key === "Enter") {
        if (pending.current) done(false, false);
        else void invoke("choose", { what: "monitor" });
      } else if (event.ctrlKey && letter === "s") {
        event.preventDefault();
        if (pending.current) done(true, false);
      } else if (!event.ctrlKey && !event.altKey) {
        if (letter === "a") void invoke("choose", { what: "all" });
        if (letter === "r") void invoke("choose", { what: "repeat" });
        if (letter === "c") void invoke("pick_color");
        if (letter === "f" && pending.current) done(false, true);
      }
    };
    addEventListener("keydown", key);
    return () => {
      removeEventListener("keydown", key);
      unlisten.forEach((promise) => void promise.then((stop) => stop()));
    };
  }, []);

  // La ventana sigue oculta hasta que la imagen está lista: así no parpadea.
  async function ready() {
    const id = shot!.id;
    // En una ventana oculta `decode` puede no resolverse: se espera poco.
    await Promise.race([
      image.current!.decode().catch(() => undefined),
      new Promise((done) => setTimeout(done, 120)),
    ]);
    await invoke("ready", { id, index });
    void invoke("pointer", { phase: "move" }); // resalta lo que ya hay bajo el ratón
    // Dos fotogramas después la imagen ya está en pantalla: ese es el tiempo real.
    requestAnimationFrame(() => requestAnimationFrame(() => void invoke("painted", { id })));
  }

  // La posición la lee Rust del sistema, en píxeles físicos. Un aviso por fotograma.
  function move() {
    if (queued.current) return;
    queued.current = true;
    requestAnimationFrame(() => {
      queued.current = false;
      void invoke("pointer", { phase: "move" });
    });
  }

  const monitor = shot?.monitors[index];
  // Píxel físico -> píxel CSS de esta ventana.
  const sx = monitor ? innerWidth / monitor.width : 1;
  const sy = monitor ? innerHeight / monitor.height : 1;
  const local = (rect: Rect) => ({
    left: (rect.x - monitor!.x) * sx,
    top: (rect.y - monitor!.y) * sy,
    width: rect.width * sx,
    height: rect.height * sy,
  });

  const cursor = selection?.cursor;
  const here =
    monitor &&
    cursor &&
    cursor[0] >= monitor.x &&
    cursor[0] < monitor.x + monitor.width &&
    cursor[1] >= monitor.y &&
    cursor[1] < monitor.y + monitor.height;
  const showLoupe = here && !selection.pending;

  useEffect(() => {
    const canvas = loupe.current;
    if (!canvas || !cursor || !monitor || !image.current) return;
    const context = canvas.getContext("2d")!;
    context.imageSmoothingEnabled = false;
    context.fillStyle = "#000";
    context.fillRect(0, 0, canvas.width, canvas.height);
    const half = (LOUPE_PIXELS - 1) / 2;
    context.drawImage(
      image.current,
      cursor[0] - monitor.x - half,
      cursor[1] - monitor.y - half,
      LOUPE_PIXELS,
      LOUPE_PIXELS,
      0,
      0,
      canvas.width,
      canvas.height,
    );
  });

  pending.current = !!selection?.pending;
  now.current = { items, tool, rect: selection?.pending ? selection.rect : null };

  // La parte de la región que cae en este monitor, en sus píxeles.
  const region = selection?.rect;
  const part = monitor && region && {
    x: Math.max(0, region.x - monitor.x),
    y: Math.max(0, region.y - monitor.y),
    width: Math.min(monitor.width, region.x + region.width - monitor.x) - Math.max(0, region.x - monitor.x),
    height: Math.min(monitor.height, region.y + region.height - monitor.y) - Math.max(0, region.y - monitor.y),
  };
  const all = drawing ? [...items, drawing] : items;
  const paintable = !!part && part.width > 0 && part.height > 0 && all.length > 0;

  useLayoutEffect(() => {
    if (!paintable || !layer.current || !image.current) return;
    if (!base.current) {
      base.current = document.createElement("canvas");
      base.current.width = monitor!.width;
      base.current.height = monitor!.height;
      base.current.getContext("2d")!.drawImage(image.current, 0, 0);
    }
    const here = all.map((item) => ({
      ...item,
      points: item.points.map(([x, y]) => [x - monitor!.x, y - monitor!.y] as Point),
    }));
    render(layer.current.getContext("2d")!, base.current, here, part!);
  });

  useLayoutEffect(() => {
    if (toolbar.current) setWidth(toolbar.current.offsetWidth);
  });

  /** Posición física de escritorio, sin salirse de la región. */
  function spot(event: React.PointerEvent): Point {
    const clamp = (value: number, min: number, size: number) => Math.max(min, Math.min(min + size, value));
    return [
      clamp(Math.round(monitor!.x + event.clientX / sx), region!.x, region!.width),
      clamp(Math.round(monitor!.y + event.clientY / sy), region!.y, region!.height),
    ];
  }

  function draw(event: React.PointerEvent) {
    const [x, y] = spot(event);
    const inside = x === Math.round(monitor!.x + event.clientX / sx) && y === Math.round(monitor!.y + event.clientY / sy);
    if (!inside) return; // fuera de la región no se dibuja ni se pierde lo hecho
    const item: Item = {
      id: Math.max(0, ...items.map((i) => i.id)) + 1,
      kind: tool!, color: colorFor(tool!, color), width: WIDTH, points: [[x, y], [x, y]],
    };
    if (tool === "step") {
      return share([...items, { ...item, points: [[x, y]], step: nextStep(items) }]);
    }
    event.currentTarget.setPointerCapture(event.pointerId);
    setDrawing(item);
  }

  if (!shot || !monitor) return null;

  const rect = selection?.rect ?? selection?.hover;
  const box = rect ? local(rect) : null;
  const point = here ? [(cursor[0] - monitor.x) * sx, (cursor[1] - monitor.y) * sy] : null;
  // La barra va en la ventana donde termina la región.
  const bar =
    selection?.pending &&
    rect &&
    rect.x + rect.width - 1 >= monitor.x &&
    rect.x + rect.width - 1 < monitor.x + monitor.width &&
    rect.y + rect.height - 1 >= monitor.y &&
    rect.y + rect.height - 1 < monitor.y + monitor.height;

  return (
    <div
      className={items.length && !tool ? "stage keep" : "stage"}
      onContextMenu={(event) => {
        event.preventDefault();
        void invoke("cancel");
      }}
      onPointerDown={(event) => {
        if (event.button !== 0) return;
        if (tool && selection?.pending) return draw(event);
        if (items.length) return; // con dibujos, la región solo se suelta con Esc
        pressed.current = true;
        event.currentTarget.setPointerCapture(event.pointerId);
        void invoke("pointer", { phase: "down" });
      }}
      onPointerMove={(event) => {
        if (!drawing) return move();
        const point = spot(event);
        setDrawing({
          ...drawing,
          points: drawing.kind === "pen" ? [...drawing.points, point] : [drawing.points[0], point],
        });
      }}
      onPointerUp={(event) => {
        if (drawing) {
          setDrawing(null);
          const box = bounds(drawing);
          if (box.width + box.height >= 4) share([...items, drawing]);
          return;
        }
        if (event.button !== 0 || !pressed.current) return;
        pressed.current = false;
        void invoke("pointer", { phase: "up" });
      }}
    >
      <img
        key={shot.id}
        ref={image}
        className="shot"
        src={convertFileSrc(`${shot.id}/${index}`, "shot")}
        onLoad={() => void ready()}
        draggable={false}
        alt=""
      />
      {box ? (
        <div className={selection!.rect ? "selection" : "selection hover"} style={box}>
          <span className="size">
            {rect!.width} × {rect!.height}
          </span>
        </div>
      ) : (
        <div className="shade" />
      )}
      {paintable && (
        <canvas
          ref={layer}
          className="drawn"
          width={part!.width}
          height={part!.height}
          style={{ left: part!.x * sx, top: part!.y * sy, width: part!.width * sx, height: part!.height * sy }}
        />
      )}
      {showLoupe && point && (
        <div
          className="loupe"
          style={{
            left: point[0] + LOUPE_SIZE + 40 > innerWidth ? point[0] - LOUPE_SIZE - 22 : point[0] + 22,
            top: point[1] + LOUPE_SIZE + 60 > innerHeight ? point[1] - LOUPE_SIZE - 50 : point[1] + 22,
          }}
        >
          <canvas ref={loupe} width={LOUPE_SIZE} height={LOUPE_SIZE} />
          <i />
          <span>
            {cursor[0]}, {cursor[1]}
          </span>
        </div>
      )}
      {bar && box && (
        <div
          ref={toolbar}
          className="toolbar"
          style={{
            left: Math.max(8, Math.min(box.left + box.width - width, innerWidth - width - 8)),
            top: box.top + box.height + 66 > innerHeight ? box.top + box.height - 58 : box.top + box.height + 10,
          }}
          onPointerDown={(event) => event.stopPropagation()}
        >
          {TOOLS.map(([kind, digit, name]) => (
            <button
              key={kind}
              className={tool === kind ? "tool active" : "tool"}
              aria-label={name}
              aria-pressed={tool === kind}
              title={`${name} (${digit})`}
              onClick={() => setTool(tool === kind ? null : kind)}
            >
              <Icon tool={kind} />
            </button>
          ))}
          {COLORS.map((value) => (
            <button
              key={value}
              className={color === value ? "tint active" : "tint"}
              style={{ background: value }}
              aria-label={`Color ${value}`}
              onClick={() => {
                setColor(value);
                localStorage.setItem("overlayColor", value);
              }}
            />
          ))}
          <button className="tool" onClick={() => share(items.slice(0, -1))} disabled={!items.length} title="Deshacer (Ctrl+Z)">
            ↶
          </button>
          <button className="primary" onClick={() => done(false, false)} title="Copiar (Enter)">
            Copiar
          </button>
          <button onClick={() => done(true, false)} title="Guardar (Ctrl+S)">
            Guardar
          </button>
          <button onClick={() => done(false, true)} title="Fijar encima de las demás ventanas (F)">
            Fijar
          </button>
          <button onClick={() => void invoke("cancel")} aria-label="Cancelar">
            ✕
          </button>
        </div>
      )}
      {problem && <div className="hint">{problem}</div>}
      {!selection?.dragging && !selection?.pending && (
        <div className="hint">Arrastra · clic: ventana · Enter monitor · A todo · R repetir · C color · Esc salir</div>
      )}
    </div>
  );
}
