from __future__ import annotations

import io
import struct
import zlib

import pytest
from PIL import Image, ImageDraw

from member_b.preprocessing import ImageValidationError, MAX_INPUT_BYTES, prepare_image


def photo(size=(640, 480), *, image_format="PNG", exif=None):
    image = Image.new("RGB", size, "#e9dfcd")
    draw = ImageDraw.Draw(image)
    draw.rectangle((size[0] // 4, size[1] // 4, size[0] * 3 // 4, size[1] * 3 // 4), fill="#43783a")
    out = io.BytesIO()
    kwargs = {"exif": exif} if exif is not None else {}
    image.save(out, format=image_format, **kwargs)
    return out.getvalue()


def test_downscales_without_changing_aspect_ratio_and_produces_jpeg():
    result = prepare_image(photo((2000, 1000)), max_dimension=1000)
    assert (result.width, result.height) == (1000, 500)
    assert (result.original_width, result.original_height) == (2000, 1000)
    assert result.jpeg_bytes.startswith(b"\xff\xd8")
    with Image.open(io.BytesIO(result.jpeg_bytes)) as image:
        assert image.format == "JPEG"
        assert image.mode == "RGB"
        assert image.size == (1000, 500)


def test_never_upscales_and_fingerprint_is_deterministic():
    raw = photo((200, 100))
    result = prepare_image(raw)
    assert (result.width, result.height) == (200, 100)
    assert result.fingerprint == prepare_image(raw).fingerprint
    assert len(result.fingerprint) == 64


def test_exif_orientation_is_applied_and_metadata_is_removed():
    exif = Image.Exif()
    exif[274] = 6
    exif[270] = "Synthetic metadata that should not leave the device"
    result = prepare_image(photo((400, 200), image_format="JPEG", exif=exif))
    assert (result.width, result.height) == (200, 400)
    assert "Applied the photo orientation" in result.adjustments
    with Image.open(io.BytesIO(result.jpeg_bytes)) as image:
        assert not image.getexif()
        assert "exif" not in image.info


def test_rotation_then_normalized_crop():
    result = prepare_image(photo((400, 200)), rotation=90, crop=(0, 0.25, 1, 0.75))
    assert (result.width, result.height) == (200, 200)
    assert "Rotated 90 degrees clockwise" in result.adjustments
    assert "Applied the selected crop" in result.adjustments


@pytest.mark.parametrize("crop", [(0.8, 0, 0.2, 1), (-0.1, 0, 1, 1), (0, 0, 1.1, 1), (0, 0, float("nan"), 1), (0, 0, 1), (False, 0, 1, 1)])
def test_rejects_invalid_crop(crop):
    with pytest.raises(ImageValidationError):
        prepare_image(photo(), crop=crop)


def test_rejects_crop_that_cannot_retain_usable_detail():
    with pytest.raises(ImageValidationError, match="crop is too small"):
        prepare_image(photo(), crop=(0, 0, 0.001, 0.001))


@pytest.mark.parametrize("data", [b"", b"not an image", b"\xff\xd8truncated", None, "photo"])
def test_rejects_missing_or_corrupt_image(data):
    with pytest.raises(ImageValidationError):
        prepare_image(data)


def test_rejects_oversize_bytes_before_decode():
    with pytest.raises(ImageValidationError, match="10 MB"):
        prepare_image(b"x" * (MAX_INPUT_BYTES + 1))


def test_memoryview_limit_counts_bytes_not_first_dimension():
    data = memoryview(b"x" * (MAX_INPUT_BYTES + 1)).cast("B", shape=(1, MAX_INPUT_BYTES + 1))
    with pytest.raises(ImageValidationError, match="10 MB"):
        prepare_image(data)


def test_rejects_large_pixel_header_before_decoding_pixels():
    raw = bytearray(photo((64, 64)))
    raw[16:24] = struct.pack(">II", 5000, 5000)
    raw[29:33] = struct.pack(">I", zlib.crc32(raw[12:29]) & 0xFFFFFFFF)
    with pytest.raises(ImageValidationError, match="20 million"):
        prepare_image(bytes(raw))


def test_rejects_unsupported_or_tiny_images():
    with pytest.raises(ImageValidationError, match="JPG"):
        prepare_image(photo(image_format="BMP"))
    with pytest.raises(ImageValidationError, match="too small"):
        prepare_image(photo((16, 16)))


def test_transparent_pixels_are_composited_over_white():
    raw = io.BytesIO()
    Image.new("RGBA", (64, 64), (255, 0, 0, 0)).save(raw, format="PNG")
    result = prepare_image(raw.getvalue())
    with Image.open(io.BytesIO(result.jpeg_bytes)) as image:
        assert min(image.getpixel((32, 32))) >= 250


def test_optional_brightness_adjustment_is_explicit_and_changes_pixels():
    raw = photo()
    plain = prepare_image(raw)
    adjusted = prepare_image(raw, enhance_brightness=True)
    assert plain.fingerprint != adjusted.fingerprint
    assert not any("local contrast" in step for step in plain.adjustments)
    assert any("local contrast" in step for step in adjusted.adjustments)


def test_dark_blurry_image_generates_advice_without_inventing_content():
    raw = io.BytesIO()
    Image.new("RGB", (300, 300), (10, 10, 10)).save(raw, format="PNG")
    result = prepare_image(raw.getvalue())
    assert any("too dark" in warning for warning in result.warnings)
    assert any("blurry" in warning for warning in result.warnings)
    assert not hasattr(result, "dishes")


@pytest.mark.parametrize("rotation", [45, True, "90", 90.0])
def test_rejects_unsupported_rotation(rotation):
    with pytest.raises(ImageValidationError, match="Rotation"):
        prepare_image(photo(), rotation=rotation)


@pytest.mark.parametrize("dimension", [0, 100, 5000, True, 1280.5])
def test_rejects_invalid_resize_setting(dimension):
    with pytest.raises(ImageValidationError, match="maximum edge"):
        prepare_image(photo(), max_dimension=dimension)


def test_rejects_non_boolean_brightness_setting():
    with pytest.raises(ImageValidationError, match="Brightness"):
        prepare_image(photo(), enhance_brightness="yes")
