"""QuickSnap: punto de entrada y controlador de la aplicación.

Uso: main.py [--capture | --repeat | --tray] [imagen ...]
"""

import logging
import sys
from pathlib import Path

from utils import win32

win32.enable_dpi_awareness()    # antes de crear cualquier ventana

from PyQt6.QtCore import QRect, QTimer, Qt  # noqa: E402
from PyQt6.QtGui import QGuiApplication  # noqa: E402
from PyQt6.QtWidgets import (  # noqa: E402
    QApplication, QMenu, QMessageBox, QSystemTrayIcon,
)

from config import APP_NAME, APP_VERSION, ORGANIZATION  # noqa: E402
from core import hotkeys, lens, library, ocr_engine  # noqa: E402
from core.island import Island  # noqa: E402
from core.settings import Settings  # noqa: E402
from ui.editor_window import EditorWindow  # noqa: E402
from ui.icons import app_icon  # noqa: E402
from ui.main_window import MainWindow  # noqa: E402
from ui.overlay import CaptureSession, Countdown  # noqa: E402
from ui.pin_window import PinWindow  # noqa: E402
from ui.qt_utils import to_array, to_qimage  # noqa: E402
from ui.theme import theme  # noqa: E402
from utils.logs import setup_logging  # noqa: E402
from utils.single_instance import SingleInstance  # noqa: E402

log = logging.getLogger("quicksnap")

# ajuste del atajo -> modo de captura
HOTKEY_MODES = {"hotkey": "region", "hotkey_screen": "screen",
                "hotkey_repeat": "repeat"}


class Controller:
    def __init__(self, app, settings):
        self.app = app
        self.settings = settings
        self.editors = []
        self.session = None
        self.countdown = None
        self.island = None
        self._busy = False
        self._hidden = []

        self.window = MainWindow(settings)
        self.window.capture_requested.connect(self.capture)
        self.window.open_path_requested.connect(self.open_path)
        self.window.paste_requested.connect(self.open_clipboard)
        self.window.setting_changed.connect(self._setting_changed)

        self.hotkeys = {
            key: win32.GlobalHotkey(
                app, lambda m=mode: self.capture(m), hotkey_id=0x5153 + index)
            for index, (key, mode) in enumerate(HOTKEY_MODES.items())}
        self.window.settings_page.recording_hotkey.connect(self._recording_hotkey)
        self._register_hotkeys()
        self.tray = self._build_tray()
        app.styleHints().colorSchemeChanged.connect(
            lambda _: theme.apply(settings.get("theme")))
        app.aboutToQuit.connect(self._unregister_hotkeys)
        app.aboutToQuit.connect(lambda: lens.cleanup(older_than=10))
        lens.cleanup(older_than=60)

    def start_island(self, pipe):
        self.island = Island(pipe)
        self.app.aboutToQuit.connect(self.island.stop)
        self.island.set_enabled(self.settings.get("island"))

    def _build_tray(self):
        tray = QSystemTrayIcon(app_icon(), self.app)
        menu = QMenu()
        menu.addAction("Capturar región o ventana", lambda: self.capture("region"))
        menu.addAction("Capturar pantalla", lambda: self.capture("screen"))
        menu.addAction("Capturar con temporizador", lambda: self.capture("delay"))
        menu.addAction("Repetir última región", lambda: self.capture("repeat"))
        menu.addSeparator()
        menu.addAction("Abrir QuickSnap", self.show_window)
        menu.addAction("Biblioteca", lambda: self.show_window("library"))
        menu.addAction("Ajustes", lambda: self.show_window("settings"))
        menu.addSeparator()
        menu.addAction("Salir", self.quit)
        tray.setContextMenu(menu)
        tray.setToolTip(f"{APP_NAME} {APP_VERSION}")
        tray.activated.connect(
            lambda reason: self.show_window()
            if reason in (QSystemTrayIcon.ActivationReason.Trigger,
                          QSystemTrayIcon.ActivationReason.DoubleClick) else None)
        tray.show()
        self._tray_menu = menu
        return tray

    def _register_hotkeys(self):
        failed = []
        for name, hotkey in self.hotkeys.items():
            value = self.settings.get(name)
            combo = hotkeys.parse(value)
            if combo is None:
                hotkey.unregister()
            elif not hotkey.register(*combo):
                failed.append(hotkeys.label(value))
        self.window.set_hotkey_status(failed)

    def _unregister_hotkeys(self):
        for hotkey in self.hotkeys.values():
            hotkey.unregister()

    def _recording_hotkey(self, recording):
        # Registrados, Windows se quedaría la combinación que se quiere grabar.
        if recording:
            self._unregister_hotkeys()
        else:
            self._register_hotkeys()

    def _setting_changed(self, key):
        if key == "theme":
            theme.apply(self.settings.get("theme"))
        elif key in HOTKEY_MODES:
            self._register_hotkeys()
        elif key == "island" and self.island:
            self.island.set_enabled(self.settings.get("island"))
        elif key == "quit":
            self.quit()

    def show_window(self, page=None):
        if page:
            self.window.show_page(page)
        self.window.setWindowState(
            self.window.windowState() & ~Qt.WindowState.WindowMinimized)
        self.window.show()
        self.window.raise_()
        self.window.activateWindow()

    # -- captura -------------------------------------------------------
    def capture(self, mode="region"):
        if self._busy:
            if self.countdown:      # repetir el atajo cancela la cuenta atrás
                self.countdown.cancel()
            return
        self._busy = True
        delay = self.settings.get("capture_delay")
        if mode == "delay":
            delay = delay or 5
        self._hidden = []
        if self.window.isVisible() and not self.window.isMinimized():
            self._hidden.append(self.window)
            self.window.hide()
        wait = 220 if self._hidden else 30
        QTimer.singleShot(wait, lambda: self._after_hide(mode, delay))

    def _after_hide(self, mode, delay):
        if delay:
            self.countdown = Countdown(delay)
            self.countdown.finished.connect(lambda: self._start_session(mode))
            self.countdown.cancelled.connect(self._finish_capture)
            self.countdown.show()
        else:
            self._start_session(mode)

    def _start_session(self, mode):
        self.countdown = None
        try:
            self.session = CaptureSession(
                confirm=self.settings.get("confirm_selection"),
                settings=self.settings)
            self.session.captured.connect(self._captured)
            self.session.cancelled.connect(self._finish_capture)
            if mode == "screen":
                x, y = win32.cursor_position()
                self.session.move((x - self.session.origin[0],
                                   y - self.session.origin[1]))
                self.session.take(self.session.monitor_at(self.session.cursor))
            elif mode == "repeat" and self._last_region(self.session):
                self.session.take(self._last_region(self.session))
            else:
                self.session.show()
        except Exception as exc:  # noqa: BLE001
            log.exception("No se pudo capturar")
            self._finish_capture()
            QMessageBox.critical(None, APP_NAME, f"No se pudo capturar:\n{exc}")

    def _last_region(self, session):
        """La última región dentro del escritorio actual, o None."""
        values = self.settings.get("last_region")
        if len(values) != 4 or not all(type(v) is int for v in values):
            return None
        x, y, width, height = values
        rect = QRect(x - session.origin[0], y - session.origin[1],
                     width, height) & session.bounds()
        return None if rect.isEmpty() else rect

    def _finish_capture(self):
        self.countdown = None
        self.session = None
        self._busy = False
        for window in self._hidden:
            window.show()
        self._hidden = []

    def _captured(self, image):
        try:
            self._deliver(image)
        except Exception:  # noqa: BLE001
            log.exception("No se pudo procesar la captura")
            self.tray.showMessage(APP_NAME, "No se pudo procesar la captura.",
                                  QSystemTrayIcon.MessageIcon.Warning)
        finally:
            if self._busy:      # un fallo no debe bloquear las siguientes
                self._finish_capture()

    def _deliver(self, image):
        session = self.session
        action = self.settings.get("after_capture")
        base, items, modified = image, [], False
        if session is not None:
            base, items, modified = session.base, session.items, session.modified
            chosen = session.action
            # Quien ya anotó sobre la captura no necesita que se abra el editor.
            if not chosen and modified and action == "editor":
                chosen = "copy"
            action = {"copy": "clipboard", "edit": "editor"}.get(
                chosen, chosen) or action
            taken = session.taken
            self.settings.set("last_region", [
                taken.x() + session.origin[0], taken.y() + session.origin[1],
                taken.width(), taken.height()])
        where = None
        if session is not None:     # esquina de la región, en coordenadas de Qt
            where = session.screen_point(session.taken.topLeft())
        path = None
        try:
            path = library.write_image(
                library.new_capture_path(self.settings.save_dir), image)
        except Exception:  # noqa: BLE001 - disco, permisos o codificador
            log.exception("No se pudo guardar la captura")
            self.tray.showMessage(
                APP_NAME, "No se pudo guardar la captura en la carpeta elegida.",
                QSystemTrayIcon.MessageIcon.Warning)

        if action == "clipboard" or self.settings.get("copy_on_capture"):
            QGuiApplication.clipboard().setImage(to_qimage(image))
        self._finish_capture()
        self.window.refresh()

        if action == "lens":
            self._search_lens(image)
        if action == "editor" or (action in ("save", "pin", "lens") and path is None):
            editor = self.open_editor(base, path, persisted=path is not None)
            editor.add_annotations(items)
        elif action == "lens":
            return
        elif action == "pin":
            PinWindow(image, where).show()
        else:
            what = "copiada al portapapeles" if action == "clipboard" else "guardada"
            self.tray.showMessage(APP_NAME, f"Captura {what}.", app_icon(), 2500)

    def _search_lens(self, image):
        try:
            lens.search(image)
        except (RuntimeError, OSError) as exc:
            log.exception("No se pudo buscar en Lens")
            self.tray.showMessage(APP_NAME, str(exc),
                                  QSystemTrayIcon.MessageIcon.Warning)
        # La página temporal lleva la imagen: se borra cuando ya se ha enviado.
        QTimer.singleShot(90_000, lambda: lens.cleanup(older_than=60))

    # -- editor --------------------------------------------------------
    def open_editor(self, image, path=None, persisted=True):
        editor = EditorWindow(image, self.settings, path, persisted)
        editor.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        editor.open_path_requested.connect(self.open_path)
        editor.saved.connect(lambda _: self.window.refresh())
        editor.destroyed.connect(
            lambda _=None, e=editor: self.editors.remove(e)
            if e in self.editors else None)
        self.editors.append(editor)
        editor.show()
        editor.raise_()
        editor.activateWindow()
        return editor

    def open_path(self, path):
        image = library.read_image(path)
        if image is None:
            QMessageBox.warning(None, APP_NAME, f"No se pudo abrir:\n{path}")
            return
        self.open_editor(image, path)

    def open_clipboard(self):
        picture = QGuiApplication.clipboard().image()
        if picture.isNull():
            QMessageBox.information(
                self.window, APP_NAME, "El portapapeles no contiene una imagen.")
            return
        self.open_editor(to_array(picture))

    # -- comandos y salida ---------------------------------------------
    def handle(self, message):
        """Procesa los argumentos (propios o de una segunda instancia)."""
        arguments = [a for a in message.split("\n") if a]
        paths = [a for a in arguments if not a.startswith("--")]
        if "--island-off" in arguments:     # elegido en el menú de la isla
            self.settings.set("island", False)
            self._setting_changed("island")
            self.tray.showMessage(
                APP_NAME, "Isla oculta. Se vuelve a activar en Ajustes.",
                app_icon(), 3000)
            return
        if "--settings" in arguments:
            self.show_window("settings")
            return
        for path in paths:
            self.open_path(path)
        if "--capture" in arguments:
            self.capture("region")
        elif "--repeat" in arguments:
            self.capture("repeat")
        elif not paths and "--tray" not in arguments:
            self.show_window()

    def quit(self):
        for editor in list(self.editors):
            if not editor.close():      # el usuario canceló
                return
        self.tray.hide()
        self.app.quit()


def selftest():
    """Comprueba que el paquete incluye lo necesario (lo usa build.py)."""
    import numpy as np

    from core import capture
    from ui import icons

    capture.grab_desktop()
    blank = np.full((60, 200, 3), 255, np.uint8)
    ocr_engine.recognize(blank, engine="fast")
    ocr_engine._rapid_lines(blank)      # sin el respaldo: debe venir en el paquete
    if ocr_engine.backend != "openvino":
        return 1
    return 0 if not icons.pixmap("arrow", "#000000").toImage().isNull() else 1


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    app = QApplication(sys.argv[:1])
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setOrganizationName(ORGANIZATION)
    app.setQuitOnLastWindowClosed(False)
    if argv == ["--selftest"]:
        setup_logging()
        try:
            return selftest()
        except Exception:  # noqa: BLE001
            log.exception("La autocomprobación falló")
            return 1

    message = "\n".join(a if a.startswith("--") else str(Path(a).resolve())
                        for a in argv)
    instance = SingleInstance()
    if instance.forward(message or "--show"):
        return 0
    instance.listen()

    setup_logging()
    log.info("Iniciando %s %s", APP_NAME, APP_VERSION)
    settings = Settings()
    theme.apply(settings.get("theme"))
    app.setWindowIcon(app_icon())
    controller = Controller(app, settings)
    if settings.get("ocr_engine") == "precise":
        QTimer.singleShot(1500, ocr_engine.warm_up)
    instance.message.connect(controller.handle)
    controller.start_island(instance.name)
    controller.handle(message)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
