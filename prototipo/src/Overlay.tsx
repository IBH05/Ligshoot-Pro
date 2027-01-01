import { convertFileSrc, invoke } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";
import { Check, ChevronDown, Copy, Download, Languages, Pin, ScanSearch, ScanText, Undo2, X } from "lucide-react";
import { useEffect, useLayoutEffect, useRef, useState, type CSSProperties } from "react";
import { colorFor, COLORS, finish, lensRegion, plain, readAhead, readRegion, share, TOOLS, translateRegion, WIDTH } from "./annotate";
import { LANGUAGES, savedLanguage, saveLanguage } from "./editor/engine";
import { Icon } from "./editor/icons";
import { bounds, nextStep, type Item, type Kind, type Point } from "./editor/model";
import { render } from "./editor/render";
import { Glass } from "./Glass";
import type { Rect, Selection, Shot } from "./types";

/** Lo leído o traducido de la región, mientras no se cambie. */
interface Result {
  text: string;
  /** La región con la traducción dibujada. */
  image?: HTMLCanvasElement;
  notice?: string;
}
type Quick = "read" | "translate" | "lens";

const LOUPE_PIXELS = 15;
const LOUPE_SIZE = 135;
const AHEAD_MS = 200; // la región aún se puede estar ajustando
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
  const panning = useRef(false);
  const grabbed = useRef<Point>([0, 0]);
  const wheel = useRef({ sum: 0, at: 0 });
  const layer = useRef<HTMLCanvasElement>(null);
  const toolbar = useRef<HTMLDivElement>(null);
  const [items, setItems] = useState<Item[]>([]);
  const [drawing, setDrawing] = useState<Item | null>(null);
  const [tool, setTool] = useState<Kind | null>(null);
  const [color, setColor] = useState(() => localStorage.getItem("overlayColor") ?? COLORS[0]);
  const [width, setWidth] = useState(360);
  const [height, setHeight] = useState(44);
  const [problem, setProblem] = useState("");
  const [result, setResult] = useState<Result | null>(null);
  const [busy, setBusy] = useState("");
  // La traducción a medias, mientras llegan los párrafos.
  const [partial, setPartial] = useState<HTMLCanvasElement | null>(null);
  const [language, setLanguage] = useState(savedLanguage);
  const [menu, setMenu] = useState(false);
  // Lo que está en marcha, para poder cortarlo.
  const work = useRef<{ what: Quick; stop: AbortController } | null>(null);
  // Cada petición lleva su número: si la región cambia, la respuesta se descarta.
  const turn = useRef(0);
  // Lo que las teclas necesitan saber, siempre al día.
  const now = useRef({ items, tool, rect: null as Rect | null, result, busy, language, menu });
  // El monitor como lienzo: de él salen los píxeles de lo que se dibuja.
  const base = useRef<HTMLCanvasElement | null>(null);

  function done(save: boolean, pin: boolean) {
    const { items, rect, result, busy } = now.current;
    if (rect && !busy) void finish(rect, items, save, pin, result?.image).catch((error) => setProblem(String(error)));
  }

  /** Suelta lo leído o traducido y corta lo que esté en marcha. */
  function forget() {
    turn.current++;
    work.current?.stop.abort();
    work.current = null;
    setMenu(false);
    setResult(null);
    setPartial(null);
    setBusy("");
  }

  function copyText(text: string) {
    void navigator.clipboard.writeText(text).then(
      () => setResult((old) => old && { ...old, notice: "Texto copiado" }),
      () => setProblem("No se pudo copiar el texto"),
    );
  }

  /** Elegir idioma traduce, aunque ya haya una traducción a la vista o en marcha. */
  function speak(code: string) {
    setMenu(false);
    setLanguage(code);
    saveLanguage(code);
    if (work.current && work.current.what !== "translate") return;
    forget();
    now.current = { ...now.current, language: code, result: null, busy: "" };
    void quick("translate");
  }

  // Hay una ventana por monitor: basta con que lo pida una.
  const ahead = index === 0 && selection?.pending && !selection.dragging && selection.rect;
  const aheadKey = ahead ? [ahead.x, ahead.y, ahead.width, ahead.height].join() : "";
  useEffect(() => {
    if (!ahead) return;
    const stop = new AbortController();
    const timer = setTimeout(() => {
      if (now.current.busy) return;
      void readAhead(ahead, now.current.items, now.current.language, localStorage.getItem("offline") === "1", stop.signal)
        .catch(() => undefined);    // si falla, ya se dirá al pedirlo de verdad
    }, AHEAD_MS);
    return () => {
      clearTimeout(timer);
      stop.abort();
    };
  }, [aheadKey]);

  async function quick(what: Quick) {
    const { items, rect, result, busy, language } = now.current;
    if (!rect || busy) return;
    const mine = ++turn.current;
    work.current?.stop.abort(); // la traducción que se estuviera mejorando se queda como está
    const offline = localStorage.getItem("offline") === "1";
    setProblem("");
    const stop = new AbortController();
    const { signal } = stop;
    work.current = { what, stop };
    const translating = `Traduciendo al ${LANGUAGES.find(([code]) => code === language)![1].toLowerCase()}…`;
    setMenu(false);
    setBusy(what === "read" ? "Leyendo el texto… · Esc cancela"
      : what === "translate" ? `${translating} · Esc cancela` : "Abriendo Google Lens…");
    now.current.busy = what; // una tecla repetida no lo pide dos veces
    try {
      if (what === "lens") {
        await lensRegion(rect, items, result?.image);
        if (mine === turn.current) void invoke("cancel");
      } else if (what === "read") {
        const found = await readRegion(rect, items, offline, signal);
        if (mine !== turn.current) return;
        if (!found.text) return setProblem("No se detectó texto");
        await navigator.clipboard.writeText(found.text);
        setResult({ text: found.text, notice: found.notice || "Texto copiado" });
      } else {
        const found = await translateRegion(rect, items, language, offline, ({ image, done, total, usable, lines }) => {
          if (mine !== turn.current) return;
          if (usable) {
            // Ya se puede copiar o guardar: lo que falta solo la mejora.
            setBusy("");
            // Con texto marcado en el panel no se cambia; al final llega todo.
            if (now.current.result && String(getSelection())) return;
            setResult({ text: plain(lines), image, notice: `Mejorando la traducción… ${done} de ${total}` });
            return;
          }
          setPartial(image);
          setBusy(`${translating} ${done} de ${total} · Esc cancela`);
        }, signal);
        if (mine === turn.current) setResult(found);
      }
    } catch (error) {
      if (mine === turn.current) {
        // Con la rápida a la vista, un fallo al mejorarla no la quita.
        if (now.current.result) setResult({ ...now.current.result, notice: String(error) });
        else setProblem(String(error));
      }
    } finally {
      if (mine === turn.current) {
        work.current = null;
        setBusy("");
        setPartial(null);
      }
    }
  }

  useEffect(() => {
    const clear = () => {
      setItems([]);
      setDrawing(null);
      setTool(null);
      setProblem("");
      forget();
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
        // Deshace lo dibujado; sin dibujos, traduce o vuelve al original.
        event.preventDefault();
        if (now.current.items.length) share(now.current.items.slice(0, -1));
        else if (event.repeat || !pending.current) return;
        else if (now.current.result?.image) forget();
        else void quick("translate");
      } else if (event.ctrlKey && letter === "c") {
        // Con texto marcado en el panel, lo copia el propio navegador.
        if (!pending.current || String(getSelection())) return;
        event.preventDefault();
        if (now.current.result) copyText(now.current.result.text);
        else done(false, false);
      } else if (picked && pending.current && !event.ctrlKey) {
        setTool((current) => (current === picked[0] ? null : picked[0]));
      } else if (step) {
        event.preventDefault();
        const far = event.ctrlKey ? 10 : 1;
        void invoke("arrow", { dx: step[0] * far, dy: step[1] * far, resize: event.shiftKey });
      } else if (event.key === "Escape") {
        // Un paso cada vez: deja la herramienta, suelta la región y cierra.
        if (now.current.menu) setMenu(false);
        else if (now.current.result || now.current.busy) forget();
        else if (now.current.tool) setTool(null);
        else void (pending.current ? invoke("choose", { what: "none" }) : invoke("cancel"));
      } else if (event.key === "Enter") {
        if (pending.current) done(false, false);
        else void invoke("choose", { what: "monitor" });
      } else if (event.ctrlKey && letter === "s") {
        event.preventDefault();
        if (pending.current) done(true, false);
      } else if (!event.ctrlKey && !event.altKey) {
        if (letter === "0") void invoke("zoom", { steps: null });
        if (letter === "+") void invoke("zoom", { steps: 1 });
        if (letter === "-") void invoke("zoom", { steps: -1 });
        if (letter === "a") void invoke("choose", { what: "all" });
        if (letter === "r") void invoke("choose", { what: "repeat" });
        if (letter === "c") void invoke("pick_color");
        if (letter === "f" && pending.current) done(false, true);
        if (letter === "t" && pending.current && !event.repeat) void quick("read");
        if (letter === "l" && pending.current && !event.repeat) void quick("lens");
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

  /** Una muesca, un nivel; los paneles táctiles mandan muchos avisos pequeños. */
  function turnWheel(event: React.WheelEvent) {
    const state = wheel.current;
    state.sum = Math.sign(event.deltaY) === Math.sign(state.sum) ? state.sum + event.deltaY : event.deltaY;
    if (Math.abs(state.sum) < 30 || event.timeStamp - state.at < 40) return;
    void invoke("zoom", { steps: state.sum < 0 ? 1 : -1 });
    wheel.current = { sum: 0, at: event.timeStamp };
  }

  const monitor = shot?.monitors[index];
  const view = selection?.views?.[index] ?? { zoom: 1, x: monitor?.x ?? 0, y: monitor?.y ?? 0 };
  const { zoom } = view;
  // Píxel físico -> píxel CSS de esta ventana, con lo ampliado.
  const sx = monitor ? (innerWidth / monitor.width) * zoom : 1;
  const sy = monitor ? (innerHeight / monitor.height) * zoom : 1;
  const local = (rect: Rect) => ({
    left: (rect.x - view.x) * sx,
    top: (rect.y - view.y) * sy,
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
  // Ampliado, los píxeles ya se ven sin lupa.
  const showLoupe = here && !selection.pending && zoom < 4;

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
  now.current = { items, tool, rect: selection?.pending ? selection.rect : null, result, busy, language, menu };

  // La parte de la región que cae en este monitor, en sus píxeles.
  const region = selection?.rect;
  const part = monitor && region && {
    x: Math.max(0, region.x - monitor.x),
    y: Math.max(0, region.y - monitor.y),
    width: Math.min(monitor.width, region.x + region.width - monitor.x) - Math.max(0, region.x - monitor.x),
    height: Math.min(monitor.height, region.y + region.height - monitor.y) - Math.max(0, region.y - monitor.y),
  };
  const all = drawing ? [...items, drawing] : items;
  const translated = result?.image ?? partial;
  const paintable = !!part && part.width > 0 && part.height > 0 && (all.length > 0 || !!translated);

  // Si la región se mueve o cambia de tamaño, lo leído ya no le corresponde.
  useEffect(forget, [region?.x, region?.y, region?.width, region?.height]);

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
    let under = base.current;
    if (translated) {
      under = document.createElement("canvas");
      under.width = monitor!.width;
      under.height = monitor!.height;
      const context = under.getContext("2d")!;
      context.drawImage(base.current, 0, 0);
      context.drawImage(translated, region!.x - monitor!.x, region!.y - monitor!.y);
    }
    render(layer.current.getContext("2d")!, under, here, part!);
  });

  useLayoutEffect(() => {
    if (!toolbar.current) return;
    setWidth(toolbar.current.offsetWidth);
    setHeight(toolbar.current.offsetHeight); // en un monitor estrecho ocupa dos filas
  });

  /** Posición física de escritorio, sin salirse de la región. */
  function spot(event: React.PointerEvent): Point {
    const clamp = (value: number, min: number, size: number) => Math.max(min, Math.min(min + size, value));
    return [
      clamp(Math.round(view.x + event.clientX / sx), region!.x, region!.width),
      clamp(Math.round(view.y + event.clientY / sy), region!.y, region!.height),
    ];
  }

  function draw(event: React.PointerEvent) {
    const [x, y] = spot(event);
    const inside = x === Math.round(view.x + event.clientX / sx) && y === Math.round(view.y + event.clientY / sy);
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
  const point = here ? [(cursor[0] - view.x) * sx, (cursor[1] - view.y) * sy] : null;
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
        if (event.button === 1 && zoom > 1) {
          panning.current = true;
          grabbed.current = [event.clientX, event.clientY];
          event.currentTarget.setPointerCapture(event.pointerId);
        }
        if (event.button !== 0) return;
        if (menu) return setMenu(false);
        if (tool && selection?.pending) return draw(event);
        if (items.length || result || busy) return; // así, la región solo se suelta con Esc
        pressed.current = true;
        event.currentTarget.setPointerCapture(event.pointerId);
        void invoke("pointer", { phase: "down" });
      }}
      onWheel={turnWheel}
      onPointerMove={(event) => {
        if (panning.current) {
          const last = grabbed.current;
          grabbed.current = [event.clientX, event.clientY];
          return void invoke("pan", {
            index, dx: ((event.clientX - last[0]) / sx) * zoom, dy: ((event.clientY - last[1]) / sy) * zoom,
          });
        }
        if (!drawing) return move();
        const point = spot(event);
        setDrawing({
          ...drawing,
          points: drawing.kind === "pen" ? [...drawing.points, point] : [drawing.points[0], point],
        });
      }}
      onPointerUp={(event) => {
        panning.current = false;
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
        style={zoom > 1 ? {
          transform: `translate(${(monitor.x - view.x) * sx}px, ${(monitor.y - view.y) * sy}px) scale(${zoom})`,
          transformOrigin: "0 0", imageRendering: "pixelated",
        } : undefined}
        draggable={false}
        alt=""
      />
      {box ? (
        <div className={selection!.rect ? "selection" : "selection hover"}
          // Ampliada, la región puede quedar lejos: la sombra crece con ella.
          style={zoom > 1 ? { ...box, boxShadow: `0 0 0 ${100 * (zoom + 1)}vmax #06080e7d` } : box}
        >
          <span
            className="size"
            style={zoom > 1 ? { left: Math.max(0, 8 - box.left), bottom: "auto", top: Math.max(8, box.top - 34) - box.top } : undefined}
          >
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
          style={{
            ...local({ ...part!, x: part!.x + monitor.x, y: part!.y + monitor.y }),
            imageRendering: zoom > 1 ? "pixelated" : undefined,
          }}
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
            top: Math.max(8, box.top + box.height + height + 22 > innerHeight
              ? Math.min(box.top + box.height, innerHeight) - height - 14 : box.top + box.height + 12),
          }}
          onPointerDown={(event) => event.stopPropagation()}
        >
          <Glass className="arrive">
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
                style={{ "--ink": value } as CSSProperties}
                aria-label={`Color ${value}`}
                onClick={() => {
                  setColor(value);
                  localStorage.setItem("overlayColor", value);
                }}
              />
            ))}
            <button className="tool" onClick={() => share(items.slice(0, -1))} disabled={!items.length} aria-label="Deshacer" title="Deshacer (Ctrl+Z)">
              <Undo2 />
            </button>
          </Glass>
          <Glass className="arrive">
            <button onClick={() => void quick("read")} disabled={!!busy} title="Leer el texto y copiarlo (T)">
              <ScanText /> Leer texto
            </button>
            <button
              onClick={() => (translated ? forget() : void quick("translate"))}
              disabled={!!busy}
              title={`Traducir al ${LANGUAGES.find(([code]) => code === language)![1].toLowerCase()} (Ctrl+Z)`}
            >
              <Languages /> {translated ? "Original" : "Traducir"}
            </button>
            <span className="language">
              <button
                aria-haspopup="menu" aria-expanded={menu} aria-label="Idioma de la traducción"
                title="Idioma de la traducción" onClick={() => setMenu(!menu)}
              >
                {language.toUpperCase()} <ChevronDown />
              </button>
              {menu && (
                <Glass role="menu" className={box.top + box.height + 320 > innerHeight ? "arrive up" : "arrive"}>
                  {LANGUAGES.map(([code, name]) => (
                    <button key={code} role="menuitemradio" aria-checked={code === language} onClick={() => speak(code)}>
                      <Check /> {name}
                    </button>
                  ))}
                </Glass>
              )}
            </span>
            <button className="tool" onClick={() => void quick("lens")} disabled={!!busy} aria-label="Lens" title="Buscar la imagen con Google Lens (L)">
              <ScanSearch />
            </button>
          </Glass>
          <Glass className="arrive">
            <button className="tool" onClick={() => done(true, false)} aria-label="Guardar" title="Guardar (Ctrl+S)">
              <Download />
            </button>
            <button className="tool" onClick={() => done(false, true)} aria-label="Fijar" title="Fijar encima de las demás ventanas (F)">
              <Pin />
            </button>
            <button className="primary" onClick={() => done(false, false)} title="Copiar la imagen (Enter o Ctrl+C)">
              <Copy /> Copiar
            </button>
          </Glass>
          <Glass className="arrive">
            <button className="tool" onClick={() => void invoke("cancel")} aria-label="Cancelar" title="Cancelar (Esc)"><X /></button>
          </Glass>
        </div>
      )}
      {(busy || problem) && <Glass className="hint arrive">{busy || problem}</Glass>}
      {result && bar && box && (
        <Glass
          className="reading arrive"
          style={
            innerWidth - box.left - box.width > 360
              ? { left: Math.max(8, box.left + box.width + 12), top: Math.max(8, Math.min(box.top, innerHeight - 320)) }
              : box.left > 360
                ? { left: Math.min(box.left, innerWidth) - 352, top: Math.max(8, Math.min(box.top, innerHeight - 320)) }
                : { right: 12, top: 56 }
          }
          onPointerDown={(event) => event.stopPropagation()}
          onContextMenu={(event) => event.stopPropagation()}
          onWheel={(event) => event.stopPropagation()}
        >
          <header>
            <b>{result.image ? "Traducción" : "Texto leído"}</b>
            <button className="field" onClick={() => copyText(result.text)} title="Ctrl+C">Copiar texto</button>
            <button className="round" onClick={forget} aria-label="Cerrar" title="Esc"><X /></button>
          </header>
          <p>{result.text}</p>
          {result.notice && <small>{result.notice}</small>}
        </Glass>
      )}
      {zoom > 1 && <div className="zoom">{zoom}× · botón central: mover · 0: ver todo</div>}
      {!selection?.dragging && !selection?.pending && (
        <Glass className="hint">Arrastra · clic: ventana · rueda: zoom · Enter monitor · A todo · R repetir · C color · Esc salir</Glass>
      )}
    </div>
  );
}
