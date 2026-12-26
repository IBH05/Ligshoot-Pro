# QuickSnap 3.0 — Plan de mejoras

Objetivo: una herramienta de capturas completa, rápida y fiable para Windows 10/11.
Primero se mejora cada función; la corrección de errores cierra el plan.

## Decisión de arquitectura

**Interfaz en Python + PyQt6, y un núcleo nativo propio en Rust.**

- La interfaz actual funciona y tiene pruebas. Reescribir todo en Rust sería rehacer
  unas 10.000 líneas sin ganar ninguna función.
- Rust entra donde Python se queda corto: capturar, procesar píxeles, grabar y unir
  capturas largas.
- Se conecta con PyO3 y se compila con maturin. La app lo importa como `qs_native`.
- La isla sigue siendo un programa aparte, en el mismo workspace de Cargo.

```
rust/
  qs-capture/   Windows.Graphics.Capture / DXGI: monitores, ventanas, cursor, HDR
  qs-image/     censura, inpaint auxiliar, diferencias, unión de capturas largas
  qs-record/    grabación MP4 (Media Foundation) y GIF
  qs-py/        único punto de contacto con Python (PyO3)
  isla/         la isla actual
```

### Qué se construye y qué no

| Se construye propio | Se usa lo existente |
|---|---|
| Captura, unión de capturas largas, canal de grabación | OCR (RapidOCR, Windows) |
| Protocolo app ⇄ isla | Modelos de traducción (OPUS-MT, CTranslate2) |
| Índice de la biblioteca (sobre SQLite) | Codificadores de imagen y video del sistema |
| Reglas de datos sensibles | Bindings de Windows (crate `windows`) |

Una librería propia se justifica si mejora algo medible o si no existe una buena.
Que sea pesada no la hace robusta: la hacen robusta las pruebas, los límites claros
y un respaldo cuando falla. Antes de añadir una dependencia se revisa su licencia,
porque el proyecto es MIT (por ejemplo, `gifski` es AGPL y no sirve tal cual).

### Reglas para todo módulo nativo

- Sin `panic` hacia Python: errores convertidos en excepciones legibles.
- Libera el GIL mientras trabaja.
- `unsafe` aislado y comentado; `clippy` y `cargo fmt` obligatorios en CI.
- Respaldo en Python durante la transición (la captura con `mss` se queda).

## Fases

Tamaño: P (pequeña), M (mediana), G (grande).

### Fase 0 — Medir (P)

- Tiempos de: atajo → overlay, lectura de texto, traducción, guardado, memoria en reposo.
- Guion de pruebas manuales en Windows: varios monitores, escalas mezcladas, HDR.
- `ruff` en CI y `clippy` para la isla.
- **Listo cuando:** hay una tabla con cifras de partida tomadas en un PC real.

### Fase 1 — Núcleo nativo de captura (G)

- Workspace de Cargo, `qs-py` y compilación en CI y en `build.py`.
- `qs-capture`: monitores y ventanas reales (hoy una ventana es un recorte del
  escritorio, con lo que tenga encima), cursor opcional, color correcto en HDR.
- Evaluar primero los crates `windows-capture` y `xcap`; escribir propio lo que falte.
- **Listo cuando:** captura igual o más rápido que hoy y cae a `mss` si falla.

### Fase 2 — Selección y overlay (M)

- Detectar elementos dentro de la ventana (botones, paneles) con UI Automation.
- Proporciones fijas (1:1, 16:9), tamaño escrito a mano, historial de regiones.
- Medir distancias y copiar el color en varios formatos.
- Dividir `overlay.py` en estado de selección, pintado y teclado.

### Fase 3 — Editor (M)

- Foco (oscurecer el resto), lupa como anotación, sellos, flechas curvas.
- Capas: ordenar, alinear, selección múltiple.
- Fondos y márgenes para compartir (color, degradado, sombra, esquinas).
- Proyecto `.qsnap` que se pueda reabrir y seguir editando.
- Deshacer con menos memoria: hoy cada recorte guarda dos copias de la imagen.
- Dividir `canvas.py` y `editor_window.py`.

### Fase 4 — Texto, traducción y privacidad (M)

- Cancelar la lectura anticipada obsoleta: hoy un bloqueo global hace esperar a
  la lectura que sí se pidió.
- Copiar tablas como tabla y código conservando la sangría.
- Traducción con proveedores intercambiables (incluida una API oficial con clave
  propia), para no depender de un servicio no oficial.
- Censura: validar tarjetas (Luhn), IBAN y DNI por su control; detectar JWT, claves
  privadas, códigos QR y caras; mostrar lo detectado para confirmarlo.

### Fase 5 — Funciones nuevas (G)

- Captura con desplazamiento (páginas largas), unión en `qs-image`.
- Grabación de región o ventana a MP4 y GIF, con audio opcional.
- **Listo cuando:** 10 minutos de grabación sin fotogramas perdidos ni memoria creciente.

### Fase 6 — Biblioteca (M)

- Índice SQLite con búsqueda por el texto que aparece en cada captura.
- Etiquetas, favoritas, filtros, miniaturas en segundo plano y limpieza automática.

### Fase 7 — Isla (M)

- Canal en los dos sentidos: hoy solo la isla habla con la app. Así puede mostrar
  "Copiado", el progreso de una grabación o una miniatura para arrastrar.
- Carátula y progreso de la música por eventos, en vez de consultar cada 900 ms.
- Elegir monitor: hoy solo aparece en el principal.
- Volumen, temporizadores personalizados y ajustes desde QuickSnap.

### Fase 8 — Distribución (M)

- Instalador, firma del ejecutable (requiere comprar un certificado) y actualización.
- CI que genere el instalador en cada versión.
- Accesibilidad (teclado, lector de pantalla) e interfaz en inglés.

### Fase 9 — Errores y acabado (M)

- Recorrer el guion de la Fase 0 en Windows real y registrar todo lo que falle.
- Cada error corregido deja una prueba.
- Candidatos vistos al leer el código, sin reproducir todavía:
  - El lápiz copia todos los puntos en cada movimiento: trazos largos se ralentizan.
  - La censura marca como sensible casi cualquier número de 9 a 19 cifras y
    versiones como `1.2.3.4`.

## Orden

0 → 1 → 2 → 3 → 4 → 5 → 6 → 7 → 8 → 9. Las fases 3, 4, 6 y 7 no dependen de la 1
y se pueden adelantar. Cada fase termina con CI en verde y algo que se puede usar.

## Límites conocidos

- Desde el entorno en la nube se compila y prueba en CI de Windows, pero no se puede
  ver la app en un escritorio real: capturar, grabar y la isla los debe probar una
  persona en su PC.
- Sin subida a la nube, como en la 2.0: las capturas no salen del equipo salvo al
  usar la traducción en línea o Lens.
