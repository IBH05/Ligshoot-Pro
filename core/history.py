"""
History Manager Module
======================
Command-based undo/redo.

The editor executes :class:`core.commands.Command` objects through
``execute_command``.  Undo/redo calls the command's inverse/forward operation
instead of restoring full image snapshots, which dramatically reduces memory
usage (most commands only keep the affected region).

For convenience/backwards compatibility ``reset`` and ``push`` are still
available.  ``push`` records a full-image replacement command.
"""

import numpy as np

from config import MAX_UNDO_STACK


class HistoryManager:
    """Manages bounded command-based undo/redo stacks."""

    def __init__(self, max_size=MAX_UNDO_STACK):
        self.max_size = max(2, int(max_size))
        self.undo_stack = []
        self.redo_stack = []
        # Last known image, used only by the legacy ``push``/``undo()`` API.
        self._last_image = None

    # ------------------------------------------------------------------
    # Command API
    # ------------------------------------------------------------------
    def execute_command(self, command, current_image):
        """Execute ``command``, record it and return the new image."""
        new_image = command.execute(current_image)
        self.undo_stack.append(command)
        if len(self.undo_stack) > self.max_size:
            self.undo_stack.pop(0)
        self.redo_stack.clear()
        return new_image

    def undo(self, current_image=None):
        """Undo the last command and return the restored image (or None)."""
        if not self.undo_stack:
            return None
        using_legacy = current_image is None
        if using_legacy:
            if self._last_image is None:
                return None
            current_image = self._last_image
        command = self.undo_stack.pop()
        restored = command.undo(current_image)
        self.redo_stack.append(command)
        if using_legacy:
            self._last_image = np.array(restored, copy=True)
        return restored

    def redo(self, current_image=None):
        """Redo the last undone command and return the new image (or None)."""
        if not self.redo_stack:
            return None
        using_legacy = current_image is None
        if using_legacy:
            if self._last_image is None:
                return None
            current_image = self._last_image
        command = self.redo_stack.pop()
        new_image = command.execute(current_image)
        self.undo_stack.append(command)
        if using_legacy:
            self._last_image = np.array(new_image, copy=True)
        return new_image

    # ------------------------------------------------------------------
    # Legacy helpers
    # ------------------------------------------------------------------
    def reset(self, image):
        """Start a fresh history with ``image`` as the current state."""
        self.undo_stack.clear()
        self.redo_stack.clear()
        self._last_image = np.array(image, copy=True)

    def push(self, image):
        """Record a committed image (legacy API, stores a full frame)."""
        from core.commands import ReplaceImageCommand

        previous = (self._last_image if self._last_image is not None
                    else image)
        command = ReplaceImageCommand(image, previous)
        self.execute_command(command, previous)
        self._last_image = np.array(image, copy=True)

    def clear(self):
        self.undo_stack.clear()
        self.redo_stack.clear()
        self._last_image = None

    def can_undo(self):
        return len(self.undo_stack) > 0

    def can_redo(self):
        return len(self.redo_stack) > 0

    # ------------------------------------------------------------------
    # Memory reporting
    # ------------------------------------------------------------------
    def get_memory_usage(self):
        undo_bytes = sum(cmd.get_memory_size() for cmd in self.undo_stack)
        redo_bytes = sum(cmd.get_memory_size() for cmd in self.redo_stack)
        return {
            "undo_bytes": undo_bytes,
            "redo_bytes": redo_bytes,
            "total_bytes": undo_bytes + redo_bytes,
            "undo_count": len(self.undo_stack),
            "redo_count": len(self.redo_stack),
        }

    def get_memory_usage_mb(self):
        usage = self.get_memory_usage()
        return {
            "undo_mb": usage["undo_bytes"] / (1024 * 1024),
            "redo_mb": usage["redo_bytes"] / (1024 * 1024),
            "total_mb": usage["total_bytes"] / (1024 * 1024),
            "undo_count": usage["undo_count"],
            "redo_count": usage["redo_count"],
        }
