# QuickSnap 2.0 — Plan por fases

Objetivo: una herramienta de capturas de calidad comercial para Windows.
El estado anterior (1.0) queda en el primer commit de git.

## Fase 1 — Cimientos
- Ajustes persistentes (`%APPDATA%\QuickSnap`), registro a archivo y captura de errores.
- Instancia única; atajo global y bandeja nativos (sin hilos externos).
- Sistema de diseño: temas claro/oscuro e iconos vectoriales propios.

## Fase 2 — Captura
- Un overlay por monitor, correcto con escalas DPI mezcladas.
- Clic para capturar una ventana, arrastre para región, pantalla completa y temporizador.
- Qué hacer tras capturar: editor, portapapeles o solo guardar.

## Fase 3 — Editor
- Anotaciones como objetos: seleccionar, mover, redimensionar, recolorear, borrar.
- Flecha, línea, rectángulo, elipse, lápiz, marcador, texto en línea, pasos.
- Censura (desenfoque, pixelado, bloque sólido), borrador mágico, recorte.
- Deshacer/rehacer, aviso de cambios sin guardar, exportar PNG/JPG/WEBP/PDF, fijar en pantalla.

## Fase 4 — Texto e IA
- OCR nativo de Windows (funciona en Python 3.12, sin descargas).
- Traducción, lectura de QR y Lens opcional. Nada se dibuja sobre la imagen exportada.

## Fase 5 — Aplicación
- Ventana principal: Inicio, Biblioteca (búsqueda, papelera) y Ajustes.

## Fase 6 — Calidad
- Pruebas de núcleo y de interfaz, revisión visual, empaquetado `.exe` y documentación.

## Fuera de alcance (decisión consciente)
- Subida a la nube: publicaría capturas privadas en servicios de terceros.
- Grabación de vídeo/GIF y captura con desplazamiento: candidatas para una 2.1.
