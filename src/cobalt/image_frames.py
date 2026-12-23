"""Pure image preparation/comparison; no captures, sleeps, or OS interaction."""
from __future__ import annotations

from dataclasses import dataclass
import io
import warnings

from PIL import Image, ImageChops


MAX_FRAME_PIXELS = 16_777_216
MAX_DIMENSION = 8192
MAX_PNG_BYTES = 64 * 1024 * 1024
CHANGE_TOLERANCE = 8


class ImageFrameError(ValueError):
    """A frame is malformed, oversized, or has inconsistent geometry."""


@dataclass(frozen=True)
class PreparedFrame:
    png: bytes
    width: int
    height: int
    image: Image.Image  # Fully loaded RGB; callers should treat this as read-only.


def _dimensions(size, label):
    if not isinstance(size, (tuple, list)) or len(size) != 2:
        raise ImageFrameError(label + " must have two integer dimensions.")
    width, height = size
    if type(width) is not int or type(height) is not int:
        raise ImageFrameError(label + " dimensions must be integers.")
    if not (1 <= width <= MAX_DIMENSION and 1 <= height <= MAX_DIMENSION):
        raise ImageFrameError(label + " dimensions exceed the supported bounds.")
    if width * height > MAX_FRAME_PIXELS:
        raise ImageFrameError(label + " pixel count exceeds the supported bound.")
    return width, height


def prepare_frame(png: bytes, client_size: tuple[int, int], scale: int) -> PreparedFrame:
    """Fully validate a client PNG and optionally halve it with nearest sampling."""
    width, height = _dimensions(client_size, "Client")
    if type(scale) is not int or scale not in (1, 2):
        raise ImageFrameError("Frame scale must be integer 1 or 2.")
    if type(png) is not bytes or not png or len(png) > MAX_PNG_BYTES:
        raise ImageFrameError("Frame must be nonempty PNG bytes within the size bound.")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(png)) as source:
                if source.format != "PNG":
                    raise ImageFrameError("The frame is not a PNG image.")
                actual = _dimensions(source.size, "Image")
                if actual != (width, height):
                    raise ImageFrameError("PNG geometry does not match the actual game client.")
                if getattr(source, "n_frames", 1) != 1:
                    raise ImageFrameError("An observation must contain one still PNG frame.")
                source.verify()
            # verify() checks the container, while load() checks decompression.
            with Image.open(io.BytesIO(png)) as source:
                source.load()
                image = source.convert("RGB")
    except ImageFrameError:
        raise
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise ImageFrameError("The PNG frame could not be completely decoded.") from exc

    if scale == 1:
        return PreparedFrame(png=png, width=width, height=height, image=image)
    # Ceiling keeps an odd final row/column within the resized image geometry.
    size = ((width + 1) // 2, (height + 1) // 2)
    reduced = image.resize(size, resample=Image.Resampling.NEAREST)
    output = io.BytesIO()
    reduced.save(output, format="PNG")
    return PreparedFrame(png=output.getvalue(), width=size[0], height=size[1], image=reduced)


def _frame_image(frame):
    if not isinstance(frame, PreparedFrame):
        raise ImageFrameError("Comparison requires prepared frames.")
    size = _dimensions((frame.width, frame.height), "Prepared frame")
    if not isinstance(frame.image, Image.Image) or frame.image.mode != "RGB" or frame.image.size != size:
        raise ImageFrameError("Prepared frame metadata and RGB image geometry disagree.")
    return frame.image


def changed_fraction(first: PreparedFrame, second: PreparedFrame) -> float:
    """Fraction of pixels with any RGB channel changing by more than 8 levels.

    This measures visual difference only. A stable image is not evidence that
    a game has finished animating, or proof that a capture is fresh.
    """
    image_a, image_b = _frame_image(first), _frame_image(second)
    if image_a.size != image_b.size:
        raise ImageFrameError("Cannot compare frames with different geometry.")
    red, green, blue = ImageChops.difference(image_a, image_b).split()
    maximum = ImageChops.lighter(ImageChops.lighter(red, green), blue)
    histogram = maximum.histogram()
    changed = sum(histogram[CHANGE_TOLERANCE + 1:])
    return changed / (first.width * first.height)
