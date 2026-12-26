"""Panel lateral: resultados del análisis (códigos QR y objetos)."""

import urllib.parse

from PyQt6.QtCore import QUrl, Qt, pyqtSignal
from PyQt6.QtGui import QDesktopServices, QGuiApplication
from PyQt6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QToolButton,
    QVBoxLayout, QWidget,
)

from config import SEARCH_URL
from ui import icons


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

        layout.addWidget(self._analysis_page())
        self.hide()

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

    def _copy(self, text):
        if text.strip():
            QGuiApplication.clipboard().setText(text)
            self.message.emit("Texto copiado", False)

    # -- análisis ------------------------------------------------------
    def show_analysis(self, codes, vision, note=""):
        self.title.setText("Análisis")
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
