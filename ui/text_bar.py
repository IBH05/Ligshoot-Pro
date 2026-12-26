"""Barra pequeña junto al texto seleccionado sobre la imagen."""

import re
import urllib.parse

from PyQt6.QtCore import QPoint, QUrl, Qt
from PyQt6.QtGui import QDesktopServices, QGuiApplication
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QMenu, QPushButton

from config import SEARCH_URL, TRANSLATION_LANGUAGES
from ui import smart_actions
from ui.toast import toast

STYLE = (
    "QFrame#textbar { background: #14161c; border: 1px solid #323743;"
    " border-radius: 9px; }"
    "QPushButton { background: transparent; color: white; border: none;"
    " border-radius: 6px; padding: 5px 9px; }"
    "QPushButton:hover { background: #2f3440; }")


_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_LINK = re.compile(
    r"(?i)\b(?:https?://\S+|www\.\S+|(?:[a-z0-9-]+\.)+"
    r"(?-i:com|org|net|edu|gov|io|dev|app|mx|es|ar|co|cl|pe)(?![\w.-])(?:/\S*)?)")


def find_action(text):
    """(rótulo, url) si lo seleccionado es un correo o un enlace web."""
    text = text.strip()
    email = _EMAIL.search(text)
    if email:
        return "Correo", "mailto:" + email.group()
    link = _LINK.search(text)
    if not link:
        return None
    url = link.group().rstrip(".,;:)]}»\"'")
    if not url.lower().startswith(("http://", "https://")):
        url = "https://" + url
    return "Abrir enlace", url


class TextBar(QFrame):
    """Sigue a un lienzo; visible solo mientras se selecciona texto."""

    def __init__(self, canvas, parent, settings, changed=lambda: None):
        super().__init__(parent)
        self.canvas, self.settings, self.changed = canvas, settings, changed
        self.setObjectName("textbar")
        self.setStyleSheet(STYLE)
        self.setCursor(Qt.CursorShape.ArrowCursor)
        row = QHBoxLayout(self)
        row.setContentsMargins(3, 3, 3, 3)
        row.setSpacing(1)

        def button(text, slot, tip):
            widget = QPushButton(text)
            widget.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            widget.setToolTip(tip)
            widget.clicked.connect(lambda _=False: slot())
            row.addWidget(widget)
            return widget

        self.copy_button = button("Copiar todo", self.copy, "Copiar el texto (Ctrl+C)")
        self.action_button = button("", self.open_found, "")
        button("Buscar", self.search, "Buscar este texto en la web")
        self.translate_button = button("Traducir", self.translate,
                                       "Traducir sobre la imagen (Ctrl+Shift+T)")
        self.language_button = button("", self._choose_language, "Idioma de destino")
        self.hide()
        canvas.text_changed.connect(self.refresh)

    def _text(self):
        return self.canvas.selected_text() or self.canvas.all_text()

    def _notify(self, message, error=False, duration=2600):
        toast(self.parentWidget(), message, error, duration)

    def copy(self):
        text = self._text()
        if text:
            QGuiApplication.clipboard().setText(text)
            self._notify("Texto copiado")

    def open_found(self):
        found = find_action(self.canvas.selected_text())
        if found:
            QDesktopServices.openUrl(QUrl(found[1]))

    def search(self):
        text = " ".join(self._text().split())[:300]
        if text:
            QDesktopServices.openUrl(QUrl(
                SEARCH_URL.format(query=urllib.parse.quote(text))))

    def translate(self):
        smart_actions.toggle_translation(
            self.canvas, self.settings, self._notify, self.changed)

    def set_language(self, code):
        was_translated = smart_actions.is_translated(self.canvas)
        self.settings.set("translate_to", code)
        if was_translated:      # volver al original y traducir al nuevo idioma
            self.translate()
        self.translate()
        self.refresh()

    def _choose_language(self):
        menu = QMenu(self)
        for code, name in TRANSLATION_LANGUAGES.items():
            menu.addAction(name, lambda c=code: self.set_language(c))
        menu.exec(self.language_button.mapToGlobal(
            QPoint(0, self.language_button.height())))

    def refresh(self):
        canvas = self.canvas
        if (canvas.tool != "textsel" or not canvas.has_text()
                or canvas.selecting()):     # mientras se arrastra, no tapar
            self.hide()
            return
        self.copy_button.setText("Copiar" if canvas.selected_text() else "Copiar todo")
        found = find_action(canvas.selected_text())
        self.action_button.setVisible(found is not None)
        if found:       # que se vea adónde lleva antes de pulsar
            self.action_button.setText(found[0])
            self.action_button.setToolTip(found[1])
        self.translate_button.setText(
            "Original" if smart_actions.is_translated(canvas) else "Traducir")
        code = self.settings.get("translate_to")
        self.language_button.setText(f"{TRANSLATION_LANGUAGES.get(code, code)} ▾")
        self.adjustSize()
        self._place()
        self.show()
        self.raise_()

    def _place(self):
        """Encima de la selección (o de la imagen); si no cabe, debajo."""
        canvas, parent = self.canvas, self.parentWidget()
        area = canvas.selection_area()
        if area is None:
            area = canvas.scene().sceneRect()
        top_left = canvas.viewport().mapTo(parent, canvas.mapFromScene(area.topLeft()))
        bottom = canvas.viewport().mapTo(
            parent, canvas.mapFromScene(area.bottomLeft()))
        y = top_left.y() - self.height() - 8
        if y < 6:
            y = bottom.y() + 8
        x = max(6, min(top_left.x(), parent.width() - self.width() - 6))
        self.move(x, max(6, min(y, parent.height() - self.height() - 6)))
