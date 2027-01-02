"""Página de ajustes."""

from PyQt6.QtCore import QTimer, QUrl, Qt, pyqtSignal
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel,
    QFrame, QLineEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

from config import APP_NAME, APP_VERSION, TRANSLATION_LANGUAGES
from core import hotkeys, language, ocr_engine, offline_translation
from core.settings import data_dir
from ui import tasks
from ui.hotkey_button import HotkeyButton
from utils import win32


HOTKEY_FIELDS = [
    ("hotkey", "Atajo: región o ventana"),
    ("hotkey_screen", "Atajo: pantalla completa"),
    ("hotkey_repeat", "Atajo: repetir región"),
]


class SettingsPage(QWidget):
    changed = pyqtSignal(str)
    recording_hotkey = pyqtSignal(bool)

    def __init__(self, settings):
        super().__init__()
        self.settings = settings
        outer = QVBoxLayout(self)
        outer.setContentsMargins(28, 24, 28, 20)
        title = QLabel("Ajustes")
        title.setObjectName("title")
        outer.addWidget(title)
        outer.addSpacing(10)

        content = QWidget()
        form = QFormLayout(content)
        form.setContentsMargins(0, 0, 8, 0)
        form.setVerticalSpacing(14)
        form.setHorizontalSpacing(24)
        form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.FieldsStayAtSizeHint)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)

        form.addRow("Tema", self._combo("theme", [
            ("system", "Igual que Windows"), ("dark", "Oscuro"),
            ("light", "Claro")]))
        self.hotkey_buttons = {}
        for key, label in HOTKEY_FIELDS:
            button = HotkeyButton(settings.get(key))
            button.recording.connect(self.recording_hotkey)
            button.recorded.connect(lambda value, k=key: self._set_hotkey(k, value))
            self.hotkey_buttons[key] = button
            form.addRow(label, button)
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
            "confirm_selection",
            "Ajustar la región y elegir la acción antes de capturar"))
        form.addRow("", self._check(
            "copy_on_capture", "Copiar también al portapapeles al abrir el editor"))
        form.addRow("", self._check(
            "close_after_copy", "Cerrar el editor al copiar la imagen"))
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

        form.addRow("Motor de OCR", self._combo("ocr_engine", [
            ("precise", "Preciso (recomendado)"),
            ("fast", "Rápido (el de Windows)")]))
        form.addRow("Idioma del OCR", self._combo(
            "ocr_language",
            [("", "Automático (idiomas de Windows)")] + ocr_engine.languages()))

        self.language = self._combo(
            "translate_to", list(TRANSLATION_LANGUAGES.items()))
        form.addRow("Traducir a", self.language)
        self.pack = QComboBox()
        self.pack.setMinimumWidth(320)
        for code in offline_translation.packs():
            self.pack.addItem("", code)
        self.pack_button = QPushButton()
        self.pack_button.clicked.connect(lambda _=False: self._download_pack())
        self.pack.currentIndexChanged.connect(lambda _: self._show_pack())
        self._show_pack()
        self.pack.setToolTip("Del inglés y al inglés, y entre los idiomas descargados")
        form.addRow("Traducción sin internet", self.pack)
        form.addRow("", self.pack_button)
        form.addRow("", self._check(
            "translate_offline", "Traducir siempre en este equipo, sin enviar el texto"))
        form.addRow("", self._check(
            "ocr_prefetch",
            "Leer el texto al marcar la región, para seleccionarlo sin pulsar nada"))
        credit = QLabel("Modelos de Firefox Translations, de Mozilla (MPL 2.0)")
        credit.setObjectName("muted")
        form.addRow("", credit)

        self.island = self._check(
            "island", "Mostrar la isla dinámica arriba en la pantalla")
        form.addRow("Isla", self.island)

        self.startup = QCheckBox("Iniciar con Windows (en la bandeja)")
        self.startup.setChecked(win32.starts_with_windows())
        self.startup.setEnabled(win32.IS_WINDOWS)
        self.startup.toggled.connect(self._set_startup)
        form.addRow("Sistema", self.startup)
        form.addRow("", self._check(
            "close_to_tray", "Al cerrar la ventana, seguir en la bandeja"))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(content)
        outer.addWidget(scroll, 1)

        about = QLabel(
            f"{APP_NAME} {APP_VERSION} · Las capturas se quedan en este equipo; "
            "solo la traducción en línea, Lens y las búsquedas web usan internet.")
        about.setObjectName("muted")
        about.setWordWrap(True)
        outer.addWidget(about)
        log_button = QPushButton("Abrir carpeta del registro")
        log_button.clicked.connect(lambda _=False: QDesktopServices.openUrl(
            QUrl.fromLocalFile(str(data_dir()))))
        outer.addWidget(log_button, 0, Qt.AlignmentFlag.AlignLeft)

    def showEvent(self, event):  # noqa: N802
        # El panel de texto también cambia el idioma: reflejarlo sin avisar.
        self.language.blockSignals(True)
        self.language.setCurrentIndex(
            max(0, self.language.findData(self.settings.get("translate_to"))))
        self.language.blockSignals(False)
        self.island.blockSignals(True)       # se puede ocultar desde la isla
        self.island.setChecked(self.settings.get("island"))
        self.island.blockSignals(False)
        super().showEvent(event)

    def _show_pack(self):
        for i in range(self.pack.count()):
            code = self.pack.itemData(i)
            name = language.NAMES[code].capitalize()
            ready = offline_translation.downloaded(code)
            self.pack.setItemText(i, f"{name} (descargado)" if ready else name)
        code = self.pack.currentData()
        ready = offline_translation.downloaded(code)
        self.pack_button.setEnabled(not ready and offline_translation.supported())
        self.pack_button.setText(
            "Descargado" if ready else f"Descargar ({offline_translation.size(code)} MB)")

    def _download_pack(self):
        code, button = self.pack.currentData(), self.pack_button
        self.pack.setEnabled(False)
        button.setEnabled(False)
        button.setText("Descargando…")
        percent = [0]
        timer = QTimer(self)        # el avance llega desde otro hilo: se consulta
        timer.timeout.connect(
            lambda: button.setText(f"Descargando… {percent[0]} %"))
        timer.start(300)

        def done(_result, error):
            timer.stop()
            timer.deleteLater()
            self.pack.setEnabled(True)
            self._show_pack()
            if error:
                button.setText(f"{error} Reintentar")

        tasks.run(self, lambda: offline_translation.download(
            code, lambda value: percent.__setitem__(0, value)), done)

    def _set_hotkey(self, key, value):
        combo = hotkeys.parse(value)
        for other, label in HOTKEY_FIELDS:
            if (other != key and combo
                    and hotkeys.parse(self.settings.get(other)) == combo):
                self.hotkey_warning.setText(
                    f"{hotkeys.label(value)} ya se usa en «{label}».")
                self.hotkey_warning.show()
                return
        self.settings.set(key, value)
        self.hotkey_buttons[key].set_value(value)
        self.changed.emit(key)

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
