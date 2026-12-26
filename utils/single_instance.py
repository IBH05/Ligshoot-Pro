"""Una sola instancia: el segundo arranque avisa a la primera y termina."""

import getpass

from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtNetwork import QLocalServer, QLocalSocket


class SingleInstance(QObject):
    message = pyqtSignal(str)

    def __init__(self, name="QuickSnap"):
        super().__init__()
        self._name = f"{name}-{getpass.getuser()}"
        self._server = None

    @property
    def name(self):
        return self._name

    def forward(self, text):
        """True si ya había otra instancia y recibió `text`."""
        socket = QLocalSocket()
        socket.connectToServer(self._name)
        if not socket.waitForConnected(300):
            return False
        socket.write(text.encode("utf-8"))
        socket.waitForBytesWritten(300)
        socket.disconnectFromServer()
        return True

    def listen(self):
        QLocalServer.removeServer(self._name)
        self._server = QLocalServer(self)
        self._server.setSocketOptions(
            QLocalServer.SocketOption.UserAccessOption)
        self._server.newConnection.connect(self._accept)
        self._server.listen(self._name)

    def _accept(self):
        socket = self._server.nextPendingConnection()

        def read():
            text = bytes(socket.readAll()).decode("utf-8", "replace")
            if text:
                self.message.emit(text)

        socket.readyRead.connect(read)
        socket.disconnected.connect(socket.deleteLater)
        read()
