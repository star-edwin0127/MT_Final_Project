"""Run one real, explicitly requested Gemini recognition call from the terminal.

Usage from the repository root:
    python -m member_b.check_live path/to/meal.jpg

This command returns unconfirmed candidates. It never calls teammates' modules
or converts unknown portions into invented weights.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from dotenv import load_dotenv

from member_b.preprocessing import ImageValidationError, prepare_image
from member_b.recognition import FoodRecognizer


def main() -> int:
    """Read a local image, recognize it once, and return a useful process status."""
    parser = argparse.ArgumentParser(description="Recognize one meal photo and return unconfirmed food candidates.")
    parser.add_argument("image", type=Path, help="A JPG, PNG or WebP meal photo")
    parser.add_argument("--model", default=None, help="Override GEMINI_VISION_MODEL")
    args = parser.parse_args()

    load_dotenv(Path(__file__).with_name(".env"), override=False)

    try:
        # Bound the read before decoding, including for unexpectedly large files.
        with args.image.open("rb") as image_file:
            image_bytes = image_file.read(10 * 1024 * 1024 + 1)
        prepared = prepare_image(image_bytes)
    except OSError:
        print("Cannot open the photo. Check the file path and read permissions.")
        return 2
    except ImageValidationError as error:
        print(str(error))
        return 2

    result = FoodRecognizer(model=args.model).recognize(prepared)
    print(json.dumps(result.model_dump(), ensure_ascii=False, indent=2))
    return 1 if result.status == "error" else 0


if __name__ == "__main__":
    raise SystemExit(main())
