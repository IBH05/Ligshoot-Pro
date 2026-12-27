import { convertFileSrc, invoke } from "@tauri-apps/api/core";
import { useEffect } from "react";

/** Captura fijada: flota sobre las demás ventanas. */
export function Pin({ id }: { id: number }) {
  useEffect(() => {
    const key = (event: KeyboardEvent) => {
      if (event.key === "Escape") void invoke("pin_close");
      else if (event.ctrlKey && event.key.toLowerCase() === "c") void invoke("pin_copy");
    };
    addEventListener("keydown", key);
    return () => removeEventListener("keydown", key);
  }, []);

  return (
    <img
      className="pinned"
      src={convertFileSrc(`pin/${id}`, "shot")}
      alt="Captura fijada"
      title="Arrastra para mover · rueda para escalar · Ctrl+C copia · doble clic o Esc cierra"
      draggable={false}
      onLoad={() => void invoke("pin_ready")}
      onMouseDown={(event) => {
        // El segundo clic de un doble clic no arrastra: si no, nunca se cierra.
        if (event.button === 0 && event.detail === 1) void invoke("pin_drag");
        if (event.button === 0 && event.detail === 2) void invoke("pin_close");
      }}
      onWheel={(event) => void invoke("pin_zoom", { up: event.deltaY < 0 })}
      onContextMenu={(event) => event.preventDefault()}
    />
  );
}
