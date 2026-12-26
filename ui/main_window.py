"""Ventana principal: Inicio, Biblioteca y Ajustes."""

from PyQt6.QtCore import QSize, Qt, pyqtSignal
from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QButtonGroup, QFileDialog, QFrame, QHBoxLayout, QLabel,
    QMainWindow, QPushButton, QStackedWidget, QToolButton, QVBoxLayout, QWidget,
)

from config import APP_NAME, IMAGE_EXTENSIONS
from core import hotkeys, library
from ui import icons
from ui.library_page import LibraryPage, ThumbnailList
from ui.settings_page import SettingsPage
from ui.theme import theme

NAV = [("home", "home", "Inicio"), ("library", "library", "Biblioteca"),
       ("settings", "settings", "Ajustes")]
ACTIONS = [
    ("region", "camera", "Región o ventana", "Arrastra o haz clic en una ventana"),
    ("screen", "screen", "Pantalla completa", "El monitor donde está el cursor"),
    ("delay", "timer", "Con temporizador", "Para menús y ventanas emergentes"),
]


class ActionCard(QPushButton):
    def __init__(self, icon_name, title, subtitle):
        super().__init__()
        self.icon_name = icon_name
        self.setMinimumHeight(118)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(title)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        self.glyph = QLabel()
        layout.addWidget(self.glyph)
        layout.addStretch()
        name = QLabel(title)
        name.setObjectName("heading")
        layout.addWidget(name)
        detail = QLabel(subtitle)
        detail.setObjectName("muted")
        detail.setWordWrap(True)
        layout.addWidget(detail)
        for label in (self.glyph, name, detail):
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.refresh_icon()

    def refresh_icon(self):
        self.glyph.setPixmap(icons.pixmap(
            self.icon_name, theme.color("accent").name(), 28))


class MainWindow(QMainWindow):
    capture_requested = pyqtSignal(str)
    open_path_requested = pyqtSignal(str)
    paste_requested = pyqtSignal()
    setting_changed = pyqtSignal(str)

    def __init__(self, settings):
        super().__init__()
        self.settings = settings
        self.setWindowTitle(APP_NAME)
        self.setMinimumSize(900, 600)
        self.resize(1040, 680)
        self.setAcceptDrops(True)

        central = QWidget()
        self.setCentralWidget(central)
        layout = QHBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._build_nav())

        self.pages = QStackedWidget()
        self.library_page = LibraryPage(settings)
        self.settings_page = SettingsPage(settings)
        self.pages.addWidget(self._build_home())
        self.pages.addWidget(self.library_page)
        self.pages.addWidget(self.settings_page)
        layout.addWidget(self.pages, 1)

        self.library_page.open_requested.connect(self.open_path_requested)
        self.settings_page.changed.connect(self._setting_changed)
        theme.changed.connect(self._refresh_theme)
        paste = QShortcut(QKeySequence.StandardKey.Paste, self)
        paste.activated.connect(self.paste_requested)
        opening = QShortcut(QKeySequence.StandardKey.Open, self)
        opening.activated.connect(self.open_file)
        self.show_page("home")

    def _build_nav(self):
        rail = QFrame()
        rail.setObjectName("rail")
        rail.setFixedWidth(184)
        layout = QVBoxLayout(rail)
        layout.setContentsMargins(12, 18, 12, 14)
        brand = QHBoxLayout()
        logo = QLabel()
        logo.setPixmap(icons.app_icon().pixmap(28, 28))
        brand.addWidget(logo)
        name = QLabel(APP_NAME)
        name.setObjectName("heading")
        brand.addWidget(name)
        brand.addStretch()
        layout.addLayout(brand)
        layout.addSpacing(18)

        group = QButtonGroup(self)
        self.nav = {}
        for key, icon_name, label in NAV:
            button = QToolButton()
            button.setObjectName("nav")
            button.setText("  " + label)
            button.setIcon(icons.icon(icon_name))
            button.setIconSize(QSize(18, 18))
            button.setProperty("iconName", icon_name)
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            button.setCheckable(True)
            button.setFixedWidth(160)
            button.clicked.connect(lambda _=False, k=key: self.show_page(k))
            group.addButton(button)
            self.nav[key] = button
            layout.addWidget(button)
        layout.addStretch()
        return rail

    def _build_home(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(28, 24, 28, 20)
        layout.setSpacing(12)
        title = QLabel("¿Qué quieres capturar?")
        title.setObjectName("title")
        layout.addWidget(title)
        self.hotkey_label = QLabel()
        self.hotkey_label.setObjectName("muted")
        self.hotkey_label.setWordWrap(True)
        layout.addWidget(self.hotkey_label)

        cards = QHBoxLayout()
        cards.setSpacing(12)
        self.cards = []
        for mode, icon_name, name, subtitle in ACTIONS:
            card = ActionCard(icon_name, name, subtitle)
            card.clicked.connect(lambda _=False, m=mode: self.capture_requested.emit(m))
            cards.addWidget(card)
            self.cards.append(card)
        layout.addLayout(cards)

        row = QHBoxLayout()
        heading = QLabel("Recientes")
        heading.setObjectName("heading")
        row.addWidget(heading)
        row.addStretch()
        open_button = QPushButton("Abrir imagen…")
        open_button.clicked.connect(lambda _=False: self.open_file())
        paste_button = QPushButton("Pegar del portapapeles")
        paste_button.clicked.connect(lambda _=False: self.paste_requested.emit())
        row.addWidget(open_button)
        row.addWidget(paste_button)
        layout.addSpacing(8)
        layout.addLayout(row)

        self.recent = ThumbnailList()
        self.recent.itemActivated.connect(lambda item: self.open_path_requested.emit(
            item.data(Qt.ItemDataRole.UserRole)))
        layout.addWidget(self.recent, 1)
        self.empty_label = QLabel("Tus capturas aparecerán aquí.")
        self.empty_label.setObjectName("muted")
        layout.addWidget(self.empty_label)
        return page

    def show_page(self, key):
        self.nav[key].setChecked(True)
        self.pages.setCurrentIndex([n[0] for n in NAV].index(key))
        self.refresh()

    def refresh(self):
        index = self.pages.currentIndex()
        if index == 0:
            paths = library.list_images(self.settings.save_dir)[:8]
            self.recent.set_paths(paths)
            self.empty_label.setVisible(not paths)
        elif index == 1:
            self.library_page.refresh()

    def set_hotkey_status(self, failed):
        """`failed`: atajos que Windows no dejó registrar."""
        warning = "" if not failed else (
            f"No se pudo activar «{', '.join(failed)}»: otro programa lo está "
            "usando. Elige otro atajo en Ajustes.")
        self.settings_page.hotkey_warning.setText(warning)
        self.settings_page.hotkey_warning.setVisible(bool(warning))
        value = self.settings.get("hotkey")
        ready = (f"Pulsa {hotkeys.label(value)} desde cualquier programa."
                 if hotkeys.parse(value) else
                 "Sin atajo de captura: puedes asignarlo en Ajustes.")
        self.hotkey_label.setText(warning or ready)

    def _setting_changed(self, key):
        if key == "save_dir":
            self.refresh()
        self.setting_changed.emit(key)

    def _refresh_theme(self):
        for button in self.nav.values():
            button.setIcon(icons.icon(button.property("iconName")))
        for card in self.cards:
            card.refresh_icon()

    def open_file(self):
        patterns = " ".join(f"*{ext}" for ext in IMAGE_EXTENSIONS)
        path, _ = QFileDialog.getOpenFileName(
            self, "Abrir imagen", str(self.settings.save_dir),
            f"Imágenes ({patterns})")
        if path:
            self.open_path_requested.emit(path)

    def dragEnterEvent(self, event):  # noqa: N802
        if event.source() is None and event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):  # noqa: N802
        for url in event.mimeData().urls():
            path = url.toLocalFile()
            if path.lower().endswith(IMAGE_EXTENSIONS):
                self.open_path_requested.emit(path)

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        self.refresh()

    def closeEvent(self, event):  # noqa: N802
        event.ignore()
        self.hide()
        if not self.settings.get("close_to_tray"):
            self.setting_changed.emit("quit")
