"""Panel lateral: texto reconocido, traducción y análisis."""

import urllib.parse

from PyQt6.QtCore import QUrl, Qt, pyqtSignal
from PyQt6.QtGui import QDesktopServices, QGuiApplication
from PyQt6.QtWidgets import (
    QComboBox, QFrame, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton,
    QScrollArea, QStackedWidget, QToolButton, QVBoxLayout, QWidget,
)

from config import SEARCH_URL, TRANSLATION_LANGUAGES
from core import translator
from ui import icons, tasks


def _button(text, slot, primary=False):
    button = QPushButton(text)
    if primary:
        button.setObjectName("primary")
    button.clicked.connect(lambda _=False: slot())
    return button


class SidePanel(QFrame):
    message = pyqtSignal(str, bool)

    def __init__(self, settings):
        super().__init__()
        self.settings = settings
        self.setObjectName("side")
        self.setFixedWidth(340)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 14)

        header = QHBoxLayout()
        self.title = QLabel()
        self.title.setObjectName("heading")
        header.addWidget(self.title)
        header.addStretch()
        close = QToolButton()
        close.setIcon(icons.icon("close"))
        close.setToolTip("Cerrar panel")
        close.clicked.connect(self.hide)
        header.addWidget(close)
        layout.addLayout(header)

        self.pages = QStackedWidget()
        self.pages.addWidget(self._text_page())
        self.pages.addWidget(self._analysis_page())
        layout.addWidget(self.pages)
        self.hide()

    def _text_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        self.text = QPlainTextEdit()
        self.text.setPlaceholderText("El texto reconocido aparecerá aquí.")
        layout.addWidget(self.text, 1)
        layout.addWidget(_button("Copiar texto",
                                 lambda: self._copy(self.text.toPlainText()), True))

        row = QHBoxLayout()
        self.language = QComboBox()
        for code, name in TRANSLATION_LANGUAGES.items():
            self.language.addItem(name, code)
        self.language.setCurrentIndex(
            max(0, self.language.findData(self.settings.get("translate_to"))))
        self.language.currentIndexChanged.connect(
            lambda _: self.settings.set("translate_to", self.language.currentData()))
        row.addWidget(self.language, 1)
        self.translate_button = _button("Traducir", self.translate)
        self.translate_button.setToolTip("Envía el texto a Google Translate")
        row.addWidget(self.translate_button)
        layout.addLayout(row)

        self.translation = QPlainTextEdit()
        self.translation.setPlaceholderText("Traducción (se envía a Google Translate).")
        self.translation.setReadOnly(True)
        layout.addWidget(self.translation, 1)
        layout.addWidget(_button(
            "Copiar traducción",
            lambda: self._copy(self.translation.toPlainText())))
        return page

    def _analysis_page(self):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        content = QWidget()
        self.results = QVBoxLayout(content)
        self.results.setContentsMargins(0, 0, 0, 0)
        self.results.setSpacing(8)
        self.results.addStretch()
        scroll.setWidget(content)
        return scroll

    # -- texto ---------------------------------------------------------
    def show_text(self, text):
        self.title.setText("Texto e idioma")
        self.pages.setCurrentIndex(0)
        self.text.setPlainText(text)
        self.translation.clear()
        self.show()

    def translate(self):
        text = self.text.toPlainText()
        if not text.strip():
            self.message.emit("No hay texto para traducir", True)
            return
        target = self.language.currentData()
        self.translate_button.setEnabled(False)
        self.translation.setPlainText("Traduciendo…")

        def done(result, error):
            self.translate_button.setEnabled(True)
            self.translation.setPlainText("" if error else result)
            if error:
                self.message.emit(error, True)

        tasks.run(self, lambda: translator.translate(text, target), done)

    def _copy(self, text):
        if text.strip():
            QGuiApplication.clipboard().setText(text)
            self.message.emit("Texto copiado", False)

    # -- análisis ------------------------------------------------------
    def show_analysis(self, codes, vision, note=""):
        self.title.setText("Análisis")
        self.pages.setCurrentIndex(1)
        while self.results.count():
            widget = self.results.takeAt(0).widget()
            if widget:
                widget.deleteLater()

        for code in codes:
            self._card("Código QR", code, [("Copiar", lambda c=code: self._copy(c))]
                       + ([("Abrir enlace", lambda c=code: self._open(c))]
                          if code.lower().startswith(("http://", "https://")) else []))
        for name, score, *_ in vision.get("objects", []) + vision.get("labels", []):
            url = SEARCH_URL.format(query=urllib.parse.quote(name))
            self._card(name, f"Confianza {score:.0%}",
                       [("Buscar en la web", lambda u=url: self._open(u))])
        if not codes and not vision.get("objects") and not vision.get("labels"):
            self._card("Sin resultados", "No se encontraron códigos ni objetos.", [])
        if note:
            label = QLabel(note)
            label.setObjectName("muted")
            label.setWordWrap(True)
            self.results.addWidget(label)
        self.results.addStretch()
        self.show()

    def _card(self, title, body, actions):
        card = QFrame()
        card.setObjectName("card")
        layout = QVBoxLayout(card)
        heading = QLabel(title)
        heading.setObjectName("heading")
        heading.setTextFormat(Qt.TextFormat.PlainText)
        heading.setWordWrap(True)
        layout.addWidget(heading)
        detail = QLabel(body)
        detail.setObjectName("muted")
        detail.setTextFormat(Qt.TextFormat.PlainText)  # el QR es contenido ajeno
        detail.setWordWrap(True)
        detail.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(detail)
        if actions:
            row = QHBoxLayout()
            for text, slot in actions:
                row.addWidget(_button(text, slot))
            row.addStretch()
            layout.addLayout(row)
        self.results.addWidget(card)

    def _open(self, url):
        QDesktopServices.openUrl(QUrl(url))
