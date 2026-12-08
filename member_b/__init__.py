"""給組員的入口：照片用 recognize_food，確認後的食物用 build_meal。"""

from .integration import build_meal

__all__ = ["recognize_food", "build_meal"]


def recognize_food(
    image_bytes: bytes, *, api_key: str | None = None, model: str | None = None,
) -> dict:
    """照片 bytes → 英文食物候選與 estimated_grams；尚未經使用者確認。

    只在呼叫時處理照片及連線，不會啟動畫面。金鑰可由參數或環境變數提供。
    先看 status：ok / uncertain 可供確認；no_food / error 顯示 message。
    """
    from .models import RecognitionResult
    from .preprocessing import ImageValidationError, prepare_image
    from .recognition import FoodRecognizer

    recognizer = FoodRecognizer(api_key=api_key, model=model)
    try:
        image = prepare_image(image_bytes)
    except ImageValidationError as error:
        return RecognitionResult(
            status="error", message=str(error), error_code="invalid_image",
            model=recognizer.model,
        ).model_dump(mode="json")
    return recognizer.recognize(image).model_dump(mode="json")
