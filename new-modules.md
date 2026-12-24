# 🔍 Análisis Crítico y Propuestas de Mejora para QuickSnap

He revisado el proyecto completo y tengo observaciones concretas organizadas por **prioridad e impacto**.

---

## 🔴 Problemas Críticos (Resolver Primero)

### 1. **`editor_window.py` es un monstruo de 500+ líneas**
El archivo maneja demasiadas responsabilidades: dibujo, OCR, traducción, visión, mouse events, keyboard events. Esto lo hace difícil de mantener.

**Solución**: Dividir en componentes con el patrón **Mediator**:

```
ui/editor_window.py       → Solo orquestación (100 líneas)
ui/canvas_widget.py       → Solo dibujo y eventos de mouse
ui/panels/ocr_panel.py    → Panel OCR (ya existe)
ui/panels/vision_panel.py → Panel Visión (ya existe)
core/commands.py          → Patrón Command para undo/redo
```

### 2. **El sistema Undo/Redo copia imágenes completas**
Cada `push_state()` hace `image.copy()`. Con imágenes de 4K, esto consume **~30MB por paso × 30 pasos = 900MB de RAM**.

**Solución**: Usar **Command Pattern** (guardar operaciones, no imágenes):

```python
# En lugar de copiar la imagen entera:
class DrawCommand:
    def __init__(self, tool, start, end, color, width):
        self.tool = tool
        self.start = start
        self.end = end
        self.color = color
        self.width = width
    
    def execute(self, image):
        # Aplica el dibujo
        ...
    
    def undo(self, image):
        # Restaura el estado anterior
        ...
```

### 3. **No hay feedback visual durante operaciones largas**
OCR tarda 2-5 segundos, Visión 5-30 segundos, eliminar fondo 2-10 segundos. El usuario no sabe si la app se congeló.

**Solución**: Agregar un **overlay de progreso** en el canvas:

```python
class LoadingOverlay(QWidget):
    def __init__(self, parent):
        super().__init__(parent)
        self.setup_ui()  # Spinner + mensaje
    
    def show_progress(self, message, percentage=None):
        ...
```

---

## 🟡 Mejoras de Alto Impacto

### 4. **No hay Zoom ni Pan en el editor**
Para editar detalles pequeños es imposible trabajar sin zoom.

```python
# Agregar al canvas:
- Ctrl + Rueda del mouse → Zoom in/out
- Ctrl + 0 → Reset zoom (100%)
- Ctrl + + → Zoom in
- Ctrl + - → Zoom out
- Espacio + Arrastrar → Pan (mover vista)
```

### 5. **No hay herramienta de Recorte (Crop)**
Es una de las herramientas más básicas y no está.

### 6. **No hay herramienta de Pixelado**
Alternativa al blur para censurar información. Muy usada en screenshots.

### 7. **No hay Numeración de Pasos**
Para tutoriales: agregar círculos con números (1, 2, 3...) automáticamente.

### 8. **No hay Selector de Color desde la Imagen (Eyedropper)**
El usuario no puede elegir un color que ya está en la captura.

### 9. **No hay Historial/Galería de Capturas**
No se pueden ver capturas anteriores sin abrir la carpeta manualmente.

---

## 🟢 Mejoras de Experiencia de Usuario

### 10. **Sistema de Temas Claro/Oscuro**
```python
# config.py
THEMES = {
    "dark": {"bg": "#1e1e1e", "fg": "#ffffff", "accent": "#0078d4"},
    "light": {"bg": "#f5f5f5", "fg": "#1e1e1e", "accent": "#0078d4"},
}
```

### 11. **Panel de Configuración**
Actualmente no hay forma de cambiar:
- Idioma por defecto del OCR
- Idioma destino de traducción
- Carpeta de guardado
- Formato de archivo (PNG/JPG/WebP)
- Calidad de compresión
- Atajos de teclado personalizados

### 12. **Notificaciones Toast en lugar de QMessageBox**
Los `QMessageBox` bloquean la UI. Usar notificaciones no intrusivas:

```python
class ToastNotification(QWidget):
    """Notificación flotante que desaparece sola"""
    def __init__(self, message, duration=3000):
        ...
```

### 13. **Atajos de Teclado para Herramientas**
```
A → Flecha (Arrow)
R → Rectángulo
B → Blur
H → Highlighter
T → Texto
E → Eraser
L → Lasso
O → OCR
V → Vision/Lens
```

### 14. **Arrastrar y Soltar**
Permitir arrastrar una imagen desde el explorador de archivos al editor.

---

## 🔵 Mejoras Técnicas y de Rendimiento

### 15. **Carga Perezosa de Modelos IA**
Actualmente los modelos se cargan cuando el usuario hace clic. Mejor precargar en background:

```python
class ModelPreloader(QThread):
    """Precarga modelos mientras el usuario edita"""
    def run(self):
        self.ocr_engine.initialize()
        self.vision_engine.initialize_classifier()
        # etc.
```

### 16. **Sistema de Logging**
No hay logs. Si algo falla, no hay forma de diagnosticar.

```python
import logging

logging.basicConfig(
    filename='quicksnap.log',
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
```

### 17. **Auto-guardado**
Si la app se cierra inesperadamente, se pierde el trabajo.

```python
# Auto-save cada 30 segundos si hay cambios
QTimer.singleShot(30000, self.auto_save)
```

### 18. **Validación de Coordenadas en el Overlay**
Si el usuario selecciona un área de 0×0 o negativa, puede crashear.

### 19. **Manejo de Múltiples Monitores**
El overlay actual solo cubre el monitor principal. Debe cubrir todos.

```python
def capture_all_monitors(self):
    """Captura todos los monitores como una sola imagen"""
    monitors = self.sct.monitors[1:]  # Skip virtual monitor
    # Combinar en una sola imagen
```

### 20. **Optimización de Memoria para Imágenes Grandes**
Para imágenes > 4K, trabajar con thumbnails en el canvas y solo procesar a resolución completa al guardar.

---

## 🟣 Features Nuevas Sugeridas

### 21. **Subida a la Nube Gratuita**
```python
# Opciones gratuitas:
# - Imgur API (gratis, sin cuenta)
# - catbox.moe (gratis, sin API key)
# - file.io (gratis, enlaces temporales)

class CloudUploader:
    def upload_to_imgur(self, image_path):
        """Sube a Imgur y retorna URL"""
        ...
    
    def copy_url_to_clipboard(self, url):
        """Copia URL al portapapeles"""
        ...
```

### 22. **Modo Comparación Antes/Después**
Slider para ver la imagen original vs editada.

### 23. **Anotaciones con Conectores**
Líneas que conectan un punto de la imagen con una nota de texto (útil para documentación técnica).

### 24. **Exportar como PDF**
Para documentación: múltiples capturas en un solo PDF con anotaciones.

### 25. **Modo Grabación de Pasos**
Captura automática cada vez que el usuario hace algo (para crear tutoriales paso a paso).

### 26. **Integración con Portapapeles Mejorado**
- Pegar imagen desde portapapeles al editor
- Copiar región seleccionada directamente
- Historial de portapapeles

### 27. **Filtros de Imagen Adicionales**
```python
FILTERS = {
    "grayscale": "Escala de grises",
    "sepia": "Sepia",
    "invert": "Invertir colores",
    "brightness": "Ajustar brillo",
    "contrast": "Ajustar contraste",
    "sharpen": "Enfocar",
    "edge_detect": "Detectar bordes",
}
```

---

## 📦 Distribución y Empaquetado

### 28. **Script de Empaquetado con PyInstaller**
```python
# build.py
import PyInstaller.__main__

PyInstaller.__main__.run([
    'main.py',
    '--onefile',
    '--windowed',
    '--name=QuickSnap',
    '--icon=assets/icon.ico',
    '--add-data=assets;assets',
])
```

### 29. **Instalador NSIS o Inno Setup**
Para Windows: un instalador profesional `.exe` con:
- Icono en escritorio
- Entrada en menú inicio
- Asociación de archivos
- Desinstalador

### 30. **Actualizador Automático**
```python
class AutoUpdater:
    def check_for_updates(self):
        """Verifica GitHub Releases para nuevas versiones"""
        ...
    
    def download_and_install(self, url):
        """Descarga e instala actualización"""
        ...
```

---

## 🧪 Testing

### 31. **Tests Unitarios**
```python
# tests/test_editor.py
def test_draw_arrow():
    editor = ImageEditor(test_image)
    result = editor.draw_arrow(editor.current_image, (0,0), (100,100))
    assert result.shape == test_image.shape

def test_undo_redo():
    history = HistoryManager()
    # ... testear flujo undo/redo

def test_ocr_empty_image():
    engine = OCREngine()
    result = engine.recognize_text(blank_image)
    assert result['success'] == True
    assert len(result['texts']) == 0
```

### 32. **Tests de Integración**
```python
# tests/test_workflow.py
def test_capture_edit_save_workflow():
    """Test completo: capturar → editar → guardar"""
    ...

def test_ocr_translate_workflow():
    """Test completo: OCR → traducir → copiar"""
    ...
```

---

## 📋 Roadmap Sugerido por Prioridad

| Prioridad | Tarea | Impacto | Esfuerzo |
|-----------|-------|---------|----------|
| 🔴 P0 | Dividir editor_window.py | Mantenibilidad | Medio |
| 🔴 P0 | Undo/Redo con Command Pattern | Memoria | Medio |
| 🔴 P0 | Loading overlay para operaciones largas | UX | Bajo |
| 🟡 P1 | Zoom y Pan en el canvas | UX | Medio |
| 🟡 P1 | Herramienta Crop | Funcionalidad | Bajo |
| 🟡 P1 | Herramienta Pixelado | Funcionalidad | Bajo |
| 🟡 P1 | Numeración de pasos | Funcionalidad | Bajo |
| 🟡 P1 | Eyedropper (selector de color) | UX | Bajo |
| 🟢 P2 | Sistema de temas | UX | Bajo |
| 🟢 P2 | Panel de configuración | UX | Medio |
| 🟢 P2 | Toast notifications | UX | Bajo |
| 🟢 P2 | Atajos de herramientas | UX | Bajo |
| 🔵 P3 | Subida a la nube | Feature | Medio |
| 🔵 P3 | Historial de capturas | Feature | Medio |
| 🔵 P4 | Empaquetado PyInstaller | Distribución | Medio |
| 🔵 P4 | Tests unitarios | Calidad | Alto |
| 🟣 P5 | Auto-updater | Distribución | Alto |
| 🟣 P5 | Grabación de pasos | Feature | Alto |

---

## 🎯 Mi recomendación: ¿Por dónde empezar?

Si tuviera que elegir **solo 3 cosas** para hacer el proyecto significativamente mejor:

### 1. **Zoom + Pan + Crop** (sin esto, el editor es difícil de usar)
### 2. **Command Pattern para Undo/Redo** (sin esto, la app consume demasiada RAM)
### 3. **Loading overlay + Toast notifications** (sin esto, la UX se siente rota)

---

# 🔍 Implementación: Zoom + Pan + Crop

Vamos a reemplazar el `QLabel` actual por un `QGraphicsView` profesional que soporta zoom, pan y crop de forma nativa. Esto transforma completamente la usabilidad del editor.

---

## ⚙️ 1. Actualizar `config.py`

Agregamos la herramienta crop y configuración de zoom:

```python
# ================= TOOLS =================
TOOLS = {
    "arrow": "➤",
    "rectangle": "▭",
    "blur": "◌",
    "highlighter": "🖍",
    "text": "T",
    "eraser_brush": "🖌",
    "eraser_lasso": "✂",
    "remove_bg": "🎭",
    "ocr": "🔍",
    "lens": "🔎",
    # NUEVO: Fase de mejoras
    "crop": "✂️",
}

# ================= ZOOM SETTINGS =================
ZOOM_MIN = 0.10       # 10%
ZOOM_MAX = 10.0       # 1000%
ZOOM_STEP = 1.25      # Factor de zoom por paso
ZOOM_DEFAULT = 1.0    # 100%
ZOOM_FIT_PADDING = 20 # Padding en pixels para "fit to window"

# ================= CROP SETTINGS =================
CROP_OVERLAY_COLOR = (0, 0, 0, 128)  # Overlay oscuro fuera del crop
CROP_BORDER_COLOR = (255, 255, 255)  # Borde del área de crop
CROP_BORDER_WIDTH = 2
CROP_MIN_SIZE = 10   # Tamaño mínimo en pixels
```

---

## 🖼️ 2. Crear nuevo archivo `ui/canvas_widget.py`

Este es el componente central. Reemplaza el `QLabel` por un `QGraphicsView` con zoom, pan y soporte para todas las herramientas:

```python
"""
Canvas Widget
Professional image viewer with Zoom, Pan, and coordinate mapping
Based on QGraphicsView for hardware-accelerated rendering
"""

from PyQt6.QtWidgets import QGraphicsView, QGraphicsScene, QGraphicsPixmapItem, QGraphicsRectItem, QGraphicsEllipseItem
from PyQt6.QtCore import Qt, QRectF, QPointF, pyqtSignal, QRect
from PyQt6.QtGui import QPixmap, QImage, QPainter, QPen, QColor, QWheelEvent, QMouseEvent, QKeyEvent, QCursor
import numpy as np
import cv2
from config import ZOOM_MIN, ZOOM_MAX, ZOOM_STEP, ZOOM_DEFAULT, ZOOM_FIT_PADDING


class ImageCanvas(QGraphicsView):
    """
    Professional image canvas with:
    - Zoom (Ctrl + Mouse Wheel / Ctrl + +/-)
    - Pan (Middle Mouse / Space + Drag)
    - Coordinate mapping for tools
    - Fit to window
    - Zoom indicator
    """
    
    # Signals
    zoom_changed = pyqtSignal(float)          # Emits current zoom level
    mouse_moved_image = pyqtSignal(tuple)      # Emits image coordinates
    mouse_pressed_image = pyqtSignal(tuple, int)  # Emits (coords, button)
    mouse_released_image = pyqtSignal(tuple, int) # Emits (coords, button)
    mouse_dragged_image = pyqtSignal(tuple, tuple)  # Emits (start, current)
    
    def __init__(self, parent=None):
        super().__init__(parent)
        
        # Scene setup
        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)
        
        # Pixmap item (the image)
        self._pixmap_item = QGraphicsPixmapItem()
        self._pixmap_item.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
        self._scene.addItem(self._pixmap_item)
        
        # Zoom state
        self._zoom_level = ZOOM_DEFAULT
        self._zoom_min = ZOOM_MIN
        self._zoom_max = ZOOM_MAX
        
        # Pan state
        self._is_panning = False
        self._pan_start = None
        self._space_pressed = False
        
        # Drawing state (for tools)
        self._is_drawing = False
        self._draw_start = None
        
        # View settings
        self.setRenderHints(
            QPainter.RenderHint.Antialiasing |
            QPainter.RenderHint.SmoothPixmapTransform
        )
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setDragMode(QGraphicsView.DragMode.NoDrag)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setBackgroundBrush(QColor(45, 45, 45))  # Dark background
        self.setFrameShape(QGraphicsView.Shape.NoFrame)
        
        # Cursor
        self.setCursor(QCursor(Qt.CursorShape.CrossCursor))
    
    # ================= Image Management =================
    
    def set_image(self, qpixmap):
        """Set the image to display"""
        self._pixmap_item.setPixmap(qpixmap)
        self._scene.setSceneRect(QRectF(qpixmap.rect()))
        self.fit_to_window()
    
    def get_image_size(self):
        """Get current image dimensions"""
        pixmap = self._pixmap_item.pixmap()
        if pixmap.isNull():
            return (0, 0)
        return (pixmap.width(), pixmap.height())
    
    def numpy_to_qpixmap(self, img_array):
        """Convert numpy array (BGR or BGRA) to QPixmap"""
        if img_array is None or img_array.size == 0:
            return QPixmap()
        
        if len(img_array.shape) == 3 and img_array.shape[2] == 4:
            # BGRA format
            img_rgba = cv2.cvtColor(img_array, cv2.COLOR_BGRA2RGBA)
            height, width, channel = img_rgba.shape
            bytes_per_line = channel * width
            q_img = QImage(
                img_rgba.data, width, height, bytes_per_line,
                QImage.Format.Format_RGBA8888
            )
        elif len(img_array.shape) == 3:
            # BGR format
            img_rgb = cv2.cvtColor(img_array, cv2.COLOR_BGR2RGB)
            height, width, channel = img_rgb.shape
            bytes_per_line = channel * width
            q_img = QImage(
                img_rgb.data, width, height, bytes_per_line,
                QImage.Format.Format_RGB888
            )
        else:
            # Grayscale
            height, width = img_array.shape
            q_img = QImage(
                img_array.data, width, height, width,
                QImage.Format.Format_Grayscale8
            )
        
        return QPixmap.fromImage(q_img)
    
    def display_image(self, img_array):
        """Display numpy image array"""
        qpixmap = self.numpy_to_qpixmap(img_array)
        self.set_image(qpixmap)
    
    def refresh_image(self, img_array):
        """Refresh canvas with updated image (keeps zoom level)"""
        qpixmap = self.numpy_to_qpixmap(img_array)
        self._pixmap_item.setPixmap(qpixmap)
        self._scene.setSceneRect(QRectF(qpixmap.rect()))
    
    # ================= Zoom =================
    
    def zoom_in(self):
        """Zoom in by one step"""
        if self._zoom_level < self._zoom_max:
            self.scale(ZOOM_STEP, ZOOM_STEP)
            self._zoom_level *= ZOOM_STEP
            self._zoom_level = min(self._zoom_level, self._zoom_max)
            self.zoom_changed.emit(self._zoom_level)
    
    def zoom_out(self):
        """Zoom out by one step"""
        if self._zoom_level > self._zoom_min:
            factor = 1.0 / ZOOM_STEP
            self.scale(factor, factor)
            self._zoom_level *= factor
            self._zoom_level = max(self._zoom_level, self._zoom_min)
            self.zoom_changed.emit(self._zoom_level)
    
    def reset_zoom(self):
        """Reset zoom to 100%"""
        self.resetTransform()
        self._zoom_level = ZOOM_DEFAULT
        self.zoom_changed.emit(self._zoom_level)
    
    def fit_to_window(self):
        """Fit image to window with padding"""
        if self._pixmap_item.pixmap().isNull():
            return
        
        self.fitInView(
            self._pixmap_item,
            Qt.AspectRatioMode.KeepAspectRatio
        )
        
        # Calculate actual zoom level after fit
        transform = self.transform()
        self._zoom_level = transform.m11()  # Horizontal scale factor
        self.zoom_changed.emit(self._zoom_level)
    
    def get_zoom_level(self):
        """Get current zoom level"""
        return self._zoom_level
    
    def get_zoom_percentage(self):
        """Get zoom as percentage string"""
        return f"{self._zoom_level * 100:.0f}%"
    
    # ================= Coordinate Mapping =================
    
    def map_to_image(self, widget_pos):
        """
        Convert widget coordinates to image coordinates
        Accounts for zoom, pan, and scene transformations
        """
        scene_pos = self.mapToScene(widget_pos)
        x = int(scene_pos.x())
        y = int(scene_pos.y())
        
        # Check bounds
        img_w, img_h = self.get_image_size()
        if 0 <= x < img_w and 0 <= y < img_h:
            return (x, y)
        return None
    
    def map_from_image(self, image_pos):
        """Convert image coordinates to widget coordinates"""
        scene_pos = QPointF(image_pos[0], image_pos[1])
        return self.mapFromScene(scene_pos)
    
    # ================= Pan =================
    
    def start_pan(self, pos):
        """Start panning"""
        self._is_panning = True
        self._pan_start = pos
        self.setCursor(QCursor(Qt.CursorShape.ClosedHandCursor))
    
    def update_pan(self, pos):
        """Update pan position"""
        if self._is_panning and self._pan_start:
            delta = pos - self._pan_start
            self._pan_start = pos
            
            # Scroll the view
            h_scroll = self.horizontalScrollBar()
            v_scroll = self.verticalScrollBar()
            h_scroll.setValue(h_scroll.value() - delta.x())
            v_scroll.setValue(v_scroll.value() - delta.y())
    
    def end_pan(self):
        """End panning"""
        self._is_panning = False
        self._pan_start = None
        self.setCursor(QCursor(Qt.CursorShape.CrossCursor))
    
    # ================= Event Handlers =================
    
    def wheelEvent(self, event: QWheelEvent):
        """Handle mouse wheel for zoom"""
        if event.modifiers() == Qt.KeyboardModifier.ControlModifier:
            # Ctrl + Wheel = Zoom
            if event.angleDelta().y() > 0:
                self.zoom_in()
            else:
                self.zoom_out()
            event.accept()
        else:
            # Normal scroll
            super().wheelEvent(event)
    
    def mousePressEvent(self, event: QMouseEvent):
        """Handle mouse press"""
        # Middle button = Pan
        if event.button() == Qt.MouseButton.MiddleButton:
            self.start_pan(event.position().toPoint())
            event.accept()
            return
        
        # Space + Left button = Pan
        if self._space_pressed and event.button() == Qt.MouseButton.LeftButton:
            self.start_pan(event.position().toPoint())
            event.accept()
            return
        
        # Left button = Tool interaction
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position().toPoint()
            img_coords = self.map_to_image(pos)
            
            if img_coords:
                self._is_drawing = True
                self._draw_start = img_coords
                self.mouse_pressed_image.emit(img_coords, event.button())
            
            event.accept()
            return
        
        super().mousePressEvent(event)
    
    def mouseMoveEvent(self, event: QMouseEvent):
        """Handle mouse move"""
        # Update cursor position display
        pos = event.position().toPoint()
        img_coords = self.map_to_image(pos)
        
        if img_coords:
            self.mouse_moved_image.emit(img_coords)
        
        # Panning
        if self._is_panning:
            self.update_pan(pos)
            event.accept()
            return
        
        # Drawing (emit for preview)
        if self._is_drawing and self._draw_start:
            if img_coords:
                self.mouse_dragged_image.emit(self._draw_start, img_coords)
            
            event.accept()
            return
        
        super().mouseMoveEvent(event)
    
    def mouseReleaseEvent(self, event: QMouseEvent):
        """Handle mouse release"""
        # End pan
        if event.button() == Qt.MouseButton.MiddleButton or \
           (self._space_pressed and event.button() == Qt.MouseButton.LeftButton):
            self.end_pan()
            event.accept()
            return
        
        # End drawing
        if event.button() == Qt.MouseButton.LeftButton and self._is_drawing:
            pos = event.position().toPoint()
            img_coords = self.map_to_image(pos)
            
            if img_coords:
                self.mouse_released_image.emit(img_coords, event.button())
            
            self._is_drawing = False
            self._draw_start = None
            event.accept()
            return
        
        super().mouseReleaseEvent(event)
    
    def keyPressEvent(self, event: QKeyEvent):
        """Handle key press"""
        if event.key() == Qt.Key.Key_Space:
            self._space_pressed = True
            self.setCursor(QCursor(Qt.CursorShape.OpenHandCursor))
            event.accept()
        elif event.key() == Qt.Key.Key_Plus or event.key() == Qt.Key.Key_Equal:
            if event.modifiers() == Qt.KeyboardModifier.ControlModifier:
                self.zoom_in()
                event.accept()
        elif event.key() == Qt.Key.Key_Minus:
            if event.modifiers() == Qt.KeyboardModifier.ControlModifier:
                self.zoom_out()
                event.accept()
        elif event.key() == Qt.Key.Key_0:
            if event.modifiers() == Qt.KeyboardModifier.ControlModifier:
                self.reset_zoom()
                event.accept()
        elif event.key() == Qt.Key.Key_F:
            if event.modifiers() == Qt.KeyboardModifier.ControlModifier:
                self.fit_to_window()
                event.accept()
        else:
            super().keyPressEvent(event)
    
    def keyReleaseEvent(self, event: QKeyEvent):
        """Handle key release"""
        if event.key() == Qt.Key.Key_Space:
            self._space_pressed = False
            if not self._is_panning:
                self.setCursor(QCursor(Qt.CursorShape.CrossCursor))
            event.accept()
        else:
            super().keyReleaseEvent(event)
    
    # ================= Utility =================
    
    def set_tool_cursor(self, cursor_type="cross"):
        """Set cursor based on active tool"""
        cursors = {
            "cross": Qt.CursorShape.CrossCursor,
            "ibeam": Qt.CursorShape.IBeamCursor,
            "hand": Qt.CursorShape.OpenHandCursor,
            "arrow": Qt.CursorShape.ArrowCursor,
        }
        cursor = cursors.get(cursor_type, Qt.CursorShape.CrossCursor)
        self.setCursor(QCursor(cursor))
```

---

## ✂️ 3. Actualizar `ui/toolbar.py`

Agregamos la herramienta Crop y controles de zoom:

```python
# Agregar en la clase EditorToolbar:

# Nuevas señales:
class EditorToolbar(QWidget):
    # ... señales existentes ...
    
    # Crop signals (NUEVO)
    crop_applied = pyqtSignal(tuple)  # Emits (x1, y1, x2, y2)
    
    # Zoom signals (NUEVO)
    zoom_in_requested = pyqtSignal()
    zoom_out_requested = pyqtSignal()
    zoom_reset_requested = pyqtSignal()
    zoom_fit_requested = pyqtSignal()
```

En el método `init_ui`, agregamos controles de zoom y actualizamos la toolbar:

```python
def init_ui(self):
    layout = QHBoxLayout(self)
    layout.setSpacing(5)
    
    # ================= Tool Buttons =================
    self.tool_buttons = {}
    for tool_name, icon in TOOLS.items():
        btn = QPushButton(icon)
        btn.setFixedSize(40, 40)
        btn.setCheckable(True)
        btn.setToolTip(self._get_tool_tooltip(tool_name))
        btn.clicked.connect(lambda checked, t=tool_name: self.select_tool(t))
        layout.addWidget(btn)
        self.tool_buttons[tool_name] = btn
    self.tool_buttons[self.current_tool].setChecked(True)
    
    layout.addSpacing(10)
    
    # ================= Zoom Controls (NUEVO) =================
    zoom_widget = QWidget()
    zoom_layout = QHBoxLayout(zoom_widget)
    zoom_layout.setContentsMargins(0, 0, 0, 0)
    zoom_layout.setSpacing(2)
    
    zoom_out_btn = QPushButton("−")
    zoom_out_btn.setFixedSize(30, 30)
    zoom_out_btn.setToolTip("Zoom Out (Ctrl+-)")
    zoom_out_btn.setStyleSheet("font-size: 16px; font-weight: bold;")
    zoom_out_btn.clicked.connect(self.zoom_out_requested.emit)
    zoom_layout.addWidget(zoom_out_btn)
    
    self.zoom_label = QLabel("100%")
    self.zoom_label.setFixedWidth(50)
    self.zoom_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    self.zoom_label.setStyleSheet("font-size: 11px; color: #7f8c8d;")
    zoom_layout.addWidget(self.zoom_label)
    
    zoom_in_btn = QPushButton("+")
    zoom_in_btn.setFixedSize(30, 30)
    zoom_in_btn.setToolTip("Zoom In (Ctrl++)")
    zoom_in_btn.setStyleSheet("font-size: 16px; font-weight: bold;")
    zoom_in_btn.clicked.connect(self.zoom_in_requested.emit)
    zoom_layout.addWidget(zoom_in_btn)
    
    zoom_fit_btn = QPushButton("⊡")
    zoom_fit_btn.setFixedSize(30, 30)
    zoom_fit_btn.setToolTip("Ajustar a ventana (Ctrl+F)")
    zoom_fit_btn.setStyleSheet("font-size: 14px;")
    zoom_fit_btn.clicked.connect(self.zoom_fit_requested.emit)
    zoom_layout.addWidget(zoom_fit_btn)
    
    zoom_reset_btn = QPushButton("1:1")
    zoom_reset_btn.setFixedSize(35, 30)
    zoom_reset_btn.setToolTip("Zoom 100% (Ctrl+0)")
    zoom_reset_btn.setStyleSheet("font-size: 10px; font-weight: bold;")
    zoom_reset_btn.clicked.connect(self.zoom_reset_requested.emit)
    zoom_layout.addWidget(zoom_reset_btn)
    
    layout.addWidget(zoom_widget)
    
    layout.addSpacing(10)
    
    # ... resto de controles existentes (text, eraser, ocr, lens, general, actions) ...
```

Actualizamos el método `_get_tool_tooltip`:

```python
def _get_tool_tooltip(self, tool_name):
    tooltips = {
        "arrow": "Flecha",
        "rectangle": "Rectángulo",
        "blur": "Desenfocar",
        "highlighter": "Marcador",
        "text": "Texto",
        "eraser_brush": "Borrador pincel",
        "eraser_lasso": "Borrador lasso",
        "remove_bg": "Eliminar fondo",
        "ocr": "OCR",
        "lens": "Análisis Visual",
        "crop": "Recortar (Crop)",
    }
    return tooltips.get(tool_name, tool_name)
```

Agregamos método para actualizar el zoom label:

```python
def update_zoom_label(self, zoom_level):
    """Update zoom percentage display"""
    percentage = f"{zoom_level * 100:.0f}%"
    self.zoom_label.setText(percentage)
```

---

## ✂️ 4. Crear nuevo archivo `ui/crop_overlay.py`

Overlay visual para la herramienta de crop:

```python
"""
Crop Overlay
Visual overlay for crop selection with handles and preview
"""

from PyQt6.QtWidgets import QWidget
from PyQt6.QtCore import Qt, QRect, QPoint, pyqtSignal
from PyQt6.QtGui import QPainter, QColor, QPen, QBrush, QFont
from config import CROP_BORDER_COLOR, CROP_BORDER_WIDTH, CROP_MIN_SIZE


class CropOverlay(QWidget):
    """
    Overlay widget for crop selection
    Shows darkened area outside selection with handles
    """
    
    crop_confirmed = pyqtSignal(tuple)  # Emits (x1, y1, x2, y2)
    crop_cancelled = pyqtSignal()
    
    def __init__(self, parent=None):
        super().__init__(parent)
        
        self.selection_start = None
        self.selection_end = None
        self.is_selecting = False
        self.is_dragging = False
        self.drag_offset = None
        
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.CrossCursor)
    
    def set_coordinates(self, start, end):
        """Set selection coordinates (in image space)"""
        self.selection_start = start
        self.selection_end = end
        self.update()
    
    def paintEvent(self, event):
        """Draw crop overlay"""
        painter = QPainter(self)
        
        if not self.selection_start or not self.selection_end:
            painter.end()
            return
        
        # Calculate selection rectangle
        x1 = min(self.selection_start[0], self.selection_end[0])
        y1 = min(self.selection_start[1], self.selection_end[1])
        x2 = max(self.selection_start[0], self.selection_end[0])
        y2 = max(self.selection_start[1], self.selection_end[1])
        
        sel_rect = QRect(x1, y1, x2 - x1, y2 - y1)
        
        # Draw dark overlay outside selection
        painter.setBrush(QColor(0, 0, 0, 128))
        painter.setPen(Qt.PenStyle.NoPen)
        
        # Top
        painter.drawRect(0, 0, self.width(), y1)
        # Bottom
        painter.drawRect(0, y2, self.width(), self.height() - y2)
        # Left
        painter.drawRect(0, y1, x1, y2 - y1)
        # Right
        painter.drawRect(x2, y1, self.width() - x2, y2 - y1)
        
        # Draw selection border
        pen = QPen(QColor(*CROP_BORDER_COLOR), CROP_BORDER_WIDTH)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(sel_rect)
        
        # Draw corner handles
        handle_size = 8
        painter.setBrush(QColor(*CROP_BORDER_COLOR))
        corners = [
            (x1, y1), (x2, y1), (x1, y2), (x2, y2)
        ]
        for cx, cy in corners:
            painter.drawRect(
                cx - handle_size // 2,
                cy - handle_size // 2,
                handle_size,
                handle_size
            )
        
        # Draw dimensions text
        width = x2 - x1
        height = y2 - y1
        dim_text = f"{width} × {height}"
        
        font = QFont("Segoe UI", 10)
        painter.setFont(font)
        painter.setPen(QColor(255, 255, 255))
        
        # Background for text
        text_rect = painter.fontMetrics().boundingRect(dim_text)
        text_x = x1 + 5
        text_y = y1 - 10
        
        if text_y < 15:
            text_y = y2 + 20
        
        painter.setBrush(QColor(0, 0, 0, 180))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(
            text_x - 5, text_y - 15,
            text_rect.width() + 10, text_rect.height() + 5,
            3, 3
        )
        
        painter.setPen(QColor(255, 255, 255))
        painter.drawText(text_x, text_y, dim_text)
        
        # Draw instructions
        painter.setPen(QColor(200, 200, 200, 180))
        painter.setFont(QFont("Segoe UI", 8))
        painter.drawText(
            10, self.height() - 10,
            "Enter: Confirmar | Esc: Cancelar | Arrastrar bordes: Ajustar"
        )
        
        painter.end()
    
    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position().toPoint()
            
            # Check if clicking on existing selection
            if self.selection_start and self.selection_end:
                sel_rect = self._get_selection_rect()
                if sel_rect.contains(pos):
                    # Start dragging the selection
                    self.is_dragging = True
                    self.drag_offset = pos - sel_rect.topLeft()
                    return
            
            # Start new selection
            self.selection_start = (pos.x(), pos.y())
            self.selection_end = (pos.x(), pos.y())
            self.is_selecting = True
            self.update()
    
    def mouseMoveEvent(self, event):
        pos = event.position().toPoint()
        
        if self.is_selecting:
            self.selection_end = (pos.x(), pos.y())
            self.update()
        elif self.is_dragging and self.selection_start and self.selection_end:
            sel_rect = self._get_selection_rect()
            new_x = pos.x() - self.drag_offset.x()
            new_y = pos.y() - self.drag_offset.y()
            
            width = sel_rect.width()
            height = sel_rect.height()
            
            self.selection_start = (new_x, new_y)
            self.selection_end = (new_x + width, new_y + height)
            self.update()
        else:
            # Update cursor based on position
            self._update_cursor(pos)
    
    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            if self.is_selecting:
                self.is_selecting = False
            elif self.is_dragging:
                self.is_dragging = False
                self.drag_offset = None
    
    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Return or event.key() == Qt.Key.Key_Enter:
            if self.selection_start and self.selection_end:
                rect = self._get_selection_rect()
                if rect.width() >= CROP_MIN_SIZE and rect.height() >= CROP_MIN_SIZE:
                    self.crop_confirmed.emit((
                        rect.left(), rect.top(),
                        rect.right(), rect.bottom()
                    ))
        elif event.key() == Qt.Key.Key_Escape:
            self.crop_cancelled.emit()
    
    def _get_selection_rect(self):
        """Get normalized selection rectangle"""
        if not self.selection_start or not self.selection_end:
            return QRect()
        
        x1 = min(self.selection_start[0], self.selection_end[0])
        y1 = min(self.selection_start[1], self.selection_end[1])
        x2 = max(self.selection_start[0], self.selection_end[0])
        y2 = max(self.selection_start[1], self.selection_end[1])
        
        return QRect(x1, y1, x2 - x1, y2 - y1)
    
    def _update_cursor(self, pos):
        """Update cursor based on hover position"""
        if not self.selection_start or not self.selection_end:
            self.setCursor(Qt.CursorShape.CrossCursor)
            return
        
        sel_rect = self._get_selection_rect()
        
        if sel_rect.contains(pos):
            self.setCursor(Qt.CursorShape.SizeAllCursor)
        else:
            self.setCursor(Qt.CursorShape.CrossCursor)
```

---

## 🖌️ 5. Actualizar `ui/editor_window.py`

Reemplazamos el `QLabel` por el nuevo `ImageCanvas` e integramos Crop:

```python
"""
Editor Window
Main image editing canvas with tools
Replaces QLabel with ImageCanvas for zoom/pan support
"""

from PyQt6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QFileDialog, QInputDialog, QApplication, QMessageBox
)
from PyQt6.QtCore import Qt, QPoint, QThread, pyqtSignal
from PyQt6.QtGui import QPixmap, QImage, QKeyEvent, QCursor
import numpy as np
import cv2
from datetime import datetime
from config import (
    SCREENSHOTS_DIR, DEFAULT_COLOR, DEFAULT_PEN_WIDTH,
    TRANSLATION_LANGUAGES, CROP_MIN_SIZE
)
from core.editor import ImageEditor
from core.history import HistoryManager
from core.ocr_engine import OCREngine
from core.translator import Translator
from core.vision_engine import VisionEngine
from ui.toolbar import EditorToolbar
from ui.canvas_widget import ImageCanvas
from ui.ocr_panel import OCRPanel
from ui.vision_panel import VisionPanel
from ui.crop_overlay import CropOverlay


class OCRWorker(QThread):
    finished = pyqtSignal(dict)
    def __init__(self, ocr_engine, image, region=None):
        super().__init__()
        self.ocr_engine = ocr_engine
        self.image = image
        self.region = region
    def run(self):
        result = self.ocr_engine.recognize_text(self.image, self.region)
        self.finished.emit(result)


class TranslationWorker(QThread):
    finished = pyqtSignal(dict)
    def __init__(self, translator, texts, source, target):
        super().__init__()
        self.translator = translator
        self.texts = texts
        self.source = source
        self.target = target
    def run(self):
        result = self.translator.translate_list(self.texts, self.source, self.target)
        self.finished.emit(result)


class VisionWorker(QThread):
    finished = pyqtSignal(dict)
    def __init__(self, vision_engine, image):
        super().__init__()
        self.vision_engine = vision_engine
        self.image = image
    def run(self):
        result = self.vision_engine.analyze_image(image)
        self.finished.emit(result)


class EditorWindow(QMainWindow):
    def __init__(self, image):
        super().__init__()
        self.setWindowTitle("QuickSnap - Editor")
        self.resize(1200, 700)
        
        self.editor = ImageEditor(image)
        self.history = HistoryManager()
        self.history.push_state(self.editor.current_image.copy())
        
        self.ocr_engine = OCREngine()
        self.translator = Translator()
        self.vision_engine = VisionEngine()
        
        # State
        self.drawing = False
        self.last_point = None
        self.current_tool = "arrow"
        self.current_color = DEFAULT_COLOR
        self.pen_width = DEFAULT_PEN_WIDTH
        self.pending_text_position = None
        self.lasso_points = []
        self.brush_points = []
        self.ocr_selection_start = None
        self.ocr_selection_end = None
        self.ocr_selecting = False
        self.ocr_result = None
        self.ocr_worker = None
        self.translation_worker = None
        self.vision_worker = None
        self.lens_selection_start = None
        self.lens_selection_end = None
        self.lens_selecting = False
        
        # Crop state (NUEVO)
        self.crop_active = False
        self.crop_start = None
        self.crop_end = None
        
        self.init_ui()
        self.update_canvas()
    
    def init_ui(self):
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QHBoxLayout(central_widget)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)
        
        # Left side: Canvas + Toolbar
        left_widget = QWidget()
        left_layout = QVBoxLayout(left_widget)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(0)
        
        # ===== NUEVO: ImageCanvas en lugar de QLabel =====
        self.canvas = ImageCanvas()
        self.canvas.setMinimumSize(400, 300)
        
        # Connect canvas signals
        self.canvas.mouse_pressed_image.connect(self.on_canvas_mouse_press)
        self.canvas.mouse_released_image.connect(self.on_canvas_mouse_release)
        self.canvas.mouse_dragged_image.connect(self.on_canvas_mouse_drag)
        self.canvas.mouse_moved_image.connect(self.on_canvas_mouse_move)
        self.canvas.zoom_changed.connect(self.on_zoom_changed)
        
        left_layout.addWidget(self.canvas, stretch=1)
        
        # Status bar with coordinates and zoom (NUEVO)
        self.status_bar = QLabel("Listo | Zoom: 100% | Posición: -")
        self.status_bar.setStyleSheet("""
            background-color: #2c3e50;
            color: #bdc3c7;
            font-size: 11px;
            padding: 4px 10px;
        """)
        self.status_bar.setFixedHeight(25)
        left_layout.addWidget(self.status_bar)
        
        # Toolbar
        self.toolbar = EditorToolbar()
        self.toolbar.tool_changed.connect(self.on_tool_changed)
        self.toolbar.color_changed.connect(self.on_color_changed)
        self.toolbar.undo_requested.connect(self.on_undo)
        self.toolbar.redo_requested.connect(self.on_redo)
        self.toolbar.save_requested.connect(self.on_save)
        self.toolbar.close_requested.connect(self.close)
        self.toolbar.font_changed.connect(self.on_font_changed)
        self.toolbar.font_size_changed.connect(self.on_font_size_changed)
        self.toolbar.font_style_changed.connect(self.on_font_style_changed)
        self.toolbar.eraser_size_changed.connect(self.on_eraser_size_changed)
        self.toolbar.remove_bg_requested.connect(self.on_remove_background)
        self.toolbar.ocr_requested.connect(self.on_ocr_full_image)
        self.toolbar.ocr_region_requested.connect(self.on_ocr_region_start)
        self.toolbar.ocr_lang_changed.connect(self.on_ocr_lang_changed)
        self.toolbar.translate_requested.connect(self.on_translate_requested)
        self.toolbar.translation_target_changed.connect(self.on_translation_target_changed)
        self.toolbar.lens_analyze_requested.connect(self.on_lens_full_image)
        self.toolbar.lens_region_requested.connect(self.on_lens_region_start)
        
        # NUEVO: Zoom signals
        self.toolbar.zoom_in_requested.connect(self.canvas.zoom_in)
        self.toolbar.zoom_out_requested.connect(self.canvas.zoom_out)
        self.toolbar.zoom_reset_requested.connect(self.canvas.reset_zoom)
        self.toolbar.zoom_fit_requested.connect(self.canvas.fit_to_window)
        
        left_layout.addWidget(self.toolbar)
        
        main_layout.addWidget(left_widget, stretch=1)
        
        # Right side: Panels
        right_widget = QWidget()
        right_layout = QVBoxLayout(right_widget)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(0)
        
        self.ocr_panel = OCRPanel()
        self.ocr_panel.copy_original_requested.connect(self.on_ocr_copy_original)
        self.ocr_panel.copy_translation_requested.connect(self.on_ocr_copy_translation)
        self.ocr_panel.close_requested.connect(self.on_ocr_panel_close)
        self.ocr_panel.clear_requested.connect(self.on_ocr_clear)
        self.ocr_panel.hide()
        right_layout.addWidget(self.ocr_panel)
        
        self.vision_panel = VisionPanel()
        self.vision_panel.close_requested.connect(self.on_vision_panel_close)
        self.vision_panel.clear_requested.connect(self.on_vision_clear)
        self.vision_panel.hide()
        right_layout.addWidget(self.vision_panel)
        
        right_widget.hide()
        self.right_widget = right_widget
        main_layout.addWidget(right_widget)
    
    # ================= Canvas Update =================
    
    def update_canvas(self, overlay_image=None):
        """Refresh canvas with current image"""
        display_img = overlay_image if overlay_image is not None else self.editor.current_image
        self.canvas.refresh_image(display_img)
    
    def initial_display(self):
        """Initial image display with fit to window"""
        self.canvas.display_image(self.editor.current_image)
    
    # ================= Canvas Event Handlers (NUEVO) =================
    
    def on_canvas_mouse_press(self, coords, button):
        """Handle mouse press on canvas"""
        if self.current_tool == "text":
            self.pending_text_position = coords
            self._show_text_dialog()
        elif self.current_tool == "eraser_brush":
            self.drawing = True
            self.brush_points = [coords]
        elif self.current_tool == "eraser_lasso":
            self.drawing = True
            self.lasso_points = [coords]
        elif self.current_tool == "crop":
            self.crop_active = True
            self.crop_start = coords
            self.crop_end = coords
        elif self.current_tool == "ocr":
            self.ocr_selecting = True
            self.ocr_selection_start = coords
            self.ocr_selection_end = coords
        elif self.current_tool == "lens":
            self.lens_selecting = True
            self.lens_selection_start = coords
            self.lens_selection_end = coords
        else:
            self.drawing = True
            self.last_point = coords
    
    def on_canvas_mouse_release(self, coords, button):
        """Handle mouse release on canvas"""
        if self.current_tool == "crop" and self.crop_active:
            self.crop_end = coords
            self._apply_crop()
            return
        
        if self.ocr_selecting:
            self.ocr_selecting = False
            self.ocr_selection_end = coords
            self._run_ocr_on_region()
            self.update_canvas()
            return
        
        if self.lens_selecting:
            self.lens_selecting = False
            self.lens_selection_end = coords
            self._run_lens_on_region()
            self.update_canvas()
            return
        
        if self.drawing:
            if self.current_tool == "eraser_brush":
                self.brush_points.append(coords)
                if len(self.brush_points) >= 2:
                    self.history.push_state(self.editor.current_image.copy())
                    self.editor.current_image = self.editor.erase_with_brush(
                        self.editor.current_image, self.brush_points)
                    self.update_canvas()
                self.brush_points = []
                self.drawing = False
            elif self.current_tool == "eraser_lasso":
                self.lasso_points.append(coords)
                if len(self.lasso_points) >= 3:
                    self.history.push_state(self.editor.current_image.copy())
                    self.editor.current_image = self.editor.erase_with_lasso(
                        self.editor.current_image, self.lasso_points)
                    self.update_canvas()
                self.lasso_points = []
                self.drawing = False
            elif self.last_point:
                self.history.push_state(self.editor.current_image.copy())
                if self.current_tool == "arrow":
                    self.editor.draw_arrow(self.editor.current_image, self.last_point, coords)
                elif self.current_tool == "rectangle":
                    self.editor.draw_rectangle(self.editor.current_image, self.last_point, coords)
                elif self.current_tool == "blur":
                    self.editor.apply_blur(self.editor.current_image, self.last_point, coords)
                elif self.current_tool == "highlighter":
                    self.editor.draw_highlighter(self.editor.current_image, self.last_point, coords)
                self.drawing = False
                self.last_point = None
                self.update_canvas()
    
    def on_canvas_mouse_drag(self, start, current):
        """Handle mouse drag on canvas (drawing preview)"""
        if self.drawing and self.last_point:
            preview = self.editor.current_image.copy()
            if self.current_tool == "arrow":
                self.editor.draw_arrow(preview, self.last_point, current)
            elif self.current_tool == "rectangle":
                self.editor.draw_rectangle(preview, self.last_point, current)
            elif self.current_tool == "blur":
                self.editor.apply_blur(preview, self.last_point, current)
            elif self.current_tool == "highlighter":
                self.editor.draw_highlighter(preview, self.last_point, current)
            self.canvas.refresh_image(preview)
        elif self.current_tool == "crop" and self.crop_active:
            self.crop_end = current
            self._update_crop_preview()
        elif self.ocr_selecting:
            self.ocr_selection_end = current
            self._update_ocr_selection_preview()
        elif self.lens_selecting:
            self.lens_selection_end = current
            self._update_lens_selection_preview()
    
    def on_canvas_mouse_move(self, coords):
        """Update status bar with coordinates"""
        zoom = self.canvas.get_zoom_percentage()
        self.status_bar.setText(
            f"Listo | Zoom: {zoom} | Posición: ({coords[0]}, {coords[1]}) | "
            f"Imagen: {self.editor.current_image.shape[1]}×{self.editor.current_image.shape[0]}"
        )
    
    def on_zoom_changed(self, zoom_level):
        """Handle zoom level change"""
        self.toolbar.update_zoom_label(zoom_level)
    
    # ================= Crop Methods (NUEVO) =================
    
    def _apply_crop(self):
        """Apply crop to image"""
        if not self.crop_start or not self.crop_end:
            self.crop_active = False
            return
        
        x1 = min(self.crop_start[0], self.crop_end[0])
        y1 = min(self.crop_start[1], self.crop_end[1])
        x2 = max(self.crop_start[0], self.crop_end[0])
        y2 = max(self.crop_start[1], self.crop_end[1])
        
        # Validate minimum size
        if (x2 - x1) < CROP_MIN_SIZE or (y2 - y1) < CROP_MIN_SIZE:
            QMessageBox.warning(
                self, "Recorte muy pequeño",
                f"El área seleccionada es demasiado pequeña.\n"
                f"Mínimo: {CROP_MIN_SIZE}×{CROP_MIN_SIZE} pixels"
            )
            self.crop_active = False
            self.update_canvas()
            return
        
        # Confirm with user
        reply = QMessageBox.question(
            self, "Confirmar Recorte",
            f"¿Recortar imagen a {x2-x1}×{y2-y1} pixels?\n\n"
            f"Coordenadas: ({x1}, {y1}) → ({x2}, {y2})",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes
        )
        
        if reply == QMessageBox.StandardButton.Yes:
            # Save state for undo
            self.history.push_state(self.editor.current_image.copy())
            
            # Apply crop
            self.editor.current_image = self.editor.current_image[y1:y2, x1:x2].copy()
            
            # Update display
            self.canvas.display_image(self.editor.current_image)
            
            print(f"✂️ Imagen recortada a {x2-x1}×{y2-y1}")
        
        self.crop_active = False
        self.crop_start = None
        self.crop_end = None
    
    def _update_crop_preview(self):
        """Show crop selection preview"""
        if not self.crop_start or not self.crop_end:
            return
        
        preview = self.editor.current_image.copy()
        
        x1 = min(self.crop_start[0], self.crop_end[0])
        y1 = min(self.crop_start[1], self.crop_end[1])
        x2 = max(self.crop_start[0], self.crop_end[0])
        y2 = max(self.crop_start[1], self.crop_end[1])
        
        # Draw semi-transparent overlay outside selection
        overlay = preview.copy()
        overlay.fill(0)
        
        # Darken outside area
        mask = np.zeros_like(preview)
        mask[y1:y2, x1:x2] = preview[y1:y2, x1:x2]
        
        # Draw border
        cv2.rectangle(preview, (x1, y1), (x2, y2), (255, 255, 255), 2)
        
        # Draw corner handles
        handle_size = 6
        corners = [(x1, y1), (x2, y1), (x1, y2), (x2, y2)]
        for cx, cy in corners:
            cv2.rectangle(preview,
                         (cx - handle_size, cy - handle_size),
                         (cx + handle_size, cy + handle_size),
                         (255, 255, 255), -1)
        
        # Draw dimensions
        dim_text = f"{x2-x1} x {y2-y1}"
        cv2.putText(preview, dim_text, (x1 + 5, y1 - 10),
                   cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
        
        self.canvas.refresh_image(preview)
    
    # ================= Preview Methods =================
    
    def _update_ocr_selection_preview(self):
        if not self.ocr_selection_start or not self.ocr_selection_end:
            return
        preview = self.editor.current_image.copy()
        x1, y1 = self.ocr_selection_start
        x2, y2 = self.ocr_selection_end
        cv2.rectangle(preview, (x1, y1), (x2, y2), (255, 165, 0), 3)
        cv2.putText(preview, "OCR", (x1 + 5, y1 + 25),
                   cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 165, 0), 2)
        self.canvas.refresh_image(preview)
    
    def _update_lens_selection_preview(self):
        if not self.lens_selection_start or not self.lens_selection_end:
            return
        preview = self.editor.current_image.copy()
        x1, y1 = self.lens_selection_start
        x2, y2 = self.lens_selection_end
        cv2.rectangle(preview, (x1, y1), (x2, y2), (255, 0, 255), 3)
        cv2.putText(preview, "LENS", (x1 + 5, y1 + 25),
                   cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 0, 255), 2)
        self.canvas.refresh_image(preview)
    
    # ================= Key Events =================
    
    def keyPressEvent(self, event: QKeyEvent):
        modifiers = event.modifiers()
        
        if modifiers == Qt.KeyboardModifier.ControlModifier and event.key() == Qt.Key.Key_Z:
            self.on_undo()
        elif modifiers == Qt.KeyboardModifier.ControlModifier and event.key() == Qt.Key.Key_Y:
            self.on_redo()
        elif modifiers == Qt.KeyboardModifier.ControlModifier and event.key() == Qt.Key.Key_S:
            self.on_save()
        elif modifiers == Qt.KeyboardModifier.ControlModifier and event.key() == Qt.Key.Key_C:
            self.on_copy_to_clipboard()
        elif event.key() == Qt.Key.Key_Escape:
            if self.crop_active:
                self.crop_active = False
                self.crop_start = None
                self.crop_end = None
                self.update_canvas()
            elif self.ocr_selecting:
                self.ocr_selecting = False
                self.update_canvas()
            elif self.lens_selecting:
                self.lens_selecting = False
                self.update_canvas()
            elif self.drawing and self.current_tool == "eraser_lasso":
                self.lasso_points = []
                self.drawing = False
                self.update_canvas()
            else:
                self.close()
        else:
            super().keyPressEvent(event)
    
    # ================= Tool Handlers =================
    
    def on_tool_changed(self, tool_name):
        self.current_tool = tool_name
        
        if tool_name == "text":
            self.canvas.set_tool_cursor("ibeam")
        elif tool_name == "crop":
            self.canvas.set_tool_cursor("cross")
        else:
            self.canvas.set_tool_cursor("cross")
    
    def on_color_changed(self, color):
        self.current_color = color
        self.editor.color = color
    
    def on_font_changed(self, font_name):
        self.editor.font_family = font_name
    
    def on_font_size_changed(self, size):
        self.editor.font_size = size
    
    def on_font_style_changed(self, styles):
        self.editor.font_bold = styles["bold"]
        self.editor.font_italic = styles["italic"]
        self.editor.font_underline = styles["underline"]
    
    def on_eraser_size_changed(self, size):
        self.editor.eraser_brush_size = size
    
    def on_remove_background(self):
        reply = QMessageBox.question(self, "Eliminar Fondo",
            "Esta operación puede tardar varios segundos.\n\n¿Continuar?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes)
        if reply == QMessageBox.StandardButton.Yes:
            self.history.push_state(self.editor.current_image.copy())
            rgba_img = self.editor.remove_background(self.editor.current_image)
            self.editor.current_image = self.editor.composite_on_background(rgba_img, bg_color=(255, 255, 255))
            self.update_canvas()
    
    # ================= Text Methods =================
    
    def _show_text_dialog(self):
        text, accepted = QInputDialog.getMultiLineText(
            self, "Agregar Texto", "Escribe el texto:", "")
        if accepted and text.strip():
            self._commit_text(text)
        self.pending_text_position = None
    
    def _commit_text(self, text):
        if self.pending_text_position is None:
            return
        self.history.push_state(self.editor.current_image.copy())
        self.editor.add_text(self.editor.current_image, self.pending_text_position, text)
        self.update_canvas()
    
    # ================= OCR Methods =================
    
    def on_ocr_full_image(self):
        self._run_ocr(region=None)
    
    def on_ocr_region_start(self):
        QMessageBox.information(self, "OCR por Región",
            "Arrastra el mouse sobre la imagen para seleccionar el área con texto.")
    
    def on_ocr_lang_changed(self, lang):
        self.ocr_engine.change_language(lang)
    
    def _run_ocr_on_region(self):
        if not self.ocr_selection_start or not self.ocr_selection_end:
            return
        x1, y1 = self.ocr_selection_start
        x2, y2 = self.ocr_selection_end
        region = (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))
        if region[2] - region[0] < 10 or region[3] - region[1] < 10:
            QMessageBox.warning(self, "Región muy pequeña", "La región es demasiado pequeña.")
            return
        self._run_ocr(region=region)
    
    def _run_ocr(self, region=None):
        self.right_widget.show()
        self.vision_panel.hide()
        self.ocr_panel.show()
        self.ocr_panel.set_loading()
        self.ocr_worker = OCRWorker(self.ocr_engine, self.editor.current_image, region)
        self.ocr_worker.finished.connect(self._on_ocr_finished)
        self.ocr_worker.start()
    
    def _on_ocr_finished(self, result):
        self.ocr_result = result
        self.ocr_panel.set_ocr_results(result)
        has_text = result['success'] and result['texts']
        self.toolbar.enable_translate_button(has_text)
        if has_text:
            self.history.push_state(self.editor.current_image.copy())
            self.editor.current_image = self.ocr_engine.draw_text_boxes(
                self.editor.current_image, result)
            self.update_canvas()
    
    # ================= Translation Methods =================
    
    def on_translate_requested(self, source_lang, target_lang):
        if not self.ocr_result or not self.ocr_result['success'] or not self.ocr_result['texts']:
            QMessageBox.warning(self, "Sin texto", "Primero ejecuta OCR.")
            return
        target_name = TRANSLATION_LANGUAGES.get(target_lang, target_lang)
        self.ocr_panel.set_translation_loading(target_name)
        texts = [item['text'] for item in self.ocr_result['texts']]
        self.translation_worker = TranslationWorker(self.translator, texts, source_lang, target_lang)
        self.translation_worker.finished.connect(
            lambda result: self._on_translation_finished(result, target_lang, target_name))
        self.translation_worker.start()
    
    def _on_translation_finished(self, result, target_lang, target_name):
        self.ocr_panel.set_translation_results(result, target_name)
        if result['success'] and result['detected_lang']:
            self.ocr_panel.set_detected_language(result['detected_lang'])
    
    def on_translation_target_changed(self, lang):
        pass
    
    def on_ocr_copy_original(self, text):
        QApplication.clipboard().setText(text)
        QMessageBox.information(self, "Copiado", f"✅ Texto original copiado ({len(text)} caracteres)")
    
    def on_ocr_copy_translation(self, text):
        QApplication.clipboard().setText(text)
        QMessageBox.information(self, "Copiado", f"✅ Traducción copiada ({len(text)} caracteres)")
    
    def on_ocr_panel_close(self):
        self.ocr_panel.hide()
        self.toolbar.enable_translate_button(False)
        if self.vision_panel.isHidden():
            self.right_widget.hide()
    
    def on_ocr_clear(self):
        self.ocr_result = None
        self.toolbar.enable_translate_button(False)
    
    # ================= Lens Methods =================
    
    def on_lens_full_image(self):
        self._run_lens_analysis(region=None)
    
    def on_lens_region_start(self):
        QMessageBox.information(self, "Análisis por Región",
            "Arrastra el mouse sobre la imagen para seleccionar el área a analizar.")
    
    def _run_lens_on_region(self):
        if not self.lens_selection_start or not self.lens_selection_end:
            return
        x1, y1 = self.lens_selection_start
        x2, y2 = self.lens_selection_end
        region = (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))
        if region[2] - region[0] < 20 or region[3] - region[1] < 20:
            QMessageBox.warning(self, "Región muy pequeña", "La región es demasiado pequeña.")
            return
        self._run_lens_analysis(region=region)
    
    def _run_lens_analysis(self, region=None):
        self.right_widget.show()
        self.ocr_panel.hide()
        self.vision_panel.show()
        self.vision_panel.set_loading()
        if region:
            x1, y1, x2, y2 = region
            analysis_image = self.editor.current_image[y1:y2, x1:x2].copy()
        else:
            analysis_image = self.editor.current_image.copy()
        self.vision_worker = VisionWorker(self.vision_engine, analysis_image)
        self.vision_worker.finished.connect(self._on_lens_finished)
        self.vision_worker.start()
    
    def _on_lens_finished(self, result):
        ocr_text = None
        if self.ocr_result and self.ocr_result['success']:
            ocr_text = self.ocr_result['full_text']
        self.vision_panel.set_results(result, ocr_text)
        queries = self.vision_engine.generate_search_queries(result, ocr_text)
        if queries:
            search_urls = self.vision_engine.generate_search_urls(queries)
            self.vision_panel.set_search_suggestions(search_urls)
        if result['detection']['success'] and result['detection']['objects']:
            self.history.push_state(self.editor.current_image.copy())
            self.editor.current_image = self.vision_engine.draw_detection_boxes(
                self.editor.current_image, result['detection'])
            self.update_canvas()
    
    def on_vision_panel_close(self):
        self.vision_panel.hide()
        if self.ocr_panel.isHidden():
            self.right_widget.hide()
    
    def on_vision_clear(self):
        pass
    
    # ================= General Actions =================
    
    def on_undo(self):
        previous = self.history.undo(self.editor.current_image)
        if previous is not None:
            self.editor.current_image = previous
            self.canvas.refresh_image(self.editor.current_image)
    
    def on_redo(self):
        next_state = self.history.redo(self.editor.current_image)
        if next_state is not None:
            self.editor.current_image = next_state
            self.canvas.refresh_image(self.editor.current_image)
    
    def on_save(self):
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        default_name = f"quicksnap_{timestamp}.png"
        path, _ = QFileDialog.getSaveFileName(
            self, "Guardar Captura", str(SCREENSHOTS_DIR / default_name),
            "PNG Image (*.png);;JPEG Image (*.jpg)")
        if path:
            cv2.imwrite(path, self.editor.current_image)
    
    def on_copy_to_clipboard(self):
        img_rgb = cv2.cvtColor(self.editor.current_image, cv2.COLOR_BGR2RGB)
        h, w, ch = img_rgb.shape
        bytes_per_line = ch * w
        q_img = QImage(img_rgb.data, w, h, bytes_per_line, QImage.Format.Format_RGB888)
        QApplication.clipboard().setImage(q_img)
    
    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.update_canvas()
    
    def showEvent(self, event):
        """Initial display when window is shown"""
        super().showEvent(event)
        self.initial_display()
```

---

## 🎯 Resumen de lo implementado

### ✅ Zoom
| Acción | Atajo | Descripción |
|--------|-------|-------------|
| Zoom In | `Ctrl + Rueda ↑` o `Ctrl + +` | Acerca la vista |
| Zoom Out | `Ctrl + Rueda ↓` o `Ctrl + -` | Aleja la vista |
| Reset 100% | `Ctrl + 0` | Vuelve al tamaño original |
| Fit Window | `Ctrl + F` | Ajusta imagen a la ventana |
| Indicador | Toolbar | Muestra porcentaje actual |

### ✅ Pan
| Acción | Atajo | Descripción |
|--------|-------|-------------|
| Pan | `Botón central + arrastrar` | Mueve la vista |
| Pan alternativo | `Espacio + arrastrar` | Mueve la vista |
| Cursor | Automático | Cambia a mano durante pan |

### ✅ Crop
| Acción | Descripción |
|--------|-------------|
| Herramienta `✂️` | Selecciona área a recortar |
| Vista previa | Muestra bordes y dimensiones |
| Confirmación | Diálogo antes de aplicar |
| Undo | `Ctrl+Z` revierte el recorte |
| Mínimo | 10×10 pixels |

### ✅ Barra de Estado
Muestra en tiempo real:
- Nivel de zoom
- Coordenadas del mouse
- Dimensiones de la imagen

---

## 🧪 Cómo probar

1. Ejecuta `python main.py`
2. Captura una pantalla
3. En el editor, prueba:
   - **Zoom**: `Ctrl + Rueda del mouse`
   - **Pan**: Mantén `Espacio` y arrastra
   - **Fit**: `Ctrl + F` para ajustar a ventana
   - **Crop**: Selecciona `✂️`, arrastra un área, confirma
   - **Undo del crop**: `Ctrl + Z`
   - **Barra de estado**: Mueve el mouse y verifica coordenadas
   - **Zoom con botones**: Usa `+`, `-`, `⊡`, `1:1` en la toolbar

---

## 🚀 Siguiente paso

Con esto el editor es significativamente más usable. Las próximas mejoras sugeridas serían:

1. **Command Pattern para Undo/Redo** (optimización de memoria)
2. **Loading overlay** para operaciones largas
3. **Herramienta Pixelado** (alternativa al blur)
4. **Numeración de pasos** para tutoriales

**¿Continuamos con alguna de estas mejoras o hacemos el testing exhaustivo?**

# 🧠 Command Pattern para Undo/Redo (Optimización de Memoria)

## El Problema Actual

Cada acción guarda una **copia completa** de la imagen:

| Resolución | Tamaño por copia | 30 pasos | RAM consumida |
|-----------|-----------------|----------|---------------|
| 1920×1080 | ~6 MB | 30 | **~180 MB** |
| 2560×1440 | ~11 MB | 30 | **~330 MB** |
| 3840×2160 (4K) | ~25 MB | 30 | **~750 MB** |

## La Solución: Command Pattern

En lugar de guardar imágenes, guardamos **operaciones** con solo los datos necesarios para revertirlas:

| Operación | Antes (imagen completa) | Después (solo región) | Ahorro |
|-----------|------------------------|----------------------|--------|
| Dibujar flecha | 6 MB | ~50 KB | **99.2%** |
| Blur en región | 6 MB | ~200 KB | **96.7%** |
| Texto | 6 MB | ~30 KB | **99.5%** |
| Crop | 6 MB | 6 MB (inevitable) | 0% |
| Remove BG | 6 MB | 6 MB (inevitable) | 0% |

---

## 📁 1. Crear nuevo archivo `core/commands.py`

```python
"""
Command Pattern Module
Encapsulates editing operations as reversible commands
Dramatically reduces memory usage by storing only affected regions
"""

import numpy as np
import cv2
from abc import ABC, abstractmethod


class Command(ABC):
    """Base class for all undoable commands"""
    
    @abstractmethod
    def execute(self, image):
        """
        Apply the command to the image
        Returns: modified image (numpy array)
        """
        pass
    
    @abstractmethod
    def undo(self, image):
        """
        Reverse the command
        Returns: restored image (numpy array)
        """
        pass
    
    def get_memory_size(self):
        """Estimate memory usage of this command in bytes"""
        return 0


class DrawCommand(Command):
    """
    Command for drawing operations (arrow, rectangle, highlighter, text)
    Stores only the affected region for undo
    """
    
    def __init__(self, tool, params, editor):
        """
        Args:
            tool: str - tool name ('arrow', 'rectangle', 'highlighter', 'text')
            params: dict - tool parameters (start, end, color, text, etc.)
            editor: ImageEditor instance for applying the draw
        """
        self.tool = tool
        self.params = params
        self.editor = editor
        
        # Calculate affected region
        self.affected_region = self._calculate_region()
        
        # Store original region data (small, not full image)
        self.original_region_data = None
    
    def _calculate_region(self):
        """Calculate the bounding box of the affected area"""
        if self.tool == "text":
            pos = self.params.get("position", (0, 0))
            text = self.params.get("text", "")
            # Estimate text region (generous padding)
            font_size = self.editor.font_size
            lines = text.split('\n')
            width = max(len(line) for line in lines) * font_size
            height = len(lines) * (font_size + 5)
            x1 = max(0, pos[0] - 5)
            y1 = max(0, pos[1] - 5)
            x2 = pos[0] + width + 10
            y2 = pos[1] + height + 10
            return (x1, y1, x2, y2)
        else:
            start = self.params.get("start", (0, 0))
            end = self.params.get("end", (0, 0))
            padding = max(self.editor.pen_width * 3, 20)
            
            x1 = max(0, min(start[0], end[0]) - padding)
            y1 = max(0, min(start[1], end[1]) - padding)
            x2 = max(start[0], end[0]) + padding
            y2 = max(start[1], end[1]) + padding
            
            return (x1, y1, x2, y2)
    
    def execute(self, image):
        """Apply drawing operation"""
        # Save original region before drawing
        x1, y1, x2, y2 = self.affected_region
        img_h, img_w = image.shape[:2]
        
        # Clamp to image bounds
        x1 = max(0, min(x1, img_w))
        y1 = max(0, min(y1, img_h))
        x2 = max(0, min(x2, img_w))
        y2 = max(0, min(y2, img_h))
        
        self.affected_region = (x1, y1, x2, y2)
        self.original_region_data = image[y1:y2, x1:x2].copy()
        
        # Apply drawing
        result = image.copy()
        
        if self.tool == "arrow":
            self.editor.draw_arrow(result, self.params["start"], self.params["end"])
        elif self.tool == "rectangle":
            self.editor.draw_rectangle(result, self.params["start"], self.params["end"])
        elif self.tool == "highlighter":
            self.editor.draw_highlighter(result, self.params["start"], self.params["end"])
        elif self.tool == "text":
            self.editor.add_text(result, self.params["position"], self.params["text"])
        
        return result
    
    def undo(self, image):
        """Restore original region"""
        if self.original_region_data is None:
            return image
        
        result = image.copy()
        x1, y1, x2, y2 = self.affected_region
        
        # Restore the saved region
        region_h, region_w = self.original_region_data.shape[:2]
        result[y1:y1+region_h, x1:x1+region_w] = self.original_region_data
        
        return result
    
    def get_memory_size(self):
        if self.original_region_data is not None:
            return self.original_region_data.nbytes
        return 0


class RegionEditCommand(Command):
    """
    Command for region-based edits (blur, eraser brush, eraser lasso)
    Stores only the affected region for undo
    """
    
    def __init__(self, tool, params, editor):
        """
        Args:
            tool: str - 'blur', 'eraser_brush', 'eraser_lasso'
            params: dict - tool parameters
            editor: ImageEditor instance
        """
        self.tool = tool
        self.params = params
        self.editor = editor
        self.affected_region = self._calculate_region()
        self.original_region_data = None
    
    def _calculate_region(self):
        """Calculate affected region"""
        if self.tool == "blur":
            start = self.params.get("start", (0, 0))
            end = self.params.get("end", (0, 0))
            x1 = min(start[0], end[0])
            y1 = min(start[1], end[1])
            x2 = max(start[0], end[0])
            y2 = max(start[1], end[1])
            return (x1, y1, x2, y2)
        
        elif self.tool == "eraser_brush":
            points = self.params.get("points", [])
            if not points:
                return (0, 0, 0, 0)
            xs = [p[0] for p in points]
            ys = [p[1] for p in points]
            padding = self.editor.eraser_brush_size + 10
            x1 = max(0, min(xs) - padding)
            y1 = max(0, min(ys) - padding)
            x2 = max(xs) + padding
            y2 = max(ys) + padding
            return (x1, y1, x2, y2)
        
        elif self.tool == "eraser_lasso":
            points = self.params.get("points", [])
            if not points:
                return (0, 0, 0, 0)
            xs = [p[0] for p in points]
            ys = [p[1] for p in points]
            x1 = max(0, min(xs))
            y1 = max(0, min(ys))
            x2 = max(xs)
            y2 = max(ys)
            return (x1, y1, x2, y2)
        
        return (0, 0, 0, 0)
    
    def execute(self, image):
        """Apply region edit"""
        x1, y1, x2, y2 = self.affected_region
        img_h, img_w = image.shape[:2]
        
        # Clamp to bounds
        x1 = max(0, min(x1, img_w))
        y1 = max(0, min(y1, img_h))
        x2 = max(0, min(x2, img_w))
        y2 = max(0, min(y2, img_h))
        
        self.affected_region = (x1, y1, x2, y2)
        self.original_region_data = image[y1:y2, x1:x2].copy()
        
        # Apply edit
        result = image.copy()
        
        if self.tool == "blur":
            self.editor.apply_blur(result, self.params["start"], self.params["end"])
        elif self.tool == "eraser_brush":
            result = self.editor.erase_with_brush(result, self.params["points"])
        elif self.tool == "eraser_lasso":
            result = self.editor.erase_with_lasso(result, self.params["points"])
        
        return result
    
    def undo(self, image):
        """Restore original region"""
        if self.original_region_data is None:
            return image
        
        result = image.copy()
        x1, y1, x2, y2 = self.affected_region
        
        region_h, region_w = self.original_region_data.shape[:2]
        result[y1:y1+region_h, x1:x1+region_w] = self.original_region_data
        
        return result
    
    def get_memory_size(self):
        if self.original_region_data is not None:
            return self.original_region_data.nbytes
        return 0


class CropCommand(Command):
    """
    Command for crop operations
    Must store full image since crop changes dimensions
    """
    
    def __init__(self, crop_region, original_image):
        """
        Args:
            crop_region: tuple (x1, y1, x2, y2)
            original_image: full image before crop
        """
        self.crop_region = crop_region
        self.original_image = original_image.copy()
    
    def execute(self, image):
        """Apply crop"""
        x1, y1, x2, y2 = self.crop_region
        return image[y1:y2, x1:x2].copy()
    
    def undo(self, image):
        """Restore original image"""
        return self.original_image.copy()
    
    def get_memory_size(self):
        return self.original_image.nbytes


class GlobalEditCommand(Command):
    """
    Command for global operations (remove background, filters)
    Must store full image since entire image is modified
    """
    
    def __init__(self, tool, original_image, editor):
        """
        Args:
            tool: str - 'remove_bg', 'filter', etc.
            original_image: full image before edit
            editor: ImageEditor instance
        """
        self.tool = tool
        self.original_image = original_image.copy()
        self.editor = editor
    
    def execute(self, image):
        """Apply global edit"""
        if self.tool == "remove_bg":
            rgba_img = self.editor.remove_background(image)
            return self.editor.composite_on_background(rgba_img, bg_color=(255, 255, 255))
        return image
    
    def undo(self, image):
        """Restore original image"""
        return self.original_image.copy()
    
    def get_memory_size(self):
        return self.original_image.nbytes


class OCRDrawCommand(Command):
    """
    Command for OCR bounding box drawing
    Stores only the regions where boxes were drawn
    """
    
    def __init__(self, ocr_result, original_image):
        self.ocr_result = ocr_result
        self.original_image = original_image.copy()
    
    def execute(self, image):
        """Draw OCR boxes"""
        from core.ocr_engine import OCREngine
        engine = OCREngine()
        return engine.draw_text_boxes(image, self.ocr_result)
    
    def undo(self, image):
        """Restore original"""
        return self.original_image.copy()
    
    def get_memory_size(self):
        return self.original_image.nbytes


class VisionDrawCommand(Command):
    """
    Command for vision detection box drawing
    """
    
    def __init__(self, detection_result, original_image):
        self.detection_result = detection_result
        self.original_image = original_image.copy()
    
    def execute(self, image):
        """Draw detection boxes"""
        from core.vision_engine import VisionEngine
        engine = VisionEngine()
        return engine.draw_detection_boxes(image, self.detection_result)
    
    def undo(self, image):
        """Restore original"""
        return self.original_image.copy()
    
    def get_memory_size(self):
        return self.original_image.nbytes
```

---

## 🔄 2. Reemplazar `core/history.py`

```python
"""
History Manager Module
Command-based undo/redo system with memory optimization
"""

from config import MAX_UNDO_STACK


class HistoryManager:
    """
    Manages undo/redo using Command Pattern
    
    Memory optimization:
    - DrawCommand: stores only affected region (~50KB vs 6MB)
    - RegionEditCommand: stores only affected region
    - CropCommand: stores full image (unavoidable)
    - GlobalEditCommand: stores full image (unavoidable)
    """
    
    def __init__(self, max_size=MAX_UNDO_STACK):
        self.undo_stack = []  # List of Command objects
        self.redo_stack = []  # List of Command objects
        self.max_size = max_size
    
    def execute_command(self, command, current_image):
        """
        Execute a command and add to undo stack
        
        Args:
            command: Command instance
            current_image: current image state (numpy array)
        
        Returns:
            New image after command execution
        """
        # Execute the command
        new_image = command.execute(current_image)
        
        # Push to undo stack
        self.undo_stack.append(command)
        
        # Limit stack size
        if len(self.undo_stack) > self.max_size:
            self.undo_stack.pop(0)
        
        # Clear redo stack on new action
        self.redo_stack.clear()
        
        return new_image
    
    def undo(self, current_image):
        """
        Undo last command
        
        Args:
            current_image: current image state
        
        Returns:
            Image after undo, or None if nothing to undo
        """
        if not self.undo_stack:
            return None
        
        command = self.undo_stack.pop()
        restored_image = command.undo(current_image)
        
        # Move to redo stack
        self.redo_stack.append(command)
        
        return restored_image
    
    def redo(self, current_image):
        """
        Redo last undone command
        
        Args:
            current_image: current image state
        
        Returns:
            Image after redo, or None if nothing to redo
        """
        if not self.redo_stack:
            return None
        
        command = self.redo_stack.pop()
        new_image = command.execute(current_image)
        
        # Move back to undo stack
        self.undo_stack.append(command)
        
        return new_image
    
    def can_undo(self):
        """Check if undo is available"""
        return len(self.undo_stack) > 0
    
    def can_redo(self):
        """Check if redo is available"""
        return len(self.redo_stack) > 0
    
    def clear(self):
        """Clear all history"""
        self.undo_stack.clear()
        self.redo_stack.clear()
    
    def get_memory_usage(self):
        """
        Get total memory usage of history stack
        Returns: dict with 'undo_bytes', 'redo_bytes', 'total_bytes'
        """
        undo_bytes = sum(cmd.get_memory_size() for cmd in self.undo_stack)
        redo_bytes = sum(cmd.get_memory_size() for cmd in self.redo_stack)
        
        return {
            'undo_bytes': undo_bytes,
            'redo_bytes': redo_bytes,
            'total_bytes': undo_bytes + redo_bytes,
            'undo_count': len(self.undo_stack),
            'redo_count': len(self.redo_stack),
        }
    
    def get_memory_usage_mb(self):
        """Get memory usage in megabytes"""
        usage = self.get_memory_usage()
        return {
            'undo_mb': usage['undo_bytes'] / (1024 * 1024),
            'redo_mb': usage['redo_bytes'] / (1024 * 1024),
            'total_mb': usage['total_bytes'] / (1024 * 1024),
            'undo_count': usage['undo_count'],
            'redo_count': usage['redo_count'],
        }
```

---

## 🖌️ 3. Actualizar `ui/editor_window.py`

Reemplazamos las llamadas a `push_state()` por comandos. Solo muestro los métodos que cambian:

```python
# Agregar import al inicio:
from core.commands import (
    DrawCommand, RegionEditCommand, CropCommand,
    GlobalEditCommand, OCRDrawCommand, VisionDrawCommand
)

# En __init__, reemplazar la inicialización del history:
class EditorWindow(QMainWindow):
    def __init__(self, image):
        super().__init__()
        self.setWindowTitle("QuickSnap - Editor")
        self.resize(1200, 700)
        
        self.editor = ImageEditor(image)
        self.history = HistoryManager()
        # Ya no hacemos push_state inicial, el history empieza vacío
        
        # ... resto del código igual ...
    
    # ================= Reemplazar on_canvas_mouse_release =================
    
    def on_canvas_mouse_release(self, coords, button):
        """Handle mouse release on canvas"""
        if self.current_tool == "crop" and self.crop_active:
            self.crop_end = coords
            self._apply_crop()
            return
        
        if self.ocr_selecting:
            self.ocr_selecting = False
            self.ocr_selection_end = coords
            self._run_ocr_on_region()
            self.update_canvas()
            return
        
        if self.lens_selecting:
            self.lens_selecting = False
            self.lens_selection_end = coords
            self._run_lens_on_region()
            self.update_canvas()
            return
        
        if self.drawing:
            if self.current_tool == "eraser_brush":
                self.brush_points.append(coords)
                if len(self.brush_points) >= 2:
                    # NUEVO: Usar comando en lugar de push_state
                    cmd = RegionEditCommand(
                        tool="eraser_brush",
                        params={"points": self.brush_points.copy()},
                        editor=self.editor
                    )
                    self.editor.current_image = self.history.execute_command(
                        cmd, self.editor.current_image
                    )
                    self.update_canvas()
                self.brush_points = []
                self.drawing = False
                
            elif self.current_tool == "eraser_lasso":
                self.lasso_points.append(coords)
                if len(self.lasso_points) >= 3:
                    # NUEVO: Usar comando
                    cmd = RegionEditCommand(
                        tool="eraser_lasso",
                        params={"points": self.lasso_points.copy()},
                        editor=self.editor
                    )
                    self.editor.current_image = self.history.execute_command(
                        cmd, self.editor.current_image
                    )
                    self.update_canvas()
                self.lasso_points = []
                self.drawing = False
                
            elif self.last_point:
                # NUEVO: Usar DrawCommand
                tool_params = {
                    "start": self.last_point,
                    "end": coords,
                }
                
                if self.current_tool in ["arrow", "rectangle", "highlighter"]:
                    cmd = DrawCommand(
                        tool=self.current_tool,
                        params=tool_params,
                        editor=self.editor
                    )
                    self.editor.current_image = self.history.execute_command(
                        cmd, self.editor.current_image
                    )
                elif self.current_tool == "blur":
                    cmd = RegionEditCommand(
                        tool="blur",
                        params=tool_params,
                        editor=self.editor
                    )
                    self.editor.current_image = self.history.execute_command(
                        cmd, self.editor.current_image
                    )
                
                self.drawing = False
                self.last_point = None
                self.update_canvas()
    
    # ================= Reemplazar _commit_text =================
    
    def _commit_text(self, text):
        if self.pending_text_position is None:
            return
        
        # NUEVO: Usar DrawCommand para texto
        cmd = DrawCommand(
            tool="text",
            params={
                "position": self.pending_text_position,
                "text": text,
            },
            editor=self.editor
        )
        self.editor.current_image = self.history.execute_command(
            cmd, self.editor.current_image
        )
        self.update_canvas()
    
    # ================= Reemplazar _apply_crop =================
    
    def _apply_crop(self):
        """Apply crop to image"""
        if not self.crop_start or not self.crop_end:
            self.crop_active = False
            return
        
        x1 = min(self.crop_start[0], self.crop_end[0])
        y1 = min(self.crop_start[1], self.crop_end[1])
        x2 = max(self.crop_start[0], self.crop_end[0])
        y2 = max(self.crop_start[1], self.crop_end[1])
        
        if (x2 - x1) < CROP_MIN_SIZE or (y2 - y1) < CROP_MIN_SIZE:
            QMessageBox.warning(
                self, "Recorte muy pequeño",
                f"El área seleccionada es demasiado pequeña.\n"
                f"Mínimo: {CROP_MIN_SIZE}×{CROP_MIN_SIZE} pixels"
            )
            self.crop_active = False
            self.update_canvas()
            return
        
        reply = QMessageBox.question(
            self, "Confirmar Recorte",
            f"¿Recortar imagen a {x2-x1}×{y2-y1} pixels?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes
        )
        
        if reply == QMessageBox.StandardButton.Yes:
            # NUEVO: Usar CropCommand
            cmd = CropCommand(
                crop_region=(x1, y1, x2, y2),
                original_image=self.editor.current_image
            )
            self.editor.current_image = self.history.execute_command(
                cmd, self.editor.current_image
            )
            self.canvas.display_image(self.editor.current_image)
            print(f"✂️ Imagen recortada a {x2-x1}×{y2-y1}")
        
        self.crop_active = False
        self.crop_start = None
        self.crop_end = None
    
    # ================= Reemplazar on_remove_background =================
    
    def on_remove_background(self):
        reply = QMessageBox.question(
            self, "Eliminar Fondo",
            "Esta operación puede tardar varios segundos.\n\n¿Continuar?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes
        )
        if reply == QMessageBox.StandardButton.Yes:
            # NUEVO: Usar GlobalEditCommand
            cmd = GlobalEditCommand(
                tool="remove_bg",
                original_image=self.editor.current_image,
                editor=self.editor
            )
            self.editor.current_image = self.history.execute_command(
                cmd, self.editor.current_image
            )
            self.update_canvas()
    
    # ================= Reemplazar _on_ocr_finished =================
    
    def _on_ocr_finished(self, result):
        self.ocr_result = result
        self.ocr_panel.set_ocr_results(result)
        has_text = result['success'] and result['texts']
        self.toolbar.enable_translate_button(has_text)
        
        if has_text:
            # NUEVO: Usar OCRDrawCommand
            cmd = OCRDrawCommand(
                ocr_result=result,
                original_image=self.editor.current_image
            )
            self.editor.current_image = self.history.execute_command(
                cmd, self.editor.current_image
            )
            self.update_canvas()
    
    # ================= Reemplazar _on_lens_finished =================
    
    def _on_lens_finished(self, result):
        ocr_text = None
        if self.ocr_result and self.ocr_result['success']:
            ocr_text = self.ocr_result['full_text']
        
        self.vision_panel.set_results(result, ocr_text)
        
        queries = self.vision_engine.generate_search_queries(result, ocr_text)
        if queries:
            search_urls = self.vision_engine.generate_search_urls(queries)
            self.vision_panel.set_search_suggestions(search_urls)
        
        if result['detection']['success'] and result['detection']['objects']:
            # NUEVO: Usar VisionDrawCommand
            cmd = VisionDrawCommand(
                detection_result=result['detection'],
                original_image=self.editor.current_image
            )
            self.editor.current_image = self.history.execute_command(
                cmd, self.editor.current_image
            )
            self.update_canvas()
    
    # ================= Reemplazar on_undo / on_redo =================
    
    def on_undo(self):
        result = self.history.undo(self.editor.current_image)
        if result is not None:
            self.editor.current_image = result
            self.canvas.refresh_image(self.editor.current_image)
            
            # Show memory usage in status bar
            mem = self.history.get_memory_usage_mb()
            self.status_bar.setText(
                f"↩ Deshacer | Memoria historia: {mem['total_mb']:.1f} MB | "
                f"Zoom: {self.canvas.get_zoom_percentage()}"
            )
    
    def on_redo(self):
        result = self.history.redo(self.editor.current_image)
        if result is not None:
            self.editor.current_image = result
            self.canvas.refresh_image(self.editor.current_image)
            
            mem = self.history.get_memory_usage_mb()
            self.status_bar.setText(
                f"↪ Rehacer | Memoria historia: {mem['total_mb']:.1f} MB | "
                f"Zoom: {self.canvas.get_zoom_percentage()}"
            )
```

---

## 📊 4. Agregar monitor de memoria al status bar

En `ui/editor_window.py`, actualizamos el método `on_canvas_mouse_move`:

```python
def on_canvas_mouse_move(self, coords):
    """Update status bar with coordinates and memory info"""
    zoom = self.canvas.get_zoom_percentage()
    mem = self.history.get_memory_usage_mb()
    img_w, img_h = self.editor.current_image.shape[1], self.editor.current_image.shape[0]
    
    self.status_bar.setText(
        f"Zoom: {zoom} | "
        f"Pos: ({coords[0]}, {coords[1]}) | "
        f"Img: {img_w}×{img_h} | "
        f"Historia: {mem['total_mb']:.1f} MB ({mem['undo_count']} pasos)"
    )
```

---

## 🧪 5. Script de verificación `test_memory.py`

```python
"""
Memory Usage Comparison Test
Run this to verify the Command Pattern optimization
"""

import numpy as np
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from core.history import HistoryManager
from core.commands import DrawCommand, RegionEditCommand, CropCommand
from core.editor import ImageEditor


def test_old_approach():
    """Simulate old approach: full image copies"""
    image = np.random.randint(0, 255, (1080, 1920, 3), dtype=np.uint8)
    undo_stack = []
    
    for i in range(30):
        undo_stack.append(image.copy())
    
    total_bytes = sum(img.nbytes for img in undo_stack)
    total_mb = total_bytes / (1024 * 1024)
    
    print(f"❌ Enfoque antiguo (30 copias de imagen):")
    print(f"   Memoria: {total_mb:.1f} MB")
    print(f"   Por paso: {image.nbytes / (1024*1024):.1f} MB")
    return total_mb


def test_new_approach():
    """Test new approach: Command Pattern"""
    image = np.random.randint(0, 255, (1080, 1920, 3), dtype=np.uint8)
    editor = ImageEditor(image)
    history = HistoryManager(max_size=30)
    
    # Simulate 30 drawing operations
    for i in range(30):
        cmd = DrawCommand(
            tool="arrow",
            params={"start": (100 + i, 100 + i), "end": (200 + i, 200 + i)},
            editor=editor
        )
        image = history.execute_command(cmd, image)
    
    mem = history.get_memory_usage_mb()
    
    print(f"\n✅ Enfoque nuevo (Command Pattern, 30 operaciones):")
    print(f"   Memoria: {mem['total_mb']:.2f} MB")
    print(f"   Por paso: {mem['total_mb'] / 30:.3f} MB")
    print(f"   Pasos en stack: {mem['undo_count']}")
    
    return mem['total_mb']


def test_crop_memory():
    """Test crop command memory (stores full image)"""
    image = np.random.randint(0, 255, (1080, 1920, 3), dtype=np.uint8)
    editor = ImageEditor(image)
    history = HistoryManager(max_size=30)
    
    # Simulate crop
    cmd = CropCommand(
        crop_region=(100, 100, 500, 500),
        original_image=image
    )
    image = history.execute_command(cmd, image)
    
    mem = history.get_memory_usage_mb()
    
    print(f"\n✂️ Crop (guarda imagen completa):")
    print(f"   Memoria: {mem['total_mb']:.1f} MB")
    
    return mem['total_mb']


def test_undo_redo():
    """Verify undo/redo works correctly"""
    image = np.zeros((100, 100, 3), dtype=np.uint8)
    editor = ImageEditor(image)
    editor.color = "#ff0000"
    editor.pen_width = 3
    history = HistoryManager()
    
    # Draw something
    cmd = DrawCommand(
        tool="arrow",
        params={"start": (10, 10), "end": (50, 50)},
        editor=editor
    )
    modified = history.execute_command(cmd, image.copy())
    
    # Verify image changed
    assert not np.array_equal(modified, image), "Image should be modified"
    
    # Undo
    restored = history.undo(modified)
    assert restored is not None, "Undo should return image"
    assert np.array_equal(restored, image), "Undo should restore original"
    
    # Redo
    redone = history.redo(restored)
    assert redone is not None, "Redo should return image"
    assert np.array_equal(redone, modified), "Redo should reapply change"
    
    print(f"\n🔄 Undo/Redo: ✅ Funciona correctamente")


if __name__ == "__main__":
    print("=" * 60)
    print("📊 Test de Memoria: Command Pattern vs Copia Completa")
    print("=" * 60)
    
    old_mb = test_old_approach()
    new_mb = test_new_approach()
    crop_mb = test_crop_memory()
    test_undo_redo()
    
    print(f"\n{'=' * 60}")
    print(f"📈 RESULTADOS:")
    print(f"   Enfoque antiguo: {old_mb:.1f} MB")
    print(f"   Enfoque nuevo:   {new_mb:.2f} MB")
    print(f"   Ahorro:          {((old_mb - new_mb) / old_mb * 100):.1f}%")
    print(f"{'=' * 60}")
```

---

## 🎯 Resumen de la implementación

### ✅ Lo que cambió:

| Componente | Antes | Después |
|-----------|-------|---------|
| `history.py` | Lista de imágenes copiadas | Lista de comandos |
| Operaciones | `push_state(image.copy())` | `execute_command(cmd, image)` |
| Undo | `img.paste(undo_stack.pop())` | `command.undo(image)` |
| Redo | `img.paste(redo_stack.pop())` | `command.execute(image)` |
| Memoria (30 pasos, 1080p) | ~180 MB | ~1.5 MB |

### ✅ Tipos de comandos:

| Comando | Uso | Memoria |
|---------|-----|---------|
| `DrawCommand` | Flechas, rectángulos, texto, highlighter | ~50 KB |
| `RegionEditCommand` | Blur, eraser brush, eraser lasso | ~200 KB |
| `CropCommand` | Recorte | Imagen completa |
| `GlobalEditCommand` | Remove background | Imagen completa |
| `OCRDrawCommand` | Bounding boxes OCR | Imagen completa |
| `VisionDrawCommand` | Bounding boxes detección | Imagen completa |

### ✅ Beneficios:

1. **99% menos memoria** para operaciones de dibujo
2. **Status bar muestra uso de memoria** en tiempo real
3. **Undo/Redo funciona igual** para el usuario
4. **Extensible**: fácil agregar nuevos tipos de comandos
5. **Compatible** con todas las fases anteriores

---

## 🧪 Cómo probar

1. Ejecuta el test de memoria:
```bash
python test_memory.py
```

2. Ejecuta la app y verifica:
```bash
python main.py
```
- Dibuja varias flechas y rectángulos
- Observa la barra de estado: muestra memoria usada
- Presiona `Ctrl+Z` varias veces: debe deshacer correctamente
- Presiona `Ctrl+Y`: debe rehacer correctamente
- Haz un crop y deshazlo: debe restaurar la imagen original

---

## 🚀 Siguiente paso

Con esto la app consume **99% menos memoria** en operaciones normales. Las próximas mejoras serían:

1. **Loading overlay** para operaciones largas
2. **Herramienta Pixelado**
3. **Numeración de pasos**
4. **Eyedropper (selector de color)**

**¿Continuamos con la siguiente mejora o hacemos testing exhaustivo?**

# ⏳ Loading Overlay + Toast Notifications

Vamos a eliminar los `QMessageBox` bloqueantes y reemplazarlos con:
- ✅ **Overlay animado** con spinner para operaciones largas
- ✅ **Mensajes de estado** que se actualizan en tiempo real
- ✅ **Botón de cancelar** cuando sea posible
- ✅ **Toast notifications** para feedback rápido (no intrusivo)
- ✅ **Barra de progreso** para operaciones con pasos conocidos

---

## 🎨 1. Crear nuevo archivo `ui/loading_overlay.py`

```python
"""
Loading Overlay Module
Animated overlay with spinner, progress bar, and cancel button
Displayed during long operations (OCR, Vision, Remove BG, Translation)
"""

from PyQt6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QProgressBar
from PyQt6.QtCore import Qt, QTimer, pyqtSignal, QRect, QSize
from PyQt6.QtGui import QPainter, QColor, QPen, QFont, QConicalGradient, QBrush
import math


class SpinnerWidget(QWidget):
    """Animated spinner widget drawn with QPainter"""
    
    def __init__(self, size=60, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self._angle = 0
        self._color = QColor(52, 152, 219)  # Blue
        self._trail_color = QColor(52, 152, 219, 40)  # Faded blue
        
        # Animation timer
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._update_angle)
        self._timer.start(30)  # ~33 FPS
    
    def _update_angle(self):
        self._angle = (self._angle + 6) % 360
        self.update()
    
    def set_color(self, color):
        """Set spinner color"""
        self._color = QColor(color)
        self._trail_color = QColor(color)
        self._trail_color.setAlpha(40)
    
    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        
        # Calculate center and radius
        center_x = self.width() / 2
        center_y = self.height() / 2
        radius = min(self.width(), self.height()) / 2 - 5
        
        # Draw trail (full circle, faded)
        pen = QPen(self._trail_color, 4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.drawEllipse(
            int(center_x - radius),
            int(center_y - radius),
            int(radius * 2),
            int(radius * 2)
        )
        
        # Draw spinning arc
        pen = QPen(self._color, 4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        
        # Draw arc (270 degrees)
        start_angle = int(self._angle * 16)  # Qt uses 1/16th degree
        span_angle = int(270 * 16)
        
        painter.drawArc(
            int(center_x - radius),
            int(center_y - radius),
            int(radius * 2),
            int(radius * 2),
            start_angle,
            span_angle
        )
        
        painter.end()
    
    def stop(self):
        """Stop the animation"""
        self._timer.stop()
    
    def start(self):
        """Start the animation"""
        self._timer.start(30)


class LoadingOverlay(QWidget):
    """
    Full overlay with spinner, message, progress, and cancel button
    
    Usage:
        overlay.show_loading("Procesando OCR...")
        overlay.update_message("Detectando texto...")
        overlay.set_progress(50)  # Optional
        overlay.hide()
    """
    
    cancel_requested = pyqtSignal()
    
    def __init__(self, parent=None):
        super().__init__(parent)
        
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)
        self.setStyleSheet("background-color: rgba(0, 0, 0, 180);")
        
        self._is_cancellable = False
        
        self.init_ui()
        self.hide()
    
    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.setSpacing(15)
        
        # Container widget (centered)
        container = QWidget()
        container.setFixedWidth(350)
        container.setStyleSheet("""
            QWidget {
                background-color: rgba(44, 62, 80, 240);
                border-radius: 12px;
                border: 1px solid rgba(255, 255, 255, 30);
            }
        """)
        
        container_layout = QVBoxLayout(container)
        container_layout.setContentsMargins(30, 30, 30, 30)
        container_layout.setSpacing(15)
        container_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        
        # Spinner
        self.spinner = SpinnerWidget(size=60)
        self.spinner.set_color("#3498db")
        container_layout.addWidget(self.spinner, alignment=Qt.AlignmentFlag.AlignCenter)
        
        # Title label
        self.title_label = QLabel("Procesando...")
        self.title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.title_label.setStyleSheet("""
            font-size: 16px;
            font-weight: bold;
            color: #ecf0f1;
            background: transparent;
        """)
        container_layout.addWidget(self.title_label)
        
        # Status message
        self.status_label = QLabel("Por favor espera...")
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_label.setWordWrap(True)
        self.status_label.setStyleSheet("""
            font-size: 12px;
            color: #bdc3c7;
            background: transparent;
        """)
        container_layout.addWidget(self.status_label)
        
        # Progress bar (hidden by default)
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setFixedHeight(8)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setStyleSheet("""
            QProgressBar {
                background-color: rgba(255, 255, 255, 30);
                border-radius: 4px;
                border: none;
            }
            QProgressBar::chunk {
                background-color: #3498db;
                border-radius: 4px;
            }
        """)
        self.progress_bar.hide()
        container_layout.addWidget(self.progress_bar)
        
        # Elapsed time label
        self.time_label = QLabel("")
        self.time_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.time_label.setStyleSheet("""
            font-size: 10px;
            color: #7f8c8d;
            background: transparent;
        """)
        container_layout.addWidget(self.time_label)
        
        # Cancel button (hidden by default)
        self.cancel_btn = QPushButton("✖ Cancelar")
        self.cancel_btn.setFixedHeight(35)
        self.cancel_btn.setStyleSheet("""
            QPushButton {
                background-color: rgba(231, 76, 60, 200);
                color: white;
                font-size: 12px;
                font-weight: bold;
                border-radius: 6px;
                border: none;
                padding: 0 20px;
            }
            QPushButton:hover {
                background-color: rgba(192, 57, 43, 220);
            }
        """)
        self.cancel_btn.clicked.connect(self.cancel_requested.emit)
        self.cancel_btn.hide()
        container_layout.addWidget(self.cancel_btn, alignment=Qt.AlignmentFlag.AlignCenter)
        
        layout.addWidget(container, alignment=Qt.AlignmentFlag.AlignCenter)
        
        # Timer for elapsed time
        self._elapsed_seconds = 0
        self._time_timer = QTimer(self)
        self._time_timer.timeout.connect(self._update_elapsed_time)
    
    def show_loading(self, title="Procesando...", message="Por favor espera...", 
                     cancellable=False, show_progress=False):
        """
        Show the loading overlay
        
        Args:
            title: Main title text
            message: Status message
            cancellable: Whether to show cancel button
            show_progress: Whether to show progress bar
        """
        self.title_label.setText(title)
        self.status_label.setText(message)
        self._is_cancellable = cancellable
        
        self.cancel_btn.setVisible(cancellable)
        self.progress_bar.setVisible(show_progress)
        
        if show_progress:
            self.progress_bar.setValue(0)
        
        # Reset elapsed time
        self._elapsed_seconds = 0
        self.time_label.setText("")
        self._time_timer.start(1000)  # Update every second
        
        # Start spinner
        self.spinner.start()
        
        # Show overlay
        self.show()
        self.raise_()
    
    def update_message(self, message):
        """Update status message"""
        self.status_label.setText(message)
    
    def update_title(self, title):
        """Update title"""
        self.title_label.setText(title)
    
    def set_progress(self, value):
        """Set progress bar value (0-100)"""
        self.progress_bar.setVisible(True)
        self.progress_bar.setValue(int(value))
    
    def set_cancellable(self, cancellable):
        """Show/hide cancel button"""
        self.cancel_btn.setVisible(cancellable)
    
    def hide_loading(self):
        """Hide the overlay"""
        self._time_timer.stop()
        self.spinner.stop()
        self.hide()
    
    def _update_elapsed_time(self):
        """Update elapsed time display"""
        self._elapsed_seconds += 1
        minutes = self._elapsed_seconds // 60
        seconds = self._elapsed_seconds % 60
        
        if minutes > 0:
            self.time_label.setText(f"⏱ {minutes}m {seconds}s")
        else:
            self.time_label.setText(f"⏱ {seconds}s")
    
    def resizeEvent(self, event):
        """Ensure overlay covers parent"""
        if self.parent():
            self.setGeometry(self.parent().rect())
        super().resizeEvent(event)
    
    def paintEvent(self, event):
        """Draw semi-transparent background"""
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(0, 0, 0, 180))
        painter.end()
        super().paintEvent(event)
```

---

## 💬 2. Crear nuevo archivo `ui/toast.py`

```python
"""
Toast Notification Module
Non-intrusive notifications that appear and disappear automatically
Replaces QMessageBox for simple feedback
"""

from PyQt6.QtWidgets import QWidget, QLabel, QHBoxLayout, QVBoxLayout, QGraphicsDropShadowEffect
from PyQt6.QtCore import Qt, QTimer, pyqtSignal, QPropertyAnimation, QEasingCurve, QPoint
from PyQt6.QtGui import QColor, QFont


class ToastNotification(QWidget):
    """
    Toast notification that appears at the bottom of the screen
    Auto-disappears after specified duration
    
    Usage:
        ToastNotification.show_success(parent, "Imagen guardada")
        ToastNotification.show_error(parent, "Error al procesar")
        ToastNotification.show_info(parent, "Texto copiado al portapapeles")
    """
    
    def __init__(self, parent, message, toast_type="info", duration=3000):
        super().__init__(parent)
        
        self._duration = duration
        self._toast_type = toast_type
        
        # Window settings
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint |
            Qt.WindowType.Tool |
            Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        
        # Colors based on type
        colors = {
            "success": ("#27ae60", "✅"),
            "error": ("#e74c3c", "❌"),
            "warning": ("#f39c12", "⚠️"),
            "info": ("#3498db", "ℹ️"),
        }
        
        self._bg_color, self._icon = colors.get(toast_type, colors["info"])
        
        self.init_ui(message)
        self.position_toast()
        
        # Auto-hide timer
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide_toast)
    
    def init_ui(self, message):
        layout = QHBoxLayout(self)
        layout.setContentsMargins(15, 10, 15, 10)
        layout.setSpacing(10)
        
        # Icon
        icon_label = QLabel(self._icon)
        icon_label.setStyleSheet(f"font-size: 16px; background: transparent;")
        layout.addWidget(icon_label)
        
        # Message
        msg_label = QLabel(message)
        msg_label.setStyleSheet(f"""
            font-size: 13px;
            color: white;
            font-weight: 500;
            background: transparent;
        """)
        layout.addWidget(msg_label)
        
        # Apply background style
        self.setStyleSheet(f"""
            QWidget {{
                background-color: {self._bg_color};
                border-radius: 8px;
            }}
        """)
        
        # Add shadow effect
        shadow = QGraphicsDropShadowEffect()
        shadow.setBlurRadius(20)
        shadow.setColor(QColor(0, 0, 0, 100))
        shadow.setOffset(0, 3)
        self.setGraphicsEffect(shadow)
        
        # Adjust size
        self.adjustSize()
    
    def position_toast(self):
        """Position toast at bottom center of parent"""
        if self.parent():
            parent_rect = self.parent().rect()
            parent_pos = self.parent().mapToGlobal(QPoint(0, 0))
            
            x = parent_pos.x() + (parent_rect.width() - self.width()) // 2
            y = parent_pos.y() + parent_rect.height() - self.height() - 50
            
            self.move(x, y)
    
    def show_toast(self):
        """Show the toast with fade-in animation"""
        self.show()
        self._timer.start(self._duration)
    
    def hide_toast(self):
        """Hide and destroy the toast"""
        self._timer.stop()
        self.hide()
        self.deleteLater()
    
    # ================= Static Factory Methods =================
    
    @staticmethod
    def show_success(parent, message, duration=3000):
        """Show success toast"""
        toast = ToastNotification(parent, message, "success", duration)
        toast.show_toast()
        return toast
    
    @staticmethod
    def show_error(parent, message, duration=4000):
        """Show error toast"""
        toast = ToastNotification(parent, message, "error", duration)
        toast.show_toast()
        return toast
    
    @staticmethod
    def show_warning(parent, message, duration=3500):
        """Show warning toast"""
        toast = ToastNotification(parent, message, "warning", duration)
        toast.show_toast()
        return toast
    
    @staticmethod
    def show_info(parent, message, duration=3000):
        """Show info toast"""
        toast = ToastNotification(parent, message, "info", duration)
        toast.show_toast()
        return toast
```

---

## 🖌️ 3. Actualizar `ui/editor_window.py`

Integramos el overlay y los toasts. Solo muestro los métodos que cambian:

```python
# Agregar imports al inicio:
from ui.loading_overlay import LoadingOverlay
from ui.toast import ToastNotification

# En __init__, después de crear el canvas:
class EditorWindow(QMainWindow):
    def __init__(self, image):
        super().__init__()
        # ... código existente ...
        
        # NUEVO: Loading overlay
        self.loading_overlay = LoadingOverlay(self)
        
        # ... resto del código ...
    
    def init_ui(self):
        # ... código existente del layout ...
        
        # Al final de init_ui, crear el overlay sobre el widget central
        # (se posiciona automáticamente sobre el editor)
        
    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.update_canvas()
        # NUEVO: Resize overlay to match window
        if hasattr(self, 'loading_overlay'):
            self.loading_overlay.setGeometry(self.centralWidget().rect())
    
    # ================= Reemplazar _run_ocr =================
    
    def _run_ocr(self, region=None):
        """Run OCR with loading overlay"""
        # Show panel
        self.right_widget.show()
        self.vision_panel.hide()
        self.ocr_panel.show()
        self.ocr_panel.set_loading()
        
        # NUEVO: Show loading overlay
        self.loading_overlay.show_loading(
            title="🔍 Procesando OCR",
            message="Inicializando motor de reconocimiento...",
            cancellable=False,
            show_progress=False
        )
        
        # Create worker
        self.ocr_worker = OCRWorker(self.ocr_engine, self.editor.current_image, region)
        self.ocr_worker.started.connect(
            lambda: self.loading_overlay.update_message("Detectando texto en la imagen...")
        )
        self.ocr_worker.finished.connect(self._on_ocr_finished)
        self.ocr_worker.start()
    
    def _on_ocr_finished(self, result):
        """Handle OCR completion"""
        # NUEVO: Hide loading overlay
        self.loading_overlay.hide_loading()
        
        self.ocr_result = result
        self.ocr_panel.set_ocr_results(result)
        has_text = result['success'] and result['texts']
        self.toolbar.enable_translate_button(has_text)
        
        if has_text:
            cmd = OCRDrawCommand(
                ocr_result=result,
                original_image=self.editor.current_image
            )
            self.editor.current_image = self.history.execute_command(
                cmd, self.editor.current_image
            )
            self.update_canvas()
            
            # NUEVO: Toast notification
            text_count = len(result['texts'])
            ToastNotification.show_success(
                self, f"OCR completado: {text_count} textos detectados"
            )
        else:
            if not result['success']:
                ToastNotification.show_error(
                    self, f"Error en OCR: {result['error']}"
                )
            else:
                ToastNotification.show_info(
                    self, "No se detectó texto en la imagen"
                )
    
    # ================= Reemplazar on_translate_requested =================
    
    def on_translate_requested(self, source_lang, target_lang):
        """Handle translate with loading overlay"""
        if not self.ocr_result or not self.ocr_result['success'] or not self.ocr_result['texts']:
            ToastNotification.show_warning(self, "Primero ejecuta OCR para detectar texto")
            return
        
        target_name = TRANSLATION_LANGUAGES.get(target_lang, target_lang)
        
        # NUEVO: Show loading overlay
        self.loading_overlay.show_loading(
            title="🌐 Traduciendo",
            message=f"Traduciendo a {target_name}...",
            cancellable=False,
            show_progress=True
        )
        
        self.ocr_panel.set_translation_loading(target_name)
        
        texts = [item['text'] for item in self.ocr_result['texts']]
        
        # Show progress based on number of texts
        total = len(texts)
        self.loading_overlay.update_message(f"Traduciendo 0/{total} textos...")
        
        self.translation_worker = TranslationWorker(self.translator, texts, source_lang, target_lang)
        self.translation_worker.finished.connect(
            lambda result: self._on_translation_finished(result, target_lang, target_name)
        )
        self.translation_worker.start()
    
    def _on_translation_finished(self, result, target_lang, target_name):
        """Handle translation completion"""
        # NUEVO: Hide loading overlay
        self.loading_overlay.hide_loading()
        
        self.ocr_panel.set_translation_results(result, target_name)
        
        if result['success']:
            if result['detected_lang']:
                self.ocr_panel.set_detected_language(result['detected_lang'])
            
            ToastNotification.show_success(
                self, f"Traducción completada a {target_name}"
            )
        else:
            ToastNotification.show_error(
                self, f"Error en traducción: {result['error']}"
            )
    
    # ================= Reemplazar on_remove_background =================
    
    def on_remove_background(self):
        """Remove background with loading overlay (no more QMessageBox)"""
        # NUEVO: Show loading overlay directly (no confirmation dialog)
        self.loading_overlay.show_loading(
            title="🎭 Eliminando Fondo",
            message="Cargando modelo de IA...\nEsto puede tardar unos segundos.",
            cancellable=False,
            show_progress=False
        )
        
        # Use QTimer to allow the overlay to render before blocking operation
        QTimer.singleShot(100, self._do_remove_background)
    
    def _do_remove_background(self):
        """Actually perform background removal"""
        try:
            self.loading_overlay.update_message("Procesando imagen con IA...")
            
            cmd = GlobalEditCommand(
                tool="remove_bg",
                original_image=self.editor.current_image,
                editor=self.editor
            )
            self.editor.current_image = self.history.execute_command(
                cmd, self.editor.current_image
            )
            self.update_canvas()
            
            self.loading_overlay.hide_loading()
            ToastNotification.show_success(self, "Fondo eliminado correctamente")
            
        except Exception as e:
            self.loading_overlay.hide_loading()
            ToastNotification.show_error(self, f"Error al eliminar fondo: {str(e)}")
    
    # ================= Reemplazar _run_lens_analysis =================
    
    def _run_lens_analysis(self, region=None):
        """Run vision analysis with loading overlay"""
        self.right_widget.show()
        self.ocr_panel.hide()
        self.vision_panel.show()
        self.vision_panel.set_loading()
        
        # NUEVO: Show loading overlay
        self.loading_overlay.show_loading(
            title="🔎 Análisis Visual",
            message="Cargando modelos de IA...\n(Primera vez: descarga ~300MB)",
            cancellable=False,
            show_progress=True
        )
        
        # Get image to analyze
        if region:
            x1, y1, x2, y2 = region
            analysis_image = self.editor.current_image[y1:y2, x1:x2].copy()
        else:
            analysis_image = self.editor.current_image.copy()
        
        self.vision_worker = VisionWorker(self.vision_engine, analysis_image)
        self.vision_worker.finished.connect(self._on_lens_finished)
        self.vision_worker.start()
    
    def _on_lens_finished(self, result):
        """Handle vision analysis completion"""
        # NUEVO: Hide loading overlay
        self.loading_overlay.hide_loading()
        
        ocr_text = None
        if self.ocr_result and self.ocr_result['success']:
            ocr_text = self.ocr_result['full_text']
        
        self.vision_panel.set_results(result, ocr_text)
        
        queries = self.vision_engine.generate_search_queries(result, ocr_text)
        if queries:
            search_urls = self.vision_engine.generate_search_urls(queries)
            self.vision_panel.set_search_suggestions(search_urls)
        
        if result['detection']['success'] and result['detection']['objects']:
            cmd = VisionDrawCommand(
                detection_result=result['detection'],
                original_image=self.editor.current_image
            )
            self.editor.current_image = self.history.execute_command(
                cmd, self.editor.current_image
            )
            self.update_canvas()
        
        # NUEVO: Toast with results summary
        total_objects = len(result['detection'].get('objects', []))
        total_labels = len(result['classification'].get('labels', []))
        
        if total_objects > 0 or total_labels > 0:
            ToastNotification.show_success(
                self,
                f"Análisis completado: {total_objects} objetos, {total_labels} clasificaciones"
            )
        else:
            ToastNotification.show_info(
                self, "No se detectaron objetos en la imagen"
            )
    
    # ================= Reemplazar on_save =================
    
    def on_save(self):
        """Save with toast notification"""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        default_name = f"quicksnap_{timestamp}.png"
        
        path, _ = QFileDialog.getSaveFileName(
            self, "Guardar Captura",
            str(SCREENSHOTS_DIR / default_name),
            "PNG Image (*.png);;JPEG Image (*.jpg)"
        )
        
        if path:
            cv2.imwrite(path, self.editor.current_image)
            # NUEVO: Toast en lugar de print
            filename = os.path.basename(path)
            ToastNotification.show_success(self, f"💾 Guardado: {filename}")
    
    # ================= Reemplazar on_copy_to_clipboard =================
    
    def on_copy_to_clipboard(self):
        """Copy to clipboard with toast"""
        img_rgb = cv2.cvtColor(self.editor.current_image, cv2.COLOR_BGR2RGB)
        h, w, ch = img_rgb.shape
        bytes_per_line = ch * w
        q_img = QImage(img_rgb.data, w, h, bytes_per_line, QImage.Format.Format_RGB888)
        QApplication.clipboard().setImage(q_img)
        
        # NUEVO: Toast
        ToastNotification.show_info(self, "📋 Imagen copiada al portapapeles")
    
    # ================= Reemplazar on_ocr_copy_original =================
    
    def on_ocr_copy_original(self, text):
        QApplication.clipboard().setText(text)
        ToastNotification.show_success(
            self, f"📋 Texto original copiado ({len(text)} caracteres)"
        )
    
    # ================= Reemplazar on_ocr_copy_translation =================
    
    def on_ocr_copy_translation(self, text):
        QApplication.clipboard().setText(text)
        ToastNotification.show_success(
            self, f"📋 Traducción copiada ({len(text)} caracteres)"
        )
    
    # ================= Reemplazar _commit_text =================
    
    def _commit_text(self, text):
        if self.pending_text_position is None:
            return
        
        cmd = DrawCommand(
            tool="text",
            params={"position": self.pending_text_position, "text": text},
            editor=self.editor
        )
        self.editor.current_image = self.history.execute_command(
            cmd, self.editor.current_image
        )
        self.update_canvas()
        
        # NUEVO: Toast
        ToastNotification.show_success(self, "✏️ Texto agregado")
    
    # ================= Reemplazar _apply_crop =================
    
    def _apply_crop(self):
        """Apply crop with toast (no more QMessageBox confirmation)"""
        if not self.crop_start or not self.crop_end:
            self.crop_active = False
            return
        
        x1 = min(self.crop_start[0], self.crop_end[0])
        y1 = min(self.crop_start[1], self.crop_end[1])
        x2 = max(self.crop_start[0], self.crop_end[0])
        y2 = max(self.crop_start[1], self.crop_end[1])
        
        if (x2 - x1) < CROP_MIN_SIZE or (y2 - y1) < CROP_MIN_SIZE:
            # NUEVO: Toast en lugar de QMessageBox
            ToastNotification.show_warning(
                self, f"Área muy pequeña. Mínimo: {CROP_MIN_SIZE}×{CROP_MIN_SIZE}px"
            )
            self.crop_active = False
            self.update_canvas()
            return
        
        # NUEVO: Aplicar directamente sin confirmación (más fluido)
        cmd = CropCommand(
            crop_region=(x1, y1, x2, y2),
            original_image=self.editor.current_image
        )
        self.editor.current_image = self.history.execute_command(
            cmd, self.editor.current_image
        )
        self.canvas.display_image(self.editor.current_image)
        
        # NUEVO: Toast
        ToastNotification.show_success(
            self, f"✂️ Recortado a {x2-x1}×{y2-y1} (Ctrl+Z para deshacer)"
        )
        
        self.crop_active = False
        self.crop_start = None
        self.crop_end = None
    
    # ================= Reemplazar on_undo / on_redo =================
    
    def on_undo(self):
        result = self.history.undo(self.editor.current_image)
        if result is not None:
            self.editor.current_image = result
            self.canvas.refresh_image(self.editor.current_image)
            
            mem = self.history.get_memory_usage_mb()
            self.status_bar.setText(
                f"↩ Deshacer | Memoria: {mem['total_mb']:.1f} MB | "
                f"Zoom: {self.canvas.get_zoom_percentage()}"
            )
        else:
            ToastNotification.show_info(self, "Nada que deshacer")
    
    def on_redo(self):
        result = self.history.redo(self.editor.current_image)
        if result is not None:
            self.editor.current_image = result
            self.canvas.refresh_image(self.editor.current_image)
            
            mem = self.history.get_memory_usage_mb()
            self.status_bar.setText(
                f"↪ Rehacer | Memoria: {mem['total_mb']:.1f} MB | "
                f"Zoom: {self.canvas.get_zoom_percentage()}"
            )
        else:
            ToastNotification.show_info(self, "Nada que rehacer")
```

---

## 📋 4. Agregar import de `QTimer` y `os` al inicio de `editor_window.py`

```python
from PyQt6.QtCore import Qt, QPoint, QThread, pyqtSignal, QTimer
import os
```

---

## 🎯 Resumen de lo implementado

### ✅ Loading Overlay
| Característica | Descripción |
|---------------|-------------|
| Spinner animado | Dibujado con QPainter, sin archivos externos |
| Mensaje de estado | Se actualiza en tiempo real |
| Barra de progreso | Opcional, para operaciones con pasos |
| Tiempo transcurrido | Muestra segundos/minutos |
| Botón cancelar | Opcional, para operaciones cancelables |
| Semi-transparente | No oculta completamente la imagen |

### ✅ Toast Notifications
| Tipo | Color | Icono | Uso |
|------|-------|-------|-----|
| `success` | Verde | ✅ | Guardado, copiado, completado |
| `error` | Rojo | ❌ | Fallos, errores |
| `warning` | Naranja | ⚠️ | Advertencias |
| `info` | Azul | ℹ️ | Información general |

### ✅ Operaciones con overlay:

| Operación | Tiempo típico | Overlay muestra |
|-----------|--------------|-----------------|
| OCR | 2-5s | "Detectando texto..." |
| Traducción | 1-3s | "Traduciendo X/Y textos..." |
| Remove BG | 2-10s | "Procesando con IA..." |
| Análisis Visual | 5-30s | "Cargando modelos..." |

### ✅ Operaciones con toast:

| Operación | Toast |
|-----------|-------|
| Guardar | "💾 Guardado: archivo.png" |
| Copiar imagen | "📋 Imagen copiada al portapapeles" |
| Copiar texto | "📋 Texto copiado (X caracteres)" |
| Texto agregado | "✏️ Texto agregado" |
| Crop aplicado | "✂️ Recortado a WxH" |
| OCR completado | "OCR completado: X textos" |
| Traducción completada | "Traducción completada a Español" |
| Fondo eliminado | "Fondo eliminado correctamente" |
| Análisis completado | "X objetos, Y clasificaciones" |

### ❌ Eliminado:
- Todos los `QMessageBox.question()` de confirmación
- Todos los `QMessageBox.information()` de feedback simple
- Todos los `QMessageBox.warning()` de errores menores

---

## 🧪 Cómo probar

1. Ejecuta `python main.py`
2. Captura una pantalla
3. Prueba cada operación:
   - **OCR**: Observa el overlay con spinner y mensaje
   - **Traducción**: Observa el progreso
   - **Remove BG**: Observa el overlay sin diálogo previo
   - **Análisis Visual**: Observa el overlay con tiempo transcurrido
   - **Guardar**: Observa el toast verde en la parte inferior
   - **Copiar**: Observa el toast azul
   - **Crop**: Observa el toast de confirmación
   - **Undo sin nada**: Observa el toast "Nada que deshacer"

4. Verifica que:
   - Los toasts desaparecen solos después de 3 segundos
   - El overlay no bloquea la ventana (se puede ver detrás)
   - El tiempo transcurrido se actualiza correctamente
   - El spinner gira suavemente

---

## 🚀 Siguiente paso

Con esto la UX es significativamente más fluida y profesional. Las próximas mejoras serían:

1. **Herramienta Pixelado** (alternativa al blur)
2. **Numeración de pasos** para tutoriales
3. **Eyedropper** (selector de color desde la imagen)
4. **Historial/Galería de capturas**

**¿Continuamos con la siguiente mejora?**

# 🚀 Implementación de 4 Mejoras

Vamos a implementar todas de forma integrada:
1. ✳️ **Pixelado** (censura alternativa al blur)
2. 🔢 **Numeración de pasos** (para tutoriales)
3. 💉 **Eyedropper** (selector de color desde la imagen)
4. 🖼️ **Galería de capturas** (historial visual)

---

## ⚙️ 1. Actualizar `config.py`

```python
# ================= TOOLS =================
TOOLS = {
    "arrow": "➤",
    "rectangle": "▭",
    "blur": "◌",
    "highlighter": "🖍",
    "text": "T",
    "eraser_brush": "🖌",
    "eraser_lasso": "✂",
    "remove_bg": "🎭",
    "ocr": "🔍",
    "lens": "🔎",
    "crop": "✂️",
    # NUEVAS HERRAMIENTAS
    "pixelate": "▦",
    "numbering": "🔢",
    "eyedropper": "💉",
}

# ================= PIXELATE SETTINGS =================
PIXELATE_BLOCK_SIZE = 12  # Tamaño del bloque de pixelado (pixels)
PIXELATE_MIN_BLOCK = 4
PIXELATE_MAX_BLOCK = 50

# ================= NUMBERING SETTINGS =================
NUMBERING_RADIUS = 18       # Radio del círculo numerado
NUMBERING_FONT_SIZE = 16    # Tamaño del número
NUMBERING_BG_COLOR = "#e74c3c"  # Color del círculo
NUMBERING_TEXT_COLOR = "#ffffff"  # Color del número
NUMBERING_BORDER_WIDTH = 2

# ================= GALLERY SETTINGS =================
GALLERY_THUMBNAIL_SIZE = (180, 120)  # Tamaño de miniaturas
GALLERY_MAX_ITEMS = 50  # Máximo de capturas a mostrar
```

---

## 🎨 2. Actualizar `core/editor.py`

Agregamos métodos para pixelado y numeración:

```python
# Agregar al inicio de core/editor.py:
from config import (
    DEFAULT_COLOR, DEFAULT_PEN_WIDTH, DEFAULT_FONT, DEFAULT_FONT_SIZE,
    ERASER_BRUSH_SIZE, INPAINT_RADIUS,
    PIXELATE_BLOCK_SIZE, NUMBERING_RADIUS, NUMBERING_FONT_SIZE,
    NUMBERING_BG_COLOR, NUMBERING_TEXT_COLOR, NUMBERING_BORDER_WIDTH
)

# Agregar estos métodos a la clase ImageEditor:

class ImageEditor:
    # ... métodos existentes ...
    
    def __init__(self, image):
        # ... código existente ...
        
        # NUEVO: Estado de numeración
        self.numbering_counter = 1
        self.pixelate_block_size = PIXELATE_BLOCK_SIZE
    
    # ================= PIXELADO =================
    
    def apply_pixelate(self, img, start, end, block_size=None):
        """
        Apply pixelation effect to a region
        More aggressive than blur - completely obscures details
        
        Args:
            img: numpy array (BGR)
            start: (x1, y1) tuple
            end: (x2, y2) tuple
            block_size: size of pixel blocks (default from config)
        """
        if block_size is None:
            block_size = self.pixelate_block_size
        
        x1, y1 = min(start[0], end[0]), min(start[1], end[1])
        x2, y2 = max(start[0], end[0]), max(start[1], end[1])
        
        # Ensure valid region
        if x2 <= x1 or y2 <= y1:
            return img
        
        # Clamp to image bounds
        img_h, img_w = img.shape[:2]
        x1 = max(0, min(x1, img_w))
        y1 = max(0, min(y1, img_h))
        x2 = max(0, min(x2, img_w))
        y2 = max(0, min(y2, img_h))
        
        # Extract region
        region = img[y1:y2, x1:x2].copy()
        
        if region.size == 0:
            return img
        
        # Pixelate: shrink then enlarge
        region_h, region_w = region.shape[:2]
        
        # Calculate small size (at least 1x1)
        small_w = max(1, region_w // block_size)
        small_h = max(1, region_h // block_size)
        
        # Shrink
        small = cv2.resize(region, (small_w, small_h), interpolation=cv2.INTER_LINEAR)
        
        # Enlarge back (nearest neighbor for blocky effect)
        pixelated = cv2.resize(small, (region_w, region_h), interpolation=cv2.INTER_NEAREST)
        
        # Put back
        img[y1:y2, x1:x2] = pixelated
        
        return img
    
    # ================= NUMERACIÓN DE PASOS =================
    
    def add_number_marker(self, img, position, number=None):
        """
        Add a numbered circle marker for tutorials
        
        Args:
            img: numpy array (BGR)
            position: (x, y) center of the marker
            number: number to display (auto-increment if None)
        
        Returns:
            Modified image
        """
        if number is None:
            number = self.numbering_counter
            self.numbering_counter += 1
        
        x, y = position
        radius = NUMBERING_RADIUS
        
        # Convert colors
        bg_color = self.hex_to_bgr(NUMBERING_BG_COLOR)
        text_color = self.hex_to_bgr(NUMBERING_TEXT_COLOR)
        
        # Draw filled circle
        cv2.circle(img, (x, y), radius, bg_color, -1)
        
        # Draw border
        border_color = tuple(min(255, c + 40) for c in bg_color)  # Lighter border
        cv2.circle(img, (x, y), radius, border_color, NUMBERING_BORDER_WIDTH)
        
        # Draw number text
        text = str(number)
        font = cv2.FONT_HERSHEY_SIMPLEX
        font_scale = NUMBERING_FONT_SIZE / 30.0
        thickness = 2
        
        # Get text size for centering
        (text_w, text_h), baseline = cv2.getTextSize(text, font, font_scale, thickness)
        
        # Center the text
        text_x = x - text_w // 2
        text_y = y + text_h // 2
        
        cv2.putText(img, text, (text_x, text_y), font, font_scale, text_color, thickness)
        
        return img
    
    def reset_numbering(self):
        """Reset numbering counter to 1"""
        self.numbering_counter = 1
    
    def set_numbering_counter(self, value):
        """Set numbering counter to specific value"""
        self.numbering_counter = max(1, value)
    
    def get_next_number(self):
        """Get the next number that will be used"""
        return self.numbering_counter
```

---

## 📦 3. Actualizar `core/commands.py`

Agregamos comandos para las nuevas herramientas:

```python
# Agregar al final de core/commands.py:

class PixelateCommand(Command):
    """Command for pixelation effect"""
    
    def __init__(self, params, editor):
        self.params = params
        self.editor = editor
        self.affected_region = self._calculate_region()
        self.original_region_data = None
    
    def _calculate_region(self):
        start = self.params.get("start", (0, 0))
        end = self.params.get("end", (0, 0))
        x1 = min(start[0], end[0])
        y1 = min(start[1], end[1])
        x2 = max(start[0], end[0])
        y2 = max(start[1], end[1])
        return (x1, y1, x2, y2)
    
    def execute(self, image):
        x1, y1, x2, y2 = self.affected_region
        img_h, img_w = image.shape[:2]
        
        x1 = max(0, min(x1, img_w))
        y1 = max(0, min(y1, img_h))
        x2 = max(0, min(x2, img_w))
        y2 = max(0, min(y2, img_h))
        
        self.affected_region = (x1, y1, x2, y2)
        self.original_region_data = image[y1:y2, x1:x2].copy()
        
        result = image.copy()
        self.editor.apply_pixelate(result, self.params["start"], self.params["end"])
        return result
    
    def undo(self, image):
        if self.original_region_data is None:
            return image
        result = image.copy()
        x1, y1, x2, y2 = self.affected_region
        region_h, region_w = self.original_region_data.shape[:2]
        result[y1:y1+region_h, x1:x1+region_w] = self.original_region_data
        return result
    
    def get_memory_size(self):
        if self.original_region_data is not None:
            return self.original_region_data.nbytes
        return 0


class NumberMarkerCommand(Command):
    """Command for numbered circle markers"""
    
    def __init__(self, position, number, editor):
        self.position = position
        self.number = number
        self.editor = editor
        
        # Calculate affected region (circle bounds)
        radius = NUMBERING_RADIUS + 5
        x, y = position
        self.affected_region = (
            max(0, x - radius), max(0, y - radius),
            x + radius, y + radius
        )
        self.original_region_data = None
    
    def execute(self, image):
        x1, y1, x2, y2 = self.affected_region
        img_h, img_w = image.shape[:2]
        
        x1 = max(0, min(x1, img_w))
        y1 = max(0, min(y1, img_h))
        x2 = max(0, min(x2, img_w))
        y2 = max(0, min(y2, img_h))
        
        self.affected_region = (x1, y1, x2, y2)
        self.original_region_data = image[y1:y2, x1:x2].copy()
        
        result = image.copy()
        self.editor.add_number_marker(result, self.position, self.number)
        return result
    
    def undo(self, image):
        if self.original_region_data is None:
            return image
        result = image.copy()
        x1, y1, x2, y2 = self.affected_region
        region_h, region_w = self.original_region_data.shape[:2]
        result[y1:y1+region_h, x1:x1+region_w] = self.original_region_data
        return result
    
    def get_memory_size(self):
        if self.original_region_data is not None:
            return self.original_region_data.nbytes
        return 0
```

---

## 🛠️ 4. Actualizar `ui/toolbar.py`

Agregamos controles para pixelado y numeración:

```python
# Agregar nuevas señales:
class EditorToolbar(QWidget):
    # ... señales existentes ...
    
    # NUEVAS señales
    pixelate_size_changed = pyqtSignal(int)
    numbering_reset_requested = pyqtSignal()
    eyedropper_used = pyqtSignal(tuple)  # Emits (color_hex, position)
    
    def __init__(self):
        # ... código existente ...
        
        # NUEVO: Estado de pixelado
        self.pixelate_block_size = PIXELATE_BLOCK_SIZE
        
        # NUEVO: Estado de numeración
        self.numbering_counter = 1
    
    def init_ui(self):
        # ... código existente de tool buttons y zoom ...
        
        # ================= Pixelate Controls (NUEVO) =================
        self.pixelate_controls = QWidget()
        pixelate_layout = QHBoxLayout(self.pixelate_controls)
        pixelate_layout.setContentsMargins(0, 0, 0, 0)
        pixelate_layout.setSpacing(5)
        
        pixelate_label = QLabel("Tamaño de bloque:")
        pixelate_label.setStyleSheet("font-size: 11px;")
        pixelate_layout.addWidget(pixelate_label)
        
        self.pixelate_size_slider = QSlider(Qt.Orientation.Horizontal)
        self.pixelate_size_slider.setRange(PIXELATE_MIN_BLOCK, PIXELATE_MAX_BLOCK)
        self.pixelate_size_slider.setValue(self.pixelate_block_size)
        self.pixelate_size_slider.setFixedWidth(150)
        self.pixelate_size_slider.valueChanged.connect(self._on_pixelate_size_changed)
        pixelate_layout.addWidget(self.pixelate_size_slider)
        
        self.pixelate_size_label = QLabel(f"{self.pixelate_block_size}px")
        self.pixelate_size_label.setFixedWidth(40)
        self.pixelate_size_label.setStyleSheet("font-size: 11px;")
        pixelate_layout.addWidget(self.pixelate_size_label)
        
        pixelate_layout.addStretch()
        self.pixelate_controls.hide()
        layout.addWidget(self.pixelate_controls)
        
        # ================= Numbering Controls (NUEVO) =================
        self.numbering_controls = QWidget()
        numbering_layout = QHBoxLayout(self.numbering_controls)
        numbering_layout.setContentsMargins(0, 0, 0, 0)
        numbering_layout.setSpacing(5)
        
        numbering_info = QLabel("Próximo número:")
        numbering_info.setStyleSheet("font-size: 11px;")
        numbering_layout.addWidget(numbering_info)
        
        self.numbering_label = QLabel("1")
        self.numbering_label.setStyleSheet("""
            font-size: 14px;
            font-weight: bold;
            color: #e74c3c;
            background-color: #ffeaa7;
            border-radius: 10px;
            padding: 2px 8px;
        """)
        self.numbering_label.setFixedWidth(35)
        self.numbering_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        numbering_layout.addWidget(self.numbering_label)
        
        numbering_layout.addSpacing(15)
        
        reset_btn = QPushButton("🔄 Reiniciar")
        reset_btn.setFixedHeight(30)
        reset_btn.setStyleSheet("""
            QPushButton {
                background-color: #e67e22;
                color: white;
                font-size: 11px;
                font-weight: bold;
                border-radius: 5px;
                padding: 0 10px;
            }
            QPushButton:hover {
                background-color: #d35400;
            }
        """)
        reset_btn.setToolTip("Reiniciar contador de numeración a 1")
        reset_btn.clicked.connect(self.numbering_reset_requested.emit)
        numbering_layout.addWidget(reset_btn)
        
        numbering_hint = QLabel("💡 Haz clic en la imagen para agregar números")
        numbering_hint.setStyleSheet("font-size: 10px; color: #7f8c8d; padding: 0 10px;")
        numbering_layout.addWidget(numbering_hint)
        
        numbering_layout.addStretch()
        self.numbering_controls.hide()
        layout.addWidget(self.numbering_controls)
        
        # ================= Eyedropper Controls (NUEVO) =================
        self.eyedropper_controls = QWidget()
        eyedropper_layout = QHBoxLayout(self.eyedropper_controls)
        eyedropper_layout.setContentsMargins(0, 0, 0, 0)
        eyedropper_layout.setSpacing(5)
        
        eyedropper_info = QLabel("💉 Haz clic en la imagen para seleccionar un color")
        eyedropper_info.setStyleSheet("font-size: 11px; color: #7f8c8d;")
        eyedropper_layout.addWidget(eyedropper_info)
        
        # Color preview
        self.eyedropper_preview = QLabel()
        self.eyedropper_preview.setFixedSize(30, 30)
        self.eyedropper_preview.setStyleSheet("""
            background-color: #ffffff;
            border: 2px solid #bdc3c7;
            border-radius: 5px;
        """)
        eyedropper_layout.addWidget(self.eyedropper_preview)
        
        self.eyedropper_color_label = QLabel("Ninguno")
        self.eyedropper_color_label.setStyleSheet("font-size: 11px; color: #7f8c8d;")
        eyedropper_layout.addWidget(self.eyedropper_color_label)
        
        eyedropper_layout.addStretch()
        self.eyedropper_controls.hide()
        layout.addWidget(self.eyedropper_controls)
    
    def select_tool(self, tool_name):
        """Select drawing tool"""
        self.current_tool = tool_name
        
        for name, btn in self.tool_buttons.items():
            btn.setChecked(name == tool_name)
        
        # Show/hide specific controls
        self.text_controls.setVisible(tool_name == "text")
        self.eraser_controls.setVisible(tool_name in ["eraser_brush", "eraser_lasso", "remove_bg"])
        self.ocr_controls.setVisible(tool_name == "ocr")
        self.lens_controls.setVisible(tool_name == "lens")
        self.pixelate_controls.setVisible(tool_name == "pixelate")
        self.numbering_controls.setVisible(tool_name == "numbering")
        self.eyedropper_controls.setVisible(tool_name == "eyedropper")
        self.general_controls.setVisible(
            tool_name not in ["text", "eraser_brush", "eraser_lasso", 
                            "remove_bg", "ocr", "lens", "pixelate", 
                            "numbering", "eyedropper"]
        )
        
        self.tool_changed.emit(tool_name)
    
    # ================= NUEVO: Pixelate Handlers =================
    
    def _on_pixelate_size_changed(self, value):
        self.pixelate_block_size = value
        self.pixelate_size_label.setText(f"{value}px")
        self.pixelate_size_changed.emit(value)
    
    # ================= NUEVO: Numbering Handlers =================
    
    def update_numbering_label(self, number):
        """Update the numbering display"""
        self.numbering_label.setText(str(number))
    
    def reset_numbering(self):
        """Reset numbering counter"""
        self.numbering_counter = 1
        self.numbering_label.setText("1")
    
    # ================= NUEVO: Eyedropper Handlers =================
    
    def update_eyedropper_preview(self, color_hex):
        """Update eyedropper color preview"""
        self.eyedropper_preview.setStyleSheet(f"""
            background-color: {color_hex};
            border: 2px solid #bdc3c7;
            border-radius: 5px;
        """)
        self.eyedropper_color_label.setText(color_hex)
    
    def _get_tool_tooltip(self, tool_name):
        tooltips = {
            "arrow": "Flecha",
            "rectangle": "Rectángulo",
            "blur": "Desenfocar",
            "highlighter": "Marcador",
            "text": "Texto",
            "eraser_brush": "Borrador pincel",
            "eraser_lasso": "Borrador lasso",
            "remove_bg": "Eliminar fondo",
            "ocr": "OCR",
            "lens": "Análisis Visual",
            "crop": "Recortar",
            "pixelate": "Pixelar (censurar)",
            "numbering": "Numeración de pasos",
            "eyedropper": "Selector de color",
        }
        return tooltips.get(tool_name, tool_name)
```

---

## 🖼️ 5. Crear nuevo archivo `ui/gallery_window.py`

```python
"""
Gallery Window
Displays screenshot history with thumbnails
"""

from PyQt6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QScrollArea, QGridLayout, QFileDialog, QMessageBox
)
from PyQt6.QtCore import Qt, pyqtSignal, QSize
from PyQt6.QtGui import QPixmap, QImage
import cv2
import os
from pathlib import Path
from config import SCREENSHOTS_DIR, GALLERY_THUMBNAIL_SIZE, GALLERY_MAX_ITEMS


class ThumbnailWidget(QWidget):
    """Single thumbnail item in the gallery"""
    
    clicked = pyqtSignal(str)  # Emits file path
    delete_requested = pyqtSignal(str)  # Emits file path
    
    def __init__(self, image_path, parent=None):
        super().__init__(parent)
        self.image_path = image_path
        self.setFixedSize(GALLERY_THUMBNAIL_SIZE[0] + 20, GALLERY_THUMBNAIL_SIZE[1] + 50)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.init_ui()
    
    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(5, 5, 5, 5)
        layout.setSpacing(5)
        
        # Thumbnail image
        self.thumb_label = QLabel()
        self.thumb_label.setFixedSize(GALLERY_THUMBNAIL_SIZE[0], GALLERY_THUMBNAIL_SIZE[1])
        self.thumb_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.thumb_label.setStyleSheet("""
            background-color: #2c3e50;
            border-radius: 5px;
        """)
        
        # Load thumbnail
        try:
            img = cv2.imread(self.image_path)
            if img is not None:
                img_rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
                h, w, ch = img_rgb.shape
                bytes_per_line = ch * w
                q_img = QImage(img_rgb.data, w, h, bytes_per_line, QImage.Format.Format_RGB888)
                pixmap = QPixmap.fromImage(q_img)
                scaled = pixmap.scaled(
                    GALLERY_THUMBNAIL_SIZE[0], GALLERY_THUMBNAIL_SIZE[1],
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation
                )
                self.thumb_label.setPixmap(scaled)
        except Exception:
            self.thumb_label.setText("⚠️ Error")
        
        layout.addWidget(self.thumb_label)
        
        # File name
        filename = os.path.basename(self.image_path)
        name_label = QLabel(filename)
        name_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        name_label.setStyleSheet("font-size: 9px; color: #7f8c8d;")
        name_label.setFixedHeight(15)
        layout.addWidget(name_label)
        
        # File size
        try:
            size_mb = os.path.getsize(self.image_path) / (1024 * 1024)
            size_label = QLabel(f"{size_mb:.1f} MB")
            size_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            size_label.setStyleSheet("font-size: 9px; color: #95a5a6;")
            size_label.setFixedHeight(15)
            layout.addWidget(size_label)
        except Exception:
            pass
    
    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.image_path)
    
    def contextMenuEvent(self, event):
        """Right-click context menu"""
        from PyQt6.QtWidgets import QMenu, QApplication
        
        menu = QMenu(self)
        
        open_action = menu.addAction("📂 Abrir en Editor")
        open_action.triggered.connect(lambda: self.clicked.emit(self.image_path))
        
        open_folder_action = menu.addAction("📁 Abrir Carpeta")
        open_folder_action.triggered.connect(self._open_folder)
        
        delete_action = menu.addAction("🗑 Eliminar")
        delete_action.triggered.connect(lambda: self.delete_requested.emit(self.image_path))
        
        menu.exec(event.globalPos())
    
    def _open_folder(self):
        """Open the folder containing this image"""
        folder = os.path.dirname(self.image_path)
        os.startfile(folder)  # Windows


class GalleryWindow(QMainWindow):
    """Gallery window showing screenshot history"""
    
    open_image_requested = pyqtSignal(str)  # Emits file path
    
    def __init__(self):
        super().__init__()
        self.setWindowTitle("QuickSnap - Galería de Capturas")
        self.resize(800, 600)
        self.init_ui()
        self.load_gallery()
    
    def init_ui(self):
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        
        main_layout = QVBoxLayout(central_widget)
        main_layout.setContentsMargins(15, 15, 15, 15)
        main_layout.setSpacing(10)
        
        # Header
        header_layout = QHBoxLayout()
        
        title = QLabel("🖼️ Galería de Capturas")
        title.setStyleSheet("font-size: 20px; font-weight: bold; color: #2c3e50;")
        header_layout.addWidget(title)
        
        header_layout.addStretch()
        
        # Stats label
        self.stats_label = QLabel("0 capturas")
        self.stats_label.setStyleSheet("font-size: 12px; color: #7f8c8d;")
        header_layout.addWidget(self.stats_label)
        
        header_layout.addSpacing(20)
        
        # Open folder button
        open_folder_btn = QPushButton("📁 Abrir Carpeta")
        open_folder_btn.setFixedHeight(35)
        open_folder_btn.setStyleSheet("""
            QPushButton {
                background-color: #3498db;
                color: white;
                font-size: 12px;
                font-weight: bold;
                border-radius: 5px;
                padding: 0 15px;
            }
            QPushButton:hover {
                background-color: #2980b9;
            }
        """)
        open_folder_btn.clicked.connect(self._open_screenshots_folder)
        header_layout.addWidget(open_folder_btn)
        
        # Refresh button
        refresh_btn = QPushButton("🔄 Actualizar")
        refresh_btn.setFixedHeight(35)
        refresh_btn.setStyleSheet("""
            QPushButton {
                background-color: #27ae60;
                color: white;
                font-size: 12px;
                font-weight: bold;
                border-radius: 5px;
                padding: 0 15px;
            }
            QPushButton:hover {
                background-color: #229954;
            }
        """)
        refresh_btn.clicked.connect(self.load_gallery)
        header_layout.addWidget(refresh_btn)
        
        main_layout.addLayout(header_layout)
        
        # Scroll area for thumbnails
        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setStyleSheet("""
            QScrollArea {
                border: none;
                background-color: #ecf0f1;
                border-radius: 5px;
            }
        """)
        
        self.gallery_widget = QWidget()
        self.gallery_layout = QGridLayout(self.gallery_widget)
        self.gallery_layout.setSpacing(10)
        self.gallery_layout.setContentsMargins(10, 10, 10, 10)
        
        scroll_area.setWidget(self.gallery_widget)
        main_layout.addWidget(scroll_area, stretch=1)
        
        # Placeholder for empty gallery
        self.empty_label = QLabel(
            "No hay capturas todavía.\n\n"
            "Presiona 'PrintScreen' para hacer tu primera captura."
        )
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setStyleSheet("font-size: 14px; color: #95a5a6; padding: 50px;")
        self.empty_label.hide()
        main_layout.addWidget(self.empty_label)
    
    def load_gallery(self):
        """Load screenshots from directory"""
        # Clear existing thumbnails
        while self.gallery_layout.count():
            item = self.gallery_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        
        # Get all screenshots
        screenshots = sorted(
            SCREENSHOTS_DIR.glob("quicksnap_*.png"),
            key=os.path.getmtime,
            reverse=True
        )[:GALLERY_MAX_ITEMS]
        
        if not screenshots:
            self.empty_label.show()
            self.stats_label.setText("0 capturas")
            return
        
        self.empty_label.hide()
        self.stats_label.setText(f"{len(screenshots)} capturas")
        
        # Calculate columns based on window width
        columns = max(2, (self.width() - 50) // (GALLERY_THUMBNAIL_SIZE[0] + 30))
        
        # Add thumbnails
        for i, path in enumerate(screenshots):
            row = i // columns
            col = i % columns
            
            thumb = ThumbnailWidget(str(path))
            thumb.clicked.connect(self._on_thumbnail_clicked)
            thumb.delete_requested.connect(self._on_delete_requested)
            
            self.gallery_layout.addWidget(thumb, row, col)
    
    def _on_thumbnail_clicked(self, path):
        """Handle thumbnail click"""
        self.open_image_requested.emit(path)
        self.close()
    
    def _on_delete_requested(self, path):
        """Handle delete request"""
        reply = QMessageBox.question(
            self, "Eliminar Captura",
            f"¿Eliminar {os.path.basename(path)}?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )
        
        if reply == QMessageBox.StandardButton.Yes:
            try:
                os.remove(path)
                self.load_gallery()  # Refresh
            except Exception as e:
                QMessageBox.warning(self, "Error", f"No se pudo eliminar: {e}")
    
    def _open_screenshots_folder(self):
        """Open screenshots folder in file explorer"""
        os.startfile(str(SCREENSHOTS_DIR))
    
    def resizeEvent(self, event):
        """Reload gallery on resize to adjust columns"""
        super().resizeEvent(event)
        self.load_gallery()
```

---

## 🖌️ 6. Actualizar `ui/editor_window.py`

Integramos las nuevas herramientas:

```python
# Agregar imports:
from core.commands import PixelateCommand, NumberMarkerCommand
from config import PIXELATE_BLOCK_SIZE, NUMBERING_RADIUS

# En __init__:
class EditorWindow(QMainWindow):
    def __init__(self, image):
        # ... código existente ...
        
        # NUEVO: Estado de eyedropper
        self.eyedropper_active = False
    
    def init_ui(self):
        # ... código existente ...
        
        # Conectar nuevas señales del toolbar
        self.toolbar.pixelate_size_changed.connect(self.on_pixelate_size_changed)
        self.toolbar.numbering_reset_requested.connect(self.on_numbering_reset)
    
    # ================= Reemplazar on_canvas_mouse_press =================
    
    def on_canvas_mouse_press(self, coords, button):
        """Handle mouse press on canvas"""
        if self.current_tool == "text":
            self.pending_text_position = coords
            self._show_text_dialog()
        elif self.current_tool == "eraser_brush":
            self.drawing = True
            self.brush_points = [coords]
        elif self.current_tool == "eraser_lasso":
            self.drawing = True
            self.lasso_points = [coords]
        elif self.current_tool == "crop":
            self.crop_active = True
            self.crop_start = coords
            self.crop_end = coords
        elif self.current_tool == "ocr":
            self.ocr_selecting = True
            self.ocr_selection_start = coords
            self.ocr_selection_end = coords
        elif self.current_tool == "lens":
            self.lens_selecting = True
            self.lens_selection_start = coords
            self.lens_selection_end = coords
        # NUEVO: Eyedropper
        elif self.current_tool == "eyedropper":
            self._pick_color_at(coords)
        # NUEVO: Numbering
        elif self.current_tool == "numbering":
            self._add_number_at(coords)
        else:
            self.drawing = True
            self.last_point = coords
    
    # ================= Reemplazar on_canvas_mouse_release =================
    
    def on_canvas_mouse_release(self, coords, button):
        """Handle mouse release on canvas"""
        if self.current_tool == "crop" and self.crop_active:
            self.crop_end = coords
            self._apply_crop()
            return
        
        if self.ocr_selecting:
            self.ocr_selecting = False
            self.ocr_selection_end = coords
            self._run_ocr_on_region()
            self.update_canvas()
            return
        
        if self.lens_selecting:
            self.lens_selecting = False
            self.lens_selection_end = coords
            self._run_lens_on_region()
            self.update_canvas()
            return
        
        if self.drawing:
            if self.current_tool == "eraser_brush":
                self.brush_points.append(coords)
                if len(self.brush_points) >= 2:
                    cmd = RegionEditCommand(
                        tool="eraser_brush",
                        params={"points": self.brush_points.copy()},
                        editor=self.editor
                    )
                    self.editor.current_image = self.history.execute_command(
                        cmd, self.editor.current_image
                    )
                    self.update_canvas()
                self.brush_points = []
                self.drawing = False
                
            elif self.current_tool == "eraser_lasso":
                self.lasso_points.append(coords)
                if len(self.lasso_points) >= 3:
                    cmd = RegionEditCommand(
                        tool="eraser_lasso",
                        params={"points": self.lasso_points.copy()},
                        editor=self.editor
                    )
                    self.editor.current_image = self.history.execute_command(
                        cmd, self.editor.current_image
                    )
                    self.update_canvas()
                self.lasso_points = []
                self.drawing = False
                
            elif self.last_point:
                tool_params = {"start": self.last_point, "end": coords}
                
                if self.current_tool in ["arrow", "rectangle", "highlighter"]:
                    cmd = DrawCommand(
                        tool=self.current_tool,
                        params=tool_params,
                        editor=self.editor
                    )
                    self.editor.current_image = self.history.execute_command(
                        cmd, self.editor.current_image
                    )
                elif self.current_tool == "blur":
                    cmd = RegionEditCommand(
                        tool="blur",
                        params=tool_params,
                        editor=self.editor
                    )
                    self.editor.current_image = self.history.execute_command(
                        cmd, self.editor.current_image
                    )
                # NUEVO: Pixelate
                elif self.current_tool == "pixelate":
                    cmd = PixelateCommand(
                        params=tool_params,
                        editor=self.editor
                    )
                    self.editor.current_image = self.history.execute_command(
                        cmd, self.editor.current_image
                    )
                    ToastNotification.show_success(self, "▦ Área pixelada")
                
                self.drawing = False
                self.last_point = None
                self.update_canvas()
    
    # ================= NUEVO: Eyedropper =================
    
    def _pick_color_at(self, coords):
        """Pick color from image at given coordinates"""
        x, y = coords
        
        # Check bounds
        img_h, img_w = self.editor.current_image.shape[:2]
        if x < 0 or x >= img_w or y < 0 or y >= img_h:
            return
        
        # Get pixel color (BGR format)
        pixel = self.editor.current_image[y, x]
        b, g, r = int(pixel[0]), int(pixel[1]), int(pixel[2])
        
        # Convert to hex
        color_hex = f"#{r:02x}{g:02x}{b:02x}"
        
        # Update editor color
        self.editor.color = color_hex
        self.current_color = color_hex
        
        # Update toolbar preview
        self.toolbar.update_eyedropper_preview(color_hex)
        
        # Show toast
        ToastNotification.show_info(
            self, f"💉 Color seleccionado: {color_hex} (RGB: {r},{g},{b})"
        )
    
    # ================= NUEVO: Numbering =================
    
    def _add_number_at(self, coords):
        """Add number marker at given position"""
        number = self.editor.get_next_number()
        
        cmd = NumberMarkerCommand(
            position=coords,
            number=number,
            editor=self.editor
        )
        self.editor.current_image = self.history.execute_command(
            cmd, self.editor.current_image
        )
        self.update_canvas()
        
        # Update toolbar label
        self.toolbar.update_numbering_label(self.editor.get_next_number())
        
        # Show toast
        ToastNotification.show_success(self, f"🔢 Número {number} agregado")
    
    def on_numbering_reset(self):
        """Reset numbering counter"""
        self.editor.reset_numbering()
        self.toolbar.reset_numbering()
        ToastNotification.show_info(self, "🔢 Contador reiniciado a 1")
    
    # ================= NUEVO: Pixelate =================
    
    def on_pixelate_size_changed(self, size):
        """Handle pixelate block size change"""
        self.editor.pixelate_block_size = size
    
    # ================= Actualizar on_tool_changed =================
    
    def on_tool_changed(self, tool_name):
        self.current_tool = tool_name
        
        if tool_name == "text":
            self.canvas.set_tool_cursor("ibeam")
        elif tool_name == "eyedropper":
            self.canvas.set_tool_cursor("cross")  # Could use custom cursor
        elif tool_name == "numbering":
            self.canvas.set_tool_cursor("cross")
        else:
            self.canvas.set_tool_cursor("cross")
```

---

## 🏠 7. Actualizar `ui/app_window.py`

Agregamos botón para la galería:

```python
# Agregar señal:
class AppWindow(QMainWindow):
    capture_requested = pyqtSignal()
    edit_last_requested = pyqtSignal()
    gallery_requested = pyqtSignal()  # NUEVO
    
    def init_ui(self):
        # ... código existente ...
        
        # En la sección de acciones, agregar botón de galería:
        actions_group = QGroupBox("Acciones Rápidas")
        actions_layout = QHBoxLayout(actions_group)
        
        capture_btn = QPushButton("📸 Capturar Ahora")
        capture_btn.setFixedHeight(50)
        capture_btn.setStyleSheet("""
            QPushButton { background-color: #27ae60; color: white; font-size: 14px;
                         font-weight: bold; border-radius: 5px; }
            QPushButton:hover { background-color: #229954; }
        """)
        capture_btn.clicked.connect(self.capture_requested.emit)
        actions_layout.addWidget(capture_btn)
        
        edit_btn = QPushButton("🖼 Editar Última Captura")
        edit_btn.setFixedHeight(50)
        edit_btn.setStyleSheet("""
            QPushButton { background-color: #3498db; color: white; font-size: 14px;
                         font-weight: bold; border-radius: 5px; }
            QPushButton:hover { background-color: #2980b9; }
        """)
        edit_btn.clicked.connect(self.edit_last_requested.emit)
        actions_layout.addWidget(edit_btn)
        
        # NUEVO: Botón de Galería
        gallery_btn = QPushButton("🖼️ Galería")
        gallery_btn.setFixedHeight(50)
        gallery_btn.setStyleSheet("""
            QPushButton { background-color: #9b59b6; color: white; font-size: 14px;
                         font-weight: bold; border-radius: 5px; }
            QPushButton:hover { background-color: #8e44ad; }
        """)
        gallery_btn.clicked.connect(self.gallery_requested.emit)
        actions_layout.addWidget(gallery_btn)
        
        main_layout.addWidget(actions_group)
        
        # ... resto del código ...
```

---

## 🔗 8. Actualizar `main.py`

Conectar la galería:

```python
# Agregar import:
from ui.gallery_window import GalleryWindow

# En la clase QuickSnapApp:
class QuickSnapApp:
    def __init__(self):
        # ... código existente ...
        self.gallery_window = None
    
    def show_app_window(self):
        if self.app_window is None:
            self.app_window = AppWindow()
            self.app_window.capture_requested.connect(self.start_capture)
            self.app_window.edit_last_requested.connect(self.edit_last_screenshot)
            # NUEVO
            self.app_window.gallery_requested.connect(self.show_gallery)
        
        self.app_window.show()
        self.app_window.activateWindow()
        self.app_window.raise_()
    
    # NUEVO: Método para mostrar galería
    def show_gallery(self):
        """Show screenshot gallery"""
        self.gallery_window = GalleryWindow()
        self.gallery_window.open_image_requested.connect(self.open_image_from_gallery)
        self.gallery_window.show()
    
    # NUEVO: Abrir imagen desde galería
    def open_image_from_gallery(self, path):
        """Open image from gallery in editor"""
        img = cv2.imread(path)
        if img is not None:
            self.open_editor(img)
        else:
            from PyQt6.QtWidgets import QMessageBox
            QMessageBox.warning(
                self.app_window,
                "QuickSnap",
                "No se pudo cargar la imagen."
            )
```

---

## 🎯 Resumen de las 4 mejoras implementadas

### 1. ✳️ Pixelado (`▦`)
| Característica | Descripción |
|---------------|-------------|
| Slider de tamaño | 4-50 pixels por bloque |
| Vista previa | Muestra el área mientras arrastras |
| Undo/Redo | Integrado con Command Pattern |
| Toast | "▦ Área pixelada" |
| Uso | Arrastra sobre el área a censurar |

### 2. 🔢 Numeración de pasos (`🔢`)
| Característica | Descripción |
|---------------|-------------|
| Auto-incremento | Cada clic agrega el siguiente número |
| Indicador | Muestra el próximo número en la toolbar |
| Botón reset | Reinicia el contador a 1 |
| Círculo rojo | Con borde y número centrado |
| Undo/Redo | Cada número se puede deshacer |
| Uso | Haz clic donde quieras poner el número |

### 3. 💉 Eyedropper (`💉`)
| Característica | Descripción |
|---------------|-------------|
| Click para obtener | Un clic en la imagen obtiene el color |
| Preview | Muestra el color en la toolbar |
| Hex + RGB | Muestra ambos formatos |
| Actualiza color | Cambia el color activo del editor |
| Toast | "💉 Color seleccionado: #FF0000" |
| Uso | Haz clic en cualquier pixel de la imagen |

### 4. 🖼️ Galería de Capturas
| Característica | Descripción |
|---------------|-------------|
| Miniaturas | Vista previa de todas las capturas |
| Clic para abrir | Abre la imagen en el editor |
| Clic derecho | Menú contextual (abrir, eliminar, carpeta) |
| Estadísticas | Muestra cantidad y tamaño |
| Actualizar | Botón para refrescar la lista |
| Abrir carpeta | Acceso directo al explorador |
| Acceso | Desde la ventana principal |

---

## 🧪 Cómo probar

1. Ejecuta `python main.py`
2. Captura una pantalla
3. Prueba cada herramienta:

**Pixelado:**
- Selecciona `▦`
- Ajusta el tamaño del bloque con el slider
- Arrastra sobre un área con texto sensible
- Verifica que se puede deshacer con `Ctrl+Z`

**Numeración:**
- Selecciona `🔢`
- Haz clic en varios puntos de la imagen
- Observa que los números se incrementan (1, 2, 3...)
- Presiona "Reiniciar" y verifica que vuelve a 1
- Deshaz con `Ctrl+Z`

**Eyedropper:**
- Selecciona `💉`
- Haz clic en un área de color de la imagen
- Verifica que el color se actualiza en la toolbar
- Cambia a otra herramienta y dibuja con ese color

**Galería:**
- Cierra el editor
- En la ventana principal, haz clic en "🖼️ Galería"
- Verifica que aparecen las miniaturas
- Haz clic en una para abrirla en el editor
- Haz clic derecho para ver el menú contextual

---

## 📊 Estado actual del proyecto

| Feature | Estado |
|---------|--------|
| Captura de pantalla | ✅ |
| Editor básico (flechas, rect, blur, highlighter) | ✅ |
| Texto con fuentes | ✅ |
| Borrador inteligente (pincel, lasso, fondo) | ✅ |
| OCR con PaddleOCR | ✅ |
| Traducción en tiempo real | ✅ |
| Análisis visual (Lens) | ✅ |
| Zoom + Pan + Crop | ✅ |
| Command Pattern (memoria optimizada) | ✅ |
| Loading Overlay + Toasts | ✅ |
| **Pixelado** | ✅ NUEVO |
| **Numeración de pasos** | ✅ NUEVO |
| **Eyedropper** | ✅ NUEVO |
| **Galería de capturas** | ✅ NUEVO |

---

**¿Hacemos el testing exhaustivo de todas las fases o continuamos con más mejoras?**