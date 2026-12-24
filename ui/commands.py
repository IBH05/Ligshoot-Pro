"""Comandos de deshacer/rehacer sobre el lienzo."""

import numpy as np
from PyQt6.QtGui import QUndoCommand


class AddItem(QUndoCommand):
    def __init__(self, canvas, item, text="Añadir"):
        super().__init__(text)
        self.canvas, self.item = canvas, item

    def redo(self):
        self.canvas.attach(self.item)

    def undo(self):
        self.canvas.detach(self.item)


class RemoveItem(AddItem):
    def __init__(self, canvas, item):
        super().__init__(canvas, item, "Eliminar")

    def redo(self):
        self.canvas.detach(self.item)

    def undo(self):
        self.canvas.attach(self.item)


class EditItem(QUndoCommand):
    """Cambio de estado de un objeto. `merge_key` agrupa ajustes continuos."""

    def __init__(self, canvas, item, before, after, merge_key=None):
        super().__init__("Modificar")
        self.canvas, self.item = canvas, item
        self.before, self.after = before, after
        self.merge_key = merge_key

    def id(self):
        return 1 if self.merge_key else -1

    def mergeWith(self, other):  # noqa: N802
        if other.item is not self.item or other.merge_key != self.merge_key:
            return False
        self.after = other.after
        return True

    def redo(self):
        self.item.set_state(self.after)
        self.canvas.items_changed()

    def undo(self):
        self.item.set_state(self.before)
        self.canvas.items_changed()


class ReplaceBase(QUndoCommand):
    """Recorte, borrado mágico o quitar fondo.

    Si el tamaño no cambia solo guarda el rectángulo que difiere.
    """

    def __init__(self, canvas, image, offset=(0, 0), text="Editar imagen"):
        super().__init__(text)
        self.canvas = canvas
        self.offset = offset
        old = canvas.base
        self.patch = None
        if old.shape == image.shape and offset == (0, 0):
            ys, xs = np.nonzero(np.any(old != image, axis=2))
            if ys.size:
                box = (slice(ys.min(), ys.max() + 1), slice(xs.min(), xs.max() + 1))
            else:
                box = (slice(0, 0), slice(0, 0))
            self.patch = (box, old[box].copy(), image[box].copy())
        else:
            self.old, self.new = old.copy(), image.copy()

    def _apply(self, forward):
        if self.patch is not None:
            box, old, new = self.patch
            image = self.canvas.base.copy()
            image[box] = new if forward else old
        else:
            image = self.new if forward else self.old
        sign = -1 if forward else 1
        self.canvas.set_base(image, shift=(sign * self.offset[0],
                                           sign * self.offset[1]))

    def redo(self):
        self._apply(True)

    def undo(self):
        self._apply(False)
