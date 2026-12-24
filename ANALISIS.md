# Análisis del plan y cambios aplicados

El plan adjunto no era un proyecto, sino un **script generador** (`generate_project.py`)
que crea los archivos. Se ha implementado el proyecto equivalente en la raíz del
workspace, corrigiendo los fallos que impedían que funcionara tal cual.

## Problemas del plan original

| # | Problema | Impacto | Solución implementada |
|---|----------|---------|-----------------------|
| 1 | **Requisitos incompatibles con Python 3.12** (`paddlepaddle==2.6.1`, `numpy==1.26.4`, etc.) | `pip install -r requirements.txt` falla en el entorno actual | Requisitos base separados; IA/OCR/visión en archivos opcionales |
| 2 | El historial guardaba el estado **antes** de dibujar y duplicaba estados | No se podía deshacer hasta el primer estado; `Ctrl+Z` se comportaba mal | `HistoryManager` registra estados confirmados después de cada cambio |
| 3 | `main.py` volvía a capturar la pantalla tras cerrar el overlay | La captura podía no coincidir con lo que el usuario vio | El overlay recorta de la imagen ya capturada, sin segunda captura |
| 4 | El overlay solo cubría el monitor primario | No se podía capturar en multi-monitor | Geometría del escritorio virtual completo + mapeo DPI |
| 5 | `numpy_to_qpixmap` envolvía el buffer de numpy sin copiarlo | Imágenes corruptas o crashes por memoria liberada | `.copy()` en la `QImage` (`ui/qt_utils.py`) |
| 6 | Los eventos de ratón se manejaban en `QMainWindow` con un `QLabel` hijo | Coordenadas incorrectas al editar | Nuevo `ImageCanvas` que emite coordenadas en píxeles de imagen |
| 7 | La barra OCR declaraba `ocr_region_requested` pero **no creaba** el botón de región | Función inaccesible | Botón «Región» añadido y conectado |
| 8 | `get_last_screenshot` ordenaba por nombre, no por fecha | «Editar última» podía abrir una captura antigua | Orden por `st_mtime` |
| 9 | `rembg` devuelve una `PIL.Image` en versiones recientes, el código asumía numpy | Error al quitar fondo | Conversión explícita a numpy |
| 10 | Las cajas de detección de una región no se desplazaban | Cajas dibujadas en la posición equivocada | `_shift_detection()` con el offset de la región |
| 11 | `pynput` y `pystray` ejecutan callbacks en otros hilos y tocaban Qt | Crashes aleatorios | Puentes con señales Qt (`QuickSnapApp`) |
| 12 | Los `QThread` sobrescribían la señal `finished` de Qt | Señales duplicadas/confusas | Señal propia `result_ready` |
| 13 | `cv2.imwrite` falla con rutas no ASCII en Windows | No se podían guardar capturas | `cv2.imencode` + escritura binaria |
| 14 | La traducción usaba `detect()` de una versión que ya no lo tiene | Traducía sin detectar (o fallaba) | Detección opcional + `source="auto"` |
| 15 | Los `print` con emoji rompen consolas Windows (`cp1252`) | Crash al arrancar | `sys.stdout.reconfigure(utf-8)` + `chcp 65001` en `run.bat` |
| 16 | Negrita/cursiva/subrayado se ignoraban | El texto no respetaba el formato elegido | Resolución de variantes de fuente del sistema |
| 17 | Faltaba cancelación/confirmación en varios flujos | Mala experiencia | `Esc`/clic derecho, validación de región mínima, estados en barra |

## Alcance implementado

- **Fase 1**: captura multi-monitor, overlay con lupa, editor completo, historial,
  bandeja, atajos globales, dashboard y guardado/copiado.
- **Fase 2**: borradores con `cv2.inpaint` (pincel y lazo) y eliminación de fondo
  con `rembg` en hilo aparte.
- **Fase 3**: OCR con PaddleOCR (carga perezosa, región o imagen completa).
- **Fase 4**: traducción con deep-translator y panel dedicado.
- **Fase 5**: clasificación/detección con Transformers, cajas y búsquedas web.

## Verificación realizada

- 20 pruebas unitarias del núcleo: **OK**.
- Arranque real de la app con bandeja, hotkey y cierre limpio: **OK**.
- Captura de pantalla real + guardado + lectura de la última captura: **OK**.
- Overlay: selección simulada y recorte correcto: **OK**.
- Editor: arrastre, commit en historial, undo y redo: **OK**.
- OCR/Lens sin dependencias de IA: degradan con aviso, sin crash: **OK**.

## Pendiente / siguientes pasos

1. Instalar `requirements-vision.txt` y validar Lens con modelos reales
   (descarga inicial ~300 MB).
2. Instalar `requirements-ocr.txt` en Python 3.10/3.11 y probar OCR real.
3. Instalar `rembg` + `onnxruntime` y probar quitar fondo con imágenes reales.
4. Probar en un equipo con **varios monitores y escalados DPI distintos**.
5. Opcional: firma/empaquetado con PyInstaller para distribuir un `.exe`.
