"""Validate a photo, orient it, then apply explicit OpenCV preprocessing.

All work is in memory. Encoding a fresh JPEG removes EXIF/GPS metadata before
the photo can be passed to an external vision provider.
"""

from __future__ import annotations

import hashlib
import io
import math
import warnings
from dataclasses import dataclass
from numbers import Real

import cv2
import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

MAX_INPUT_BYTES = 10 * 1024 * 1024
MAX_PIXELS = 20_000_000
MIN_DIMENSION = 32
SUPPORTED_FORMATS = {"JPEG", "PNG", "WEBP"}


class ImageValidationError(ValueError):
    """A user-safe image or preprocessing validation error."""


@dataclass(frozen=True)
class PreparedImage:
    jpeg_bytes: bytes
    width: int
    height: int
    original_width: int
    original_height: int
    warnings: list[str]
    adjustments: list[str]
    fingerprint: str


def _validated_crop(crop: tuple[float, float, float, float] | None) -> tuple[float, float, float, float] | None:
    if crop is None:
        return None
    if not isinstance(crop, (tuple, list)) or len(crop) != 4:
        raise ImageValidationError("裁切範圍需要左、上、右、下四個比例。")
    if any(isinstance(v, bool) or not isinstance(v, Real) or not math.isfinite(v) for v in crop):
        raise ImageValidationError("裁切比例必須是 0 到 1 之間的數字。")
    left, top, right, bottom = (float(v) for v in crop)
    if not (0 <= left < right <= 1 and 0 <= top < bottom <= 1):
        raise ImageValidationError("裁切範圍無效，請保留有寬度和高度的餐點區域。")
    return left, top, right, bottom


def _decode_rgb(data: bytes) -> tuple[np.ndarray, tuple[int, int], list[str]]:
    """Check the real file format and pixel count before allocating RGB pixels."""
    adjustments: list[str] = []
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data)) as source:
                if source.format not in SUPPORTED_FORMATS:
                    raise ImageValidationError("請上傳 JPG、PNG 或 WebP 格式的照片。")
                original_size = source.size
                if source.width * source.height > MAX_PIXELS:
                    raise ImageValidationError("照片解析度超過 2,000 萬像素，請先縮小圖片。")
                if min(source.size) < MIN_DIMENSION:
                    raise ImageValidationError("照片尺寸太小，請重新拍攝較清楚的照片。")
                if getattr(source, "n_frames", 1) != 1:
                    raise ImageValidationError("請上傳單張照片，不支援動態圖片。")
                orientation = source.getexif().get(274, 1)
                source.load()  # Detect corrupt/truncated data before using pixels.
                oriented = ImageOps.exif_transpose(source)
                if orientation not in (None, 1):
                    adjustments.append("依照片方向自動轉正")
                if "A" in oriented.getbands() or "transparency" in oriented.info:
                    rgba = oriented.convert("RGBA")
                    background = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
                    rgb_image = Image.alpha_composite(background, rgba).convert("RGB")
                    adjustments.append("透明背景轉為白色")
                else:
                    rgb_image = oriented.convert("RGB")
                return np.array(rgb_image), original_size, adjustments
    except ImageValidationError:
        raise
    except (Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise ImageValidationError("照片解析度過大，請先縮小圖片。") from None
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError):
        raise ImageValidationError("無法讀取這張照片，請重新拍攝或改用 JPG、PNG、WebP。") from None


def _transform_pixels(
    pixels: np.ndarray,
    rotation: int,
    crop: tuple[float, float, float, float] | None,
    max_dimension: int,
) -> tuple[np.ndarray, list[str]]:
    """Rotate, crop only when requested, and downscale without stretching."""
    adjustments: list[str] = []
    rotations = {
        90: cv2.ROTATE_90_CLOCKWISE,
        180: cv2.ROTATE_180,
        270: cv2.ROTATE_90_COUNTERCLOCKWISE,
    }
    if rotation:
        pixels = cv2.rotate(pixels, rotations[rotation])
        adjustments.append(f"順時針旋轉 {rotation} 度")
    if crop is not None:
        height, width = pixels.shape[:2]
        left, top, right, bottom = crop
        x0, y0 = round(left * width), round(top * height)
        x1, y1 = round(right * width), round(bottom * height)
        if min(x1 - x0, y1 - y0) < MIN_DIMENSION:
            raise ImageValidationError("裁切區域太小，請保留完整餐點。")
        pixels = pixels[y0:y1, x0:x1]
        adjustments.append("依指定範圍裁切")
    height, width = pixels.shape[:2]
    if max(height, width) > max_dimension:
        scale = max_dimension / max(height, width)
        target = (max(1, round(width * scale)), max(1, round(height * scale)))
        pixels = cv2.resize(pixels, target, interpolation=cv2.INTER_AREA)
        adjustments.append(f"等比例縮圖至最長邊 {max_dimension} 像素")
    return pixels, adjustments


def _quality_warnings(pixels: np.ndarray) -> list[str]:
    """Give advisory photo tips; these heuristics do not classify the food."""
    tips: list[str] = []
    gray = cv2.cvtColor(pixels, cv2.COLOR_RGB2GRAY)
    brightness = float(gray.mean())
    blur_score = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    if brightness < 45:
        tips.append("照片可能偏暗，建議在光線充足的地方拍攝。")
    elif brightness > 235:
        tips.append("照片可能過亮，請確認食物細節仍看得清楚。")
    if blur_score < 25:
        tips.append("照片的細節可能不足或偏模糊，請確認餐點對焦清楚。")
    if min(pixels.shape[:2]) < 160:
        tips.append("照片較小，重新拍攝可能有助於辨識。")
    return tips


def _adjust_brightness(pixels: np.ndarray) -> np.ndarray:
    """Apply mild CLAHE to luminance while retaining the image color channels."""
    lab = cv2.cvtColor(pixels, cv2.COLOR_RGB2LAB)
    lab[:, :, 0] = cv2.createCLAHE(clipLimit=1.5, tileGridSize=(8, 8)).apply(lab[:, :, 0])
    return cv2.cvtColor(lab, cv2.COLOR_LAB2RGB)


def _encode_jpeg(pixels: np.ndarray) -> bytes:
    """Encode fresh pixels so original EXIF/GPS metadata is not transmitted."""
    bgr_pixels = cv2.cvtColor(pixels, cv2.COLOR_RGB2BGR)
    ok, encoded = cv2.imencode(".jpg", bgr_pixels, [cv2.IMWRITE_JPEG_QUALITY, 88])
    if not ok:
        raise ImageValidationError("照片處理失敗，請換一張照片再試。")
    return encoded.tobytes()


def prepare_image(
    data: bytes,
    *,
    max_dimension: int = 1280,
    enhance_brightness: bool = False,
    rotation: int = 0,
    crop: tuple[float, float, float, float] | None = None,
) -> PreparedImage:
    """Return a validated, metadata-free JPEG plus processing information.

    Input: JPEG, PNG or WebP bytes, at most 10 MB and 20 million pixels.
    Rotation is clockwise after EXIF orientation. A normalized crop uses
    (left, top, right, bottom) coordinates after rotation. Photos are only
    downscaled, never automatically cropped. No image or metadata is written
    to disk. Invalid data/settings raise user-safe ImageValidationError.
    """
    if not isinstance(data, (bytes, bytearray, memoryview)) or not data:
        raise ImageValidationError("請先拍照或上傳一張照片。")
    byte_count = data.nbytes if isinstance(data, memoryview) else len(data)
    if byte_count > MAX_INPUT_BYTES:
        raise ImageValidationError("照片超過 10 MB，請先縮小檔案後再上傳。")
    if isinstance(max_dimension, bool) or not isinstance(max_dimension, int) or not 128 <= max_dimension <= 4096:
        raise ImageValidationError("圖片最長邊設定必須介於 128 到 4096 像素。")
    if isinstance(rotation, bool) or not isinstance(rotation, int) or rotation not in (0, 90, 180, 270):
        raise ImageValidationError("旋轉角度必須為 0、90、180 或 270 度。")
    if not isinstance(enhance_brightness, bool):
        raise ImageValidationError("亮度調整設定必須是開啟或關閉。")
    crop = _validated_crop(crop)
    pixels, original_size, adjustments = _decode_rgb(bytes(data))

    try:
        pixels, transform_steps = _transform_pixels(pixels, rotation, crop, max_dimension)
        adjustments.extend(transform_steps)
        image_warnings = _quality_warnings(pixels)
        if enhance_brightness:
            pixels = _adjust_brightness(pixels)
            adjustments.append("OpenCV 亮度與局部對比調整")
        jpeg_bytes = _encode_jpeg(pixels)
    except ImageValidationError:
        raise
    except (cv2.error, ValueError, OverflowError):
        raise ImageValidationError("照片處理失敗，請換一張照片再試。") from None

    height, width = pixels.shape[:2]
    adjustments.append("轉成 JPEG 並移除照片中繼資料")
    return PreparedImage(
        jpeg_bytes=jpeg_bytes,
        width=width,
        height=height,
        original_width=original_size[0],
        original_height=original_size[1],
        warnings=image_warnings,
        adjustments=adjustments,
        fingerprint=hashlib.sha256(jpeg_bytes).hexdigest(),
    )
