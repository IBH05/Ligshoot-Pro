import { invoke } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";
import { useEffect, useState } from "react";

/** La cuenta atrás. Un clic (o repetir el atajo) la cancela. */
export function Timer() {
  const [left, setLeft] = useState<number | null>(null);

  useEffect(() => {
    const unlisten = listen<number>("countdown", (event) => setLeft(event.payload));
    // La primera vez la ventana nace con la cuenta ya empezada.
    void invoke<number | null>("countdown_left").then((value) => setLeft((now) => now ?? value));
    return () => void unlisten.then((stop) => stop());
  }, []);

  return (
    <button className="timer" title="Cancelar" onClick={() => void invoke("countdown_cancel")}>
      {left}
    </button>
  );
}
