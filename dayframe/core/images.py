"""Image validation and preparation for the vision model."""
from __future__ import annotations

import base64
import io
from dataclasses import dataclass

from PIL import Image, ImageOps, UnidentifiedImageError

from dayframe.config import ALLOWED_IMAGE_TYPES, MAX_UPLOAD_MB

MAX_EDGE = 1568  # Claude's recommended long edge; larger images are downscaled server-side anyway
MIN_EDGE = 300


class ImageError(ValueError):
    pass


@dataclass
class PreparedImage:
    name: str
    media_type: str
    data_b64: str
    width: int
    height: int
    warnings: list[str]


def prepare(name: str, raw: bytes) -> PreparedImage:
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext not in ALLOWED_IMAGE_TYPES:
        raise ImageError(f"{name}: only JPG, JPEG and PNG are supported")
    if len(raw) > MAX_UPLOAD_MB * 1024 * 1024:
        raise ImageError(f"{name}: larger than {MAX_UPLOAD_MB} MB")
    try:
        img = Image.open(io.BytesIO(raw))
        img.verify()
        img = Image.open(io.BytesIO(raw))
    except (UnidentifiedImageError, OSError) as exc:
        raise ImageError(f"{name}: not a readable image ({exc.__class__.__name__})") from exc
    if img.format not in ("JPEG", "PNG"):
        raise ImageError(f"{name}: file content is {img.format}, not JPG/PNG")

    img = ImageOps.exif_transpose(img).convert("RGB")
    warnings = []
    if min(img.size) < MIN_EDGE:
        warnings.append(f"{name} is low resolution ({img.width}×{img.height}); extraction may be unreliable")
    img.thumbnail((MAX_EDGE, MAX_EDGE))
    gray = img.convert("L")
    lo, hi = gray.getextrema()
    if hi - lo < 60:
        warnings.append(f"{name} has very low contrast; handwriting may be misread")
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=88)
    return PreparedImage(
        name=name,
        media_type="image/jpeg",
        data_b64=base64.standard_b64encode(buf.getvalue()).decode(),
        width=img.width,
        height=img.height,
        warnings=warnings,
    )
