"""Página de ajustes."""

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel,
    QLineEdit, QPushButton, QVBoxLayout, QWidget,
)

from config import APP_NAME, APP_VERSION, HOTKEYS
from core import ocr_engine
from utils import win32


class SettingsPage(QWidget):
    changed = pyqtSignal(str)

    def __init__(self, settings):
        super().__init__()
        self.settings = settings
        outer = QVBoxLayout(self)
        outer.setContentsMargins(28, 24, 28, 20)
        title = QLabel("Ajustes")
        title.setObjectName("title")
        outer.addWidget(title)
        outer.addSpacing(10)

        form = QFormLayout()
        form.setVerticalSpacing(14)
        form.setHorizontalSpacing(24)
        form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.FieldsStayAtSizeHint)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)

        form.addRow("Tema", self._combo("theme", [
            ("system", "Igual que Windows"), ("dark", "Oscuro"),
            ("light", "Claro")]))
        form.addRow("Atajo de captura", self._combo(
            "hotkey", [(key, value[0]) for key, value in HOTKEYS.items()]))
        self.hotkey_warning = QLabel()
        self.hotkey_warning.setObjectName("muted")
        self.hotkey_warning.setWordWrap(True)
        self.hotkey_warning.setMaximumWidth(420)
        form.addRow("", self.hotkey_warning)
        form.addRow("Al capturar", self._combo("after_capture", [
            ("editor", "Abrir el editor"),
            ("clipboard", "Copiar al portapapeles sin abrir"),
            ("save", "Solo guardar")]))
        form.addRow("", self._check(
            "copy_on_capture", "Copiar también al portapapeles al abrir el editor"))
        form.addRow("Temporizador", self._combo("capture_delay", [
            (0, "Sin retardo"), (3, "3 segundos"), (5, "5 segundos"),
            (10, "10 segundos")]))

        folder_row = QHBoxLayout()
        self.folder = QLineEdit(str(settings.save_dir))
        self.folder.setReadOnly(True)
        self.folder.setFixedWidth(320)
        choose = QPushButton("Cambiar…")
        choose.clicked.connect(lambda _=False: self._choose_folder())
        folder_row.addWidget(self.folder)
        folder_row.addWidget(choose)
        form.addRow("Carpeta de capturas", folder_row)

        form.addRow("Idioma del OCR", self._combo(
            "ocr_language",
            [("", "Automático (idiomas de Windows)")] + ocr_engine.languages()))

        self.startup = QCheckBox("Iniciar con Windows (en la bandeja)")
        self.startup.setChecked(win32.starts_with_windows())
        self.startup.setEnabled(win32.IS_WINDOWS)
        self.startup.toggled.connect(self._set_startup)
        form.addRow("Sistema", self.startup)
        form.addRow("", self._check(
            "close_to_tray", "Al cerrar la ventana, seguir en la bandeja"))
        outer.addLayout(form)
        outer.addStretch()

        about = QLabel(
            f"{APP_NAME} {APP_VERSION} · Las capturas se quedan en este equipo; "
            "solo la traducción y las búsquedas web usan internet.")
        about.setObjectName("muted")
        about.setWordWrap(True)
        outer.addWidget(about)

    def _combo(self, key, options):
        combo = QComboBox()
        combo.setMinimumWidth(320)
        for value, label in options:
            combo.addItem(label, value)
        combo.setCurrentIndex(max(0, combo.findData(self.settings.get(key))))

        def apply(_index):
            self.settings.set(key, combo.currentData())
            self.changed.emit(key)

        combo.currentIndexChanged.connect(apply)
        return combo

    def _check(self, key, label):
        check = QCheckBox(label)
        check.setChecked(self.settings.get(key))

        def apply(on):
            self.settings.set(key, on)
            self.changed.emit(key)

        check.toggled.connect(apply)
        return check

    def _choose_folder(self):
        path = QFileDialog.getExistingDirectory(
            self, "Carpeta de capturas", str(self.settings.save_dir))
        if path:
            self.settings.set("save_dir", path)
            self.folder.setText(path)
            self.changed.emit("save_dir")

    def _set_startup(self, enabled):
        try:
            win32.set_start_with_windows(enabled)
        except OSError:
            self.startup.blockSignals(True)
            self.startup.setChecked(not enabled)
            self.startup.blockSignals(False)
