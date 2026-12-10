"""Validate and preprocess a user-supplied photo before sending to Gemini."""
from io import BytesIO
from PIL import Image, ImageOps, UnidentifiedImageError

MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_IMAGE_PIXELS = 25_000_000
MAX_LONG_SIDE = 1600

class InvalidPhoto(ValueError):
    """Invalid image input."""


def preprocess_image(raw: bytes) -> bytes:
    if not isinstance(raw, bytes) or not raw:
        raise InvalidPhoto("請先拍照或上傳圖片")
    if len(raw) > MAX_FILE_BYTES:
        raise InvalidPhoto("圖片檔案超過 10 MB")
    try:
        with Image.open(BytesIO(raw)) as original:
            if original.width * original.height > MAX_IMAGE_PIXELS:
                raise InvalidPhoto("圖片解析度太高")
 photo = ImageOps.exif_transpose(original)
 photo.thumbnail((MAX_LONG_SIDE, MAX_LONG_SIDE), Image.Resampling.LANCZOS)
 rgba = photo.convert("RGBA")
 bg = Image.new("RGB", rgba.size, "white")
 bg.paste(rgba, mask=rgba.getchannel("A"))
 dest = BytesIO()
 bg.save(dest, "JPEG", quality=85, optimize=True)
            return dest.getvalue()
    except (OSError, UnidentifiedImageError, ValueError) as exc:
        if isinstance(exc, InvalidPhoto):
            raise
        raise InvalidPhoto("無法讀取圖片，請改用 JPG 或 PNG") from exc
