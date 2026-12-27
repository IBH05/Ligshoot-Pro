import { convertFileSrc, invoke } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";
import { useEffect, useRef, useState } from "react";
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

  useEffect(() => {
    const unlisten = [
      listen<Shot>("shot", (event) => {
        setSelection(null);
        setShot(event.payload);
      }),
      listen<Selection>("selection", (event) => setSelection(event.payload)),
      listen("closed", () => {
        setShot(null);
        setSelection(null);
      }),
    ];
    const key = (event: KeyboardEvent) => {
      const letter = event.key.toLowerCase();
      const step = ARROWS[event.key];
      if (step) {
        event.preventDefault();
        const far = event.ctrlKey ? 10 : 1;
        void invoke("arrow", { dx: step[0] * far, dy: step[1] * far, resize: event.shiftKey });
      } else if (event.key === "Escape") {
        // Un paso cada vez: primero suelta la región, luego cierra.
        void (pending.current ? invoke("choose", { what: "none" }) : invoke("cancel"));
      } else if (event.key === "Enter") {
        void (pending.current ? invoke("accept", { save: false }) : invoke("choose", { what: "monitor" }));
      } else if (event.ctrlKey && letter === "s") {
        event.preventDefault();
        void invoke("accept", { save: true });
      } else if (!event.ctrlKey && !event.altKey) {
        if (letter === "a") void invoke("choose", { what: "all" });
        if (letter === "r") void invoke("choose", { what: "repeat" });
        if (letter === "c") void invoke("pick_color");
        if (letter === "f" && pending.current) void invoke("accept", { save: false, pin: true });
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
      className="stage"
      onContextMenu={(event) => {
        event.preventDefault();
        void invoke("cancel");
      }}
      onPointerDown={(event) => {
        if (event.button !== 0) return;
        pressed.current = true;
        event.currentTarget.setPointerCapture(event.pointerId);
        void invoke("pointer", { phase: "down" });
      }}
      onPointerMove={move}
      onPointerUp={(event) => {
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
          className="toolbar"
          style={{
            left: Math.max(8, Math.min(box.left + box.width - 360, innerWidth - 368)),
            top: box.top + box.height + 66 > innerHeight ? box.top + box.height - 58 : box.top + box.height + 10,
          }}
          onPointerDown={(event) => event.stopPropagation()}
        >
          <button className="primary" onClick={() => void invoke("accept", { save: false })}>
            Copiar <kbd>Enter</kbd>
          </button>
          <button onClick={() => void invoke("accept", { save: true })}>
            Guardar <kbd>Ctrl S</kbd>
          </button>
          <button onClick={() => void invoke("accept", { save: false, pin: true })} title="Dejarla encima de las demás ventanas">
            Fijar <kbd>F</kbd>
          </button>
          <button onClick={() => void invoke("cancel")} aria-label="Cancelar">
            ✕
          </button>
        </div>
      )}
      {!selection?.dragging && !selection?.pending && (
        <div className="hint">Arrastra · clic: ventana · Enter monitor · A todo · R repetir · C color · Esc salir</div>
      )}
    </div>
  );
}
