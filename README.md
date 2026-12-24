# QuickSnap 📸

**Herramienta de captura y edición de pantalla con OCR, traducción y análisis visual.**

![Version](https://img.shields.io/badge/version-1.0.0-blue)
![Python](https://img.shields.io/badge/python-3.10%20–%203.12-green)
![Platform](https://img.shields.io/badge/platform-Windows-orange)
![License](https://img.shields.io/badge/license-MIT-lightgrey)

---

## 🎯 Descripción

QuickSnap captura cualquier zona de la pantalla con `Impr Pant`, la guarda y la
abre en un editor profesional. Incluye zoom/pan, recorte, dibujo, texto,
desenfoque, pixelado, numeración de pasos, cuentagotas, borradores con relleno
inteligente, OCR multiidioma, traducción, análisis visual con IA y una galería
de capturas.

La aplicación funciona **sin dependencias de IA**; cada fase pesada se carga de
forma perezosa y muestra un aviso claro si falta el paquete correspondiente.

### Estado de implementación

| Fase | Función | Estado | Dependencias |
|------|---------|--------|--------------|
| 1 | Captura, overlay, editor, historial, bandeja, atajos | ✅ Implementada | `requirements.txt` |
| 2 | Borrador inteligente (pincel/lazo) y quitar fondo | ✅ Implementada | Inpaint incluido; fondo: `requirements-ai.txt` |
| 3 | OCR con PaddleOCR | ✅ Implementada | `requirements-ocr.txt` (Python ≤ 3.11) |
| 4 | Traducción con deep-translator | ✅ Implementada | `requirements-ai.txt` |
| 5 | Lens: clasificación + detección + búsquedas | ✅ Implementada | `requirements-vision.txt` |
| 6 | Zoom/pan, recorte, pixelado, numeración, cuentagotas | ✅ Implementada | `requirements.txt` |
| 7 | Historial por comandos (bajo consumo de memoria) | ✅ Implementada | `requirements.txt` |
| 8 | Overlay de carga, toasts y galería de capturas | ✅ Implementada | `requirements.txt` |

---

## ✨ Funcionalidades

### Captura
- `Impr Pant` global o botón «Capturar ahora».
- Overlay sobre **todos los monitores** con lupa, guías y medidas en píxeles.
- `Esc` o clic derecho cancela.
- La captura se guarda en `screenshots/` y se abre en el editor al instante.

### Editor
| Herramienta | Descripción | Atajo |
|------------|-------------|-------|
| ➤ Flecha | Flechas direccionales | `A` |
| ▭ Rectángulo | Rectángulos | `R` |
| ◌ Desenfoque | Difumina zonas sensibles | `B` |
| 🖍 Marcador | Resaltador semitransparente | `H` |
| T Texto | Texto con fuente, tamaño, negrita, cursiva y subrayado | `T` |
| 🖌 Pincel | Borra pintando, con relleno inteligente | - |
| ✂ Lazo | Borra rodeando una zona | - |
| 🎭 Quitar fondo | IA que elimina el fondo | - |
| 🔍 OCR | Reconoce texto (imagen completa o región) | `O` |
| 🔎 Lens | Clasificación, objetos y búsquedas web | `L` |
| ✂️ Recorte | Recorta el área arrastrada (con vista previa) | `C` |
| ▦ Pixelado | Censura una zona con bloques | `P` |
| 🔢 Numeración | Marcadores numerados para tutoriales | `N` |
| 💉 Cuentagotas | Toma un color de la imagen como color de trazo | `I` |
| ↩ / ↪ | Deshacer / rehacer | `Ctrl+Z` / `Ctrl+Y` |
| 💾 / 📋 | Guardar / copiar imagen | `Ctrl+S` / `Ctrl+C` |

### Navegación y zoom
- Rueda del ratón + `Ctrl` para acercar/alejar (`Ctrl++`, `Ctrl+-`).
- `Ctrl+0` restaura el 100 %, `Ctrl+F` ajusta a la ventana.
- Botón central del ratón o `Espacio` + arrastrar para desplazar (pan).
- La barra de estado muestra el zoom y la memoria usada por el historial.
- Arrastra una imagen sobre el editor para abrirla.

### Recorte, pixelado y numeración
- **Recorte**: arrastra sobre el área a conservar; la vista previa oscurece el
  resto y muestra las dimensiones. `Esc` cancela.
- **Pixelado**: arrastra sobre la zona a censurar; el tamaño de bloque se ajusta
  con el deslizador.
- **Numeración**: haz clic para colocar 1, 2, 3… y usa «Reiniciar» para volver
  a 1.

### Galería
- Botón «🖼️ Galería» en el panel principal.
- Miniaturas de las capturas guardadas con tamaño de archivo.
- Clic para abrir en el editor; clic derecho para abrir carpeta o eliminar.

### OCR y traducción
- 11 idiomas de reconocimiento (es, en, ch, ja, ko, fr, de, it, pt, ru, ar).
- Panel lateral con texto original, confianza y traducción independiente.
- Traducción a 20 idiomas con detección automática del idioma de origen.
- Botones para copiar original o traducción.

### Análisis visual (Lens)
- Clasificación de imagen (`google/vit-base-patch16-224`).
- Detección de objetos con cajas (`facebook/detr-resnet-50`).
- Sugerencias de búsqueda en Google/Wikipedia/Bing.

---

## 🚀 Instalación

### Requisitos
- Windows 10/11
- Python 3.10 – 3.12
- 8 GB de RAM (16 GB recomendados para IA)
- Internet para traducción y para descargar modelos la primera vez

### Paso 1 — Entorno virtual

```bat
python -m venv .venv
.venv\Scripts\activate
python -m pip install --upgrade pip
```

### Paso 2 — Dependencias base (obligatorias)

```bat
pip install -r requirements.txt
```

### Paso 3 — Módulos opcionales

```bat
REM Borrador con relleno + traducción
pip install -r requirements-ai.txt

REM Visión artificial (descarga ~300 MB de modelos la primera vez)
pip install -r requirements-vision.txt

REM OCR (requiere Python 3.10 o 3.11)
pip install -r requirements-ocr.txt
```

> ⚠️ `paddlepaddle 2.6.x` no tiene ruedas para Python 3.12. El resto de la app
> funciona en 3.12; para OCR usa 3.10/3.11.

### Paso 4 — Ejecutar

```bat
python main.py
```

También puedes arrancar con doble clic en `run.bat` (crea el entorno si falta).

---

## 🎮 Uso

1. Pulsa `Impr Pant` (o el botón de captura).
2. Arrastra para seleccionar el área; `Esc` cancela.
3. Edita en el editor y guarda con `Ctrl+S`.

### OCR
1. Selecciona la herramienta 🔍.
2. Elige el idioma y pulsa **OCR** (imagen completa) o **Región** y arrastra.
3. Copia el texto original o traduce con **🌐 Traducir**.

### Lens
1. Selecciona 🔎 y pulsa **Analizar imagen** o **Analizar región**.
2. Consulta clasificación, objetos y búsquedas sugeridas.
3. Haz clic en una búsqueda para abrirla en el navegador.

### Eliminar fondo
1. Selecciona 🎭 y pulsa **Eliminar fondo** (requiere `rembg`).
2. El fondo se sustituye por blanco y puedes deshacer con `Ctrl+Z`.

---

## 🏗️ Arquitectura

```
Ligshot-Pro/
├── main.py                  # Punto de entrada y controlador
├── config.py                # Configuración global
├── requirements*.txt        # Dependencias por fase
├── core/
│   ├── capture.py           # Captura mss multi-monitor
│   ├── commands.py          # Comandos reversibles (undo/redo por región)
│   ├── editor.py            # Dibujo, texto, blur, pixelado, numeración, inpaint
│   ├── history.py           # Gestor de historial basado en comandos
│   ├── ocr_engine.py        # PaddleOCR (lazy)
│   ├── translator.py        # deep-translator (lazy)
│   └── vision_engine.py     # Transformers (lazy)
├── ui/
│   ├── app_window.py        # Dashboard (incluye acceso a galería)
│   ├── overlay.py           # Selección de área con lupa
│   ├── canvas.py            # Lienzo QGraphicsView con zoom/pan
│   ├── editor_window.py     # Editor y workers de IA
│   ├── toolbar.py           # Herramientas, zoom y controles
│   ├── loading_overlay.py   # Overlay de carga con spinner y progreso
│   ├── toast.py             # Notificaciones emergentes
│   ├── gallery_window.py    # Galería de capturas
│   ├── ocr_panel.py         # Panel OCR/traducción
│   ├── vision_panel.py      # Panel de análisis visual
│   └── qt_utils.py          # Conversión numpy ↔ Qt
├── utils/
│   ├── hotkeys.py           # Atajo global PrintScreen (pynput)
│   └── tray.py              # Bandeja del sistema (pystray)
├── tests/                   # Pruebas del núcleo sin GUI
└── screenshots/             # Capturas guardadas
```

### Decisiones técnicas relevantes

- **Hilos seguros para Qt**: `pynput` y `pystray` emiten señales Qt; nunca tocan
  widgets desde sus propios hilos.
- **Sin doble captura**: el overlay conserva el fotograma y recorta de memoria.
- **DPI/multi-monitor**: geometría del escritorio virtual y mapeo proporcional a
  los píxeles físicos de la captura.
- **Historial por comandos**: cada edición es un comando que guarda solo la
  región afectada; recortar o quitar el fondo guardan el fotograma completo.
  Así el 4K no multiplica la memoria del undo.
- **Fuentes reales**: negrita/cursiva/subrayado se aplican con las variantes de
  fuente del sistema.
- **Guardado Unicode**: `cv2.imencode` + escritura binaria (evita fallos con
  rutas no ASCII en `cv2.imwrite`).
- **Canvas QGraphicsView**: zoom, pan y mapeo a coordenadas de imagen nativos;
  las señales siguen emitiendo `QPoint` en píxeles de imagen.
- **Recorte integrado**: la vista previa oscurece el exterior y el recorte se
  aplica al soltar, sin ventanas modales.
- **Feedback no bloqueante**: overlay con spinner para OCR/IA y toasts para
  acciones rápidas (guardar, copiar, recortar, pixelar…).
- **Atajos de herramienta seguros**: solo se aplican cuando el lienzo tiene el
  foco, por lo que escribir en campos de texto no cambia de herramienta.
- **Trabajadores persistentes**: los `QThread` de IA siguen vivos hasta terminar
  aunque se cierre el editor.

---

## 🧪 Pruebas

```bat
python -m unittest discover -s tests -v
```

Cubren historial por comandos (dibujo, región, recorte, pixelado, numeración,
reemplazo y memoria), dibujo, texto, blur, borradores, composición RGBA,
pixelado de imagen, contador de numeración y chunking de traducción, sin
necesidad de GUI ni de modelos de IA.

---

## 🔧 Solución de problemas

| Problema | Solución |
|----------|----------|
| `Impr Pant` no responde | Ejecuta como administrador; desactiva la captura de OneDrive; comprueba que otro programa no use la tecla |
| OCR no disponible | Instala `requirements-ocr.txt` con Python 3.10/3.11 |
| La traducción falla | Verifica internet y espera si hay error 429 |
| Lens tarda la primera vez | Descarga ~300 MB de modelos; luego tarda 3–5 s |
| Quitar fondo falla | Instala `rembg` y `onnxruntime` |
| La bandeja no aparece | Windows puede ocultar iconos nuevos en la flecha de la barra de tareas |
| La captura incluye la ventana | La ventana se oculta 130 ms antes de capturar; evita animaciones de fundido |

---

## 📋 Atajos

| Atajo | Acción |
|-------|--------|
| `Impr Pant` | Iniciar captura |
| `Ctrl+S` | Guardar |
| `Ctrl+C` | Copiar imagen |
| `Ctrl+Z` | Deshacer |
| `Ctrl+Y` | Rehacer |
| `Ctrl++` / `Ctrl+-` | Acercar / alejar |
| `Ctrl+0` | Zoom 100 % |
| `Ctrl+F` | Ajustar a la ventana |
| `Espacio` + arrastrar | Desplazar la imagen (pan) |
| `A` `R` `B` `H` `T` `C` `P` `N` `I` `O` `L` | Flecha, rectángulo, desenfoque, marcador, texto, recorte, pixelado, numeración, cuentagotas, OCR, Lens (con el lienzo enfocado) |
| `Esc` | Cancelar operación / cerrar editor |

---

## 📝 Licencia

MIT. Libre para uso personal y comercial.

## 🙏 Créditos

PyQt6 · OpenCV · mss · PaddleOCR · HuggingFace Transformers · rembg ·
deep-translator · pynput · pystray · Pillow
