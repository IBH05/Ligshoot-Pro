"""Biblioteca de capturas: miniaturas, búsqueda y acciones."""

import threading
from collections import OrderedDict
from datetime import datetime

from PyQt6.QtCore import (
    QFile, QFileSystemWatcher, QItemSelectionModel, QMimeData, QProcess, QSize,
    Qt, QTimer, QUrl, pyqtSignal,
)
from PyQt6.QtGui import (
    QDesktopServices, QGuiApplication, QIcon, QImageReader, QKeySequence,
    QPixmap, QShortcut,
)
from PyQt6.QtWidgets import (
    QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu,
    QPushButton, QVBoxLayout, QWidget,
)

from core import library
from ui.pin_window import PinWindow
from ui.toast import toast

THUMB = QSize(200, 126)
CACHE_LIMIT = 600


def thumbnail(path, size=THUMB):
    """QImage reducida; se puede llamar fuera del hilo de la interfaz."""
    reader = QImageReader(str(path))
    reader.setAutoTransform(True)
    original = reader.size()
    if original.isValid():
        target = original.scaled(size, Qt.AspectRatioMode.KeepAspectRatio)
        if target.width() < original.width():
            reader.setScaledSize(target)
    return reader.read()


class ThumbnailList(QListWidget):
    """Lista en mosaico: miniaturas en segundo plano y arrastre a otras apps."""

    _loaded = pyqtSignal(int, str, float, object)

    def __init__(self):
        super().__init__()
        self.setViewMode(QListWidget.ViewMode.IconMode)
        self.setIconSize(THUMB)
        self.setGridSize(QSize(THUMB.width() + 22, THUMB.height() + 52))
        self.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.setMovement(QListWidget.Movement.Static)
        self.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        self.setDragEnabled(True)
        self.setDragDropMode(QListWidget.DragDropMode.DragOnly)
        self.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self._cache = OrderedDict()     # (ruta, fecha) -> QIcon
        self._items = {}
        self._generation = 0
        self._loaded.connect(self._set_icon)

    def set_paths(self, paths):
        """Rellena la lista conservando la selección y el desplazamiento."""
        selected = set(self.paths())
        current = self.currentItem()
        current = current.data(Qt.ItemDataRole.UserRole) if current else None
        scroll = self.verticalScrollBar().value()
        self.clear()
        pending = []
        for path in paths:
            try:
                stat = path.stat()
            except OSError:
                continue
            when = datetime.fromtimestamp(stat.st_mtime)
            item = QListWidgetItem(when.strftime("%d/%m/%Y  %H:%M"))
            item.setData(Qt.ItemDataRole.UserRole, str(path))
            item.setToolTip(f"{path.name}\n{stat.st_size / 1024:,.0f} KB")
            item.setTextAlignment(Qt.AlignmentFlag.AlignHCenter)
            self.addItem(item)
            if str(path) == current:
                self.setCurrentItem(item, QItemSelectionModel.SelectionFlag.NoUpdate)
            item.setSelected(str(path) in selected)
            self._items[str(path)] = item
            key = (str(path), stat.st_mtime)
            if key in self._cache:
                self._cache.move_to_end(key)
                item.setIcon(self._cache[key])
            else:
                pending.append(key)
        self.doItemsLayout()
        self.verticalScrollBar().setValue(scroll)
        if pending:
            threading.Thread(target=self._load, args=(self._generation, pending),
                             daemon=True).start()

    def _load(self, generation, pending):
        for path, modified in pending:
            if generation != self._generation:
                return              # la lista cambió: este trabajo sobra
            image = thumbnail(path)
            try:
                self._loaded.emit(generation, path, modified, image)
            except RuntimeError:    # la ventana ya no existe
                return

    def _set_icon(self, generation, path, modified, image):
        if generation != self._generation or path not in self._items:
            return
        icon = QIcon(QPixmap.fromImage(image))
        self._items[path].setIcon(icon)
        self._cache[(path, modified)] = icon
        if len(self._cache) > CACHE_LIMIT:
            self._cache.popitem(last=False)

    def clear(self):
        self._generation += 1       # descarta las miniaturas en camino
        self._items = {}
        super().clear()

    def paths(self):
        return [i.data(Qt.ItemDataRole.UserRole) for i in self.selectedItems()]

    def mimeData(self, items):  # noqa: N802
        data = QMimeData()
        data.setUrls([QUrl.fromLocalFile(i.data(Qt.ItemDataRole.UserRole))
                      for i in items])
        return data


class LibraryPage(QWidget):
    open_requested = pyqtSignal(str)

    def __init__(self, settings):
        super().__init__()
        self.settings = settings
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 20)
        layout.setSpacing(12)

        header = QHBoxLayout()
        title = QLabel("Biblioteca")
        title.setObjectName("title")
        header.addWidget(title)
        header.addStretch()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Buscar por nombre o fecha (DD/MM/AAAA)")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedWidth(280)
        header.addWidget(self.search)
        folder = QPushButton("Abrir carpeta")
        folder.clicked.connect(lambda _=False: QDesktopServices.openUrl(
            QUrl.fromLocalFile(str(settings.save_dir))))
        header.addWidget(folder)
        layout.addLayout(header)

        self.summary = QLabel()
        self.summary.setObjectName("muted")
        layout.addWidget(self.summary)
        self.list = ThumbnailList()
        layout.addWidget(self.list, 1)

        self.list.itemActivated.connect(
            lambda item: self.open_requested.emit(item.data(Qt.ItemDataRole.UserRole)))
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._menu)
        self.search.textChanged.connect(lambda _: self.refresh())
        for sequence, slot in (("Del", self.trash_selected),
                               ("Ctrl+C", self.copy_selected),
                               ("F5", self.refresh)):
            shortcut = QShortcut(QKeySequence(sequence), self.list)
            shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)
            shortcut.activated.connect(slot)

        self._watcher = QFileSystemWatcher(self)
        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.timeout.connect(self.refresh)
        self._watcher.directoryChanged.connect(
            lambda _: self._debounce.start(400))

    def refresh(self):
        folder = self.settings.save_dir
        watched = self._watcher.directories()
        if watched:
            self._watcher.removePaths(watched)
        self._watcher.addPath(str(folder))
        paths = library.list_images(folder, self.search.text())
        self.list.set_paths(paths)
        if paths:
            self.summary.setText(
                f"{len(paths)} capturas · doble clic para editar · "
                "Supr envía a la papelera")
        elif self.search.text():
            self.summary.setText("Ninguna captura coincide con la búsqueda.")
        else:
            self.summary.setText("Todavía no hay capturas.")

    def copy_selected(self):
        paths = self.list.paths()
        if not paths:
            return
        data = QMimeData()
        data.setUrls([QUrl.fromLocalFile(p) for p in paths])
        if len(paths) == 1:
            data.setImageData(QPixmap(paths[0]).toImage())
        QGuiApplication.clipboard().setMimeData(data)
        toast(self.window(), "Copiado al portapapeles")

    def trash_selected(self):
        paths = self.list.paths()
        if not paths:
            return
        failed = [p for p in paths if not QFile.moveToTrash(p)[0]]
        self.refresh()
        if failed:
            toast(self.window(), f"No se pudieron eliminar {len(failed)}", error=True)
        else:
            toast(self.window(), f"{len(paths)} enviadas a la papelera de reciclaje")

    def _menu(self, position):
        paths = self.list.paths()
        if not paths:
            return
        menu = QMenu(self)
        if len(paths) == 1:
            path = paths[0]
            menu.addAction("Editar", lambda: self.open_requested.emit(path))
            menu.addAction("Fijar en pantalla", lambda: self._pin(path))
            menu.addAction("Mostrar en el Explorador",
                           lambda: self._reveal(path))
        menu.addAction("Copiar", self.copy_selected)
        menu.addSeparator()
        menu.addAction("Enviar a la papelera", self.trash_selected)
        menu.exec(self.list.viewport().mapToGlobal(position))

    def _pin(self, path):
        image = library.read_image(path)
        if image is not None:
            PinWindow(image).show()

    def _reveal(self, path):
        process = QProcess()
        process.setProgram("explorer.exe")
        process.setNativeArguments(f'/select,"{path.replace("/", chr(92))}"')
        process.startDetached()
