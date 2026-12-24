"""
Command Pattern Module
======================
Encapsulates editing operations as reversible commands.

Instead of copying the full image on every edit, most commands store only the
affected rectangular region.  This keeps undo/redo memory usage low even for
large (4K) screenshots, while operations that genuinely change the whole image
(crop, background removal) store the full frame.
"""

from abc import ABC, abstractmethod

import numpy as np

from config import CROP_MIN_SIZE, NUMBERING_RADIUS


def _clamp_region(region, image):
    """Clamp ``(x1, y1, x2, y2)`` to the bounds of ``image``."""
    x1, y1, x2, y2 = (int(v) for v in region)
    x1, x2 = sorted((x1, x2))
    y1, y2 = sorted((y1, y2))
    h, w = image.shape[:2]
    return (max(0, min(x1, w)), max(0, min(y1, h)),
            max(0, min(x2, w)), max(0, min(y2, h)))


def _restore_region(image, region, original):
    """Return a copy of ``image`` with ``original`` pasted into ``region``."""
    if original is None:
        return image
    x1, y1, x2, y2 = region
    result = image.copy()
    region_h, region_w = original.shape[:2]
    x2 = min(x2, x1 + region_w)
    y2 = min(y2, y1 + region_h)
    if x2 > x1 and y2 > y1:
        result[y1:y2, x1:x2] = original[:y2 - y1, :x2 - x1]
    return result


class Command(ABC):
    """Base class for all undoable commands."""

    @abstractmethod
    def execute(self, image):
        """Apply the command and return the modified image."""

    @abstractmethod
    def undo(self, image):
        """Reverse the command and return the restored image."""

    def get_memory_size(self):
        """Estimated memory held by this command, in bytes."""
        return 0


class DrawCommand(Command):
    """Drawing operations: arrow, rectangle, highlighter and text."""

    def __init__(self, tool, params, editor):
        self.tool = tool
        self.params = params
        self.editor = editor
        self.affected_region = self._calculate_region()
        self.original_region_data = None

    def _calculate_region(self):
        if self.tool == "text":
            pos = self.params.get("position", (0, 0))
            text = self.params.get("text", "")
            width, height = self.editor.get_text_size(text)
            return (pos[0] - 10, pos[1] - 10,
                    pos[0] + max(width, 10) + 20,
                    pos[1] + max(height, 10) + 20)

        start = self.params.get("start", (0, 0))
        end = self.params.get("end", (0, 0))
        stroke = self.editor.pen_width
        if self.tool == "highlighter":
            stroke *= 3
        if self.tool == "arrow":
            # Arrow heads can extend beyond the line endpoints.
            stroke = max(stroke * 6, 24)
        padding = max(stroke, 8) + 4
        return (min(start[0], end[0]) - padding,
                min(start[1], end[1]) - padding,
                max(start[0], end[0]) + padding,
                max(start[1], end[1]) + padding)

    def execute(self, image):
        self.affected_region = _clamp_region(self.affected_region, image)
        x1, y1, x2, y2 = self.affected_region
        self.original_region_data = image[y1:y2, x1:x2].copy()

        result = image.copy()
        if self.tool == "arrow":
            self.editor.draw_arrow(
                result, self.params["start"], self.params["end"])
        elif self.tool == "rectangle":
            self.editor.draw_rectangle(
                result, self.params["start"], self.params["end"])
        elif self.tool == "highlighter":
            self.editor.draw_highlighter(
                result, self.params["start"], self.params["end"])
        elif self.tool == "text":
            result = self.editor.add_text(
                result, self.params["position"], self.params["text"])
        return result

    def undo(self, image):
        return _restore_region(
            image, self.affected_region, self.original_region_data)

    def get_memory_size(self):
        if self.original_region_data is None:
            return 0
        return self.original_region_data.nbytes


class RegionEditCommand(Command):
    """Region edits: blur, eraser brush and eraser lasso."""

    def __init__(self, tool, params, editor):
        self.tool = tool
        self.params = params
        self.editor = editor
        self.affected_region = self._calculate_region()
        self.original_region_data = None

    def _calculate_region(self):
        if self.tool == "blur":
            start = self.params.get("start", (0, 0))
            end = self.params.get("end", (0, 0))
            padding = 4
            return (min(start[0], end[0]) - padding,
                    min(start[1], end[1]) - padding,
                    max(start[0], end[0]) + padding,
                    max(start[1], end[1]) + padding)

        points = self.params.get("points", [])
        if not points:
            return (0, 0, 0, 0)
        xs = [p[0] for p in points]
        ys = [p[1] for p in points]
        if self.tool == "eraser_brush":
            padding = self.editor.eraser_brush_size + 10
        else:
            padding = 6
        return (min(xs) - padding, min(ys) - padding,
                max(xs) + padding, max(ys) + padding)

    def execute(self, image):
        self.affected_region = _clamp_region(self.affected_region, image)
        x1, y1, x2, y2 = self.affected_region
        self.original_region_data = image[y1:y2, x1:x2].copy()

        result = image
        if self.tool == "blur":
            result = self.editor.apply_blur(
                image.copy(), self.params["start"], self.params["end"])
        elif self.tool == "eraser_brush":
            result = self.editor.erase_with_brush(
                image, self.params.get("points", []))
        elif self.tool == "eraser_lasso":
            result = self.editor.erase_with_lasso(
                image, self.params.get("points", []))
        return result

    def undo(self, image):
        return _restore_region(
            image, self.affected_region, self.original_region_data)

    def get_memory_size(self):
        if self.original_region_data is None:
            return 0
        return self.original_region_data.nbytes


class CropCommand(Command):
    """Crop operation.  Stores the full previous image (unavoidable)."""

    def __init__(self, crop_region, original_image):
        self.crop_region = tuple(int(v) for v in crop_region)
        self.original_image = np.array(original_image, copy=True)

    def execute(self, image):
        x1, y1, x2, y2 = _clamp_region(self.crop_region, image)
        if x2 - x1 < 1 or y2 - y1 < 1:
            return image
        self.crop_region = (x1, y1, x2, y2)
        return image[y1:y2, x1:x2].copy()

    def undo(self, image):
        return self.original_image.copy()

    def get_memory_size(self):
        return self.original_image.nbytes


class GlobalEditCommand(Command):
    """Whole-image operations such as background removal or filters."""

    def __init__(self, tool, original_image, editor, result_image=None):
        self.tool = tool
        self.original_image = np.array(original_image, copy=True)
        self.editor = editor
        self.result_image = (None if result_image is None
                             else np.array(result_image, copy=True))

    def execute(self, image):
        if self.result_image is not None:
            return self.result_image.copy()
        if self.tool == "remove_bg":
            rgba_img = self.editor.remove_background(image)
            return self.editor.composite_on_background(
                rgba_img, bg_color=(255, 255, 255))
        return image

    def undo(self, image):
        return self.original_image.copy()

    def get_memory_size(self):
        size = self.original_image.nbytes
        if self.result_image is not None:
            size += self.result_image.nbytes
        return size


class ReplaceImageCommand(Command):
    """Replace the whole image with a pre-computed result (worker friendly)."""

    def __init__(self, result_image, original_image):
        self.result_image = np.array(result_image, copy=True)
        self.original_image = np.array(original_image, copy=True)

    def execute(self, image):
        return self.result_image.copy()

    def undo(self, image):
        return self.original_image.copy()

    def get_memory_size(self):
        return self.original_image.nbytes + self.result_image.nbytes


class OCRDrawCommand(Command):
    """Draw OCR bounding boxes.  Stores the full image for a safe undo."""

    def __init__(self, ocr_result, original_image, engine=None):
        self.ocr_result = ocr_result
        self.original_image = np.array(original_image, copy=True)
        self.engine = engine

    def execute(self, image):
        engine = self.engine
        if engine is None:
            from core.ocr_engine import OCREngine
            engine = OCREngine()
        return engine.draw_text_boxes(image, self.ocr_result)

    def undo(self, image):
        return self.original_image.copy()

    def get_memory_size(self):
        return self.original_image.nbytes


class VisionDrawCommand(Command):
    """Draw vision detection boxes.  Stores the full image for a safe undo."""

    def __init__(self, detection_result, original_image, engine=None):
        self.detection_result = detection_result
        self.original_image = np.array(original_image, copy=True)
        self.engine = engine

    def execute(self, image):
        engine = self.engine
        if engine is None:
            from core.vision_engine import VisionEngine
            engine = VisionEngine()
        return engine.draw_detection_boxes(image, self.detection_result)

    def undo(self, image):
        return self.original_image.copy()

    def get_memory_size(self):
        return self.original_image.nbytes


class PixelateCommand(Command):
    """Pixelate a rectangular region (censorship)."""

    def __init__(self, params, editor):
        self.params = params
        self.editor = editor
        self.affected_region = self._calculate_region()
        self.original_region_data = None

    def _calculate_region(self):
        start = self.params.get("start", (0, 0))
        end = self.params.get("end", (0, 0))
        return (min(start[0], end[0]), min(start[1], end[1]),
                max(start[0], end[0]), max(start[1], end[1]))

    def execute(self, image):
        self.affected_region = _clamp_region(self.affected_region, image)
        x1, y1, x2, y2 = self.affected_region
        self.original_region_data = image[y1:y2, x1:x2].copy()

        result = image.copy()
        self.editor.apply_pixelate(
            result, self.params["start"], self.params["end"],
            self.params.get("block_size", self.editor.pixelate_block_size))
        return result

    def undo(self, image):
        return _restore_region(
            image, self.affected_region, self.original_region_data)

    def get_memory_size(self):
        if self.original_region_data is None:
            return 0
        return self.original_region_data.nbytes


class NumberMarkerCommand(Command):
    """Add a numbered circle marker for step-by-step tutorials."""

    def __init__(self, position, number, editor):
        self.position = (int(position[0]), int(position[1]))
        self.number = int(number)
        self.editor = editor
        radius = int(NUMBERING_RADIUS) + 6
        self.affected_region = (
            self.position[0] - radius, self.position[1] - radius,
            self.position[0] + radius, self.position[1] + radius)
        self.original_region_data = None

    def execute(self, image):
        self.affected_region = _clamp_region(self.affected_region, image)
        x1, y1, x2, y2 = self.affected_region
        self.original_region_data = image[y1:y2, x1:x2].copy()

        result = image.copy()
        self.editor.add_number_marker(result, self.position, self.number)
        return result

    def undo(self, image):
        return _restore_region(
            image, self.affected_region, self.original_region_data)

    def get_memory_size(self):
        if self.original_region_data is None:
            return 0
        return self.original_region_data.nbytes


# Kept for callers that want to validate a crop without constructing one.
def is_valid_crop(region, min_size=CROP_MIN_SIZE):
    x1, y1, x2, y2 = region
    return (max(x1, x2) - min(x1, x2) >= min_size
            and max(y1, y2) - min(y1, y2) >= min_size)
