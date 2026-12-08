from __future__ import annotations

import base64
import asyncio
import io
import json
from types import SimpleNamespace

import httpx
import pytest
from PIL import Image
from pydantic import ValidationError

from member_b.models import DishCandidate, VisionResponse
from member_b.preprocessing import prepare_image
from member_b.recognition import DEFAULT_MODEL, FoodRecognizer, REQUEST_TIMEOUT_MS


@pytest.fixture
def prepared():
    image = Image.new("RGB", (128, 128), "#d9ae74")
    out = io.BytesIO()
    image.save(out, format="PNG")
    return prepare_image(out.getvalue())


@pytest.fixture(autouse=True)
def no_real_keys(monkeypatch):
    for name in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "GEMINI_VISION_MODEL", "GEMINI_MODEL"):
        monkeypatch.delenv(name, raising=False)


def vision_payload(**overrides):
    payload = {
        "image_is_food": True,
        "can_identify": True,
        "dishes": [{"name": " White rice ", "alternatives": [], "visual_notes": "Visible white rice grains", "estimated_grams": 150}],
        "message": "The meal is visible.",
    }
    payload.update(overrides)
    return payload


class FakeClient:
    """An explicit test double, never exposed in the actual application."""

    def __init__(self, text=None, error=None):
        self.text = text
        self.error = error
        self.calls = []
        self.closed = False
        self.models = self

    def generate_content(self, **kwargs):
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        return SimpleNamespace(text=self.text)

    def close(self):
        self.closed = True


def test_missing_key_does_not_make_up_a_result(prepared):
    recognizer = FoodRecognizer()
    assert not recognizer.is_configured
    result = recognizer.recognize(prepared)
    assert result.status == "error"
    assert result.error_code == "missing_api_key"
    assert not result.dishes
    assert not result.retryable


def test_valid_candidates_require_confirmation_and_keep_injected_client_open(prepared):
    client = FakeClient(json.dumps(vision_payload()))
    result = FoodRecognizer(client=client).recognize(prepared)
    assert result.status == "ok"
    assert result.dishes[0].name == "White rice"
    assert result.dishes[0].name_zh == "白飯"
    assert result.requires_confirmation
    assert result.model == DEFAULT_MODEL
    assert len(client.calls) == 1
    assert not client.closed
    assert "grams" not in result.dishes[0].model_dump()
    assert result.dishes[0].estimated_grams == 150


def test_separate_food_weight_estimates_remain_unconfirmed(prepared):
    payload = vision_payload(dishes=[
        {"name": "Egg", "estimated_grams": 60},
        {"name": "Pork", "estimated_grams": 100},
        {"name": "Chicken", "estimated_grams": 200},
    ])
    result = FoodRecognizer(client=FakeClient(json.dumps(payload))).recognize(prepared)
    assert result.status == "ok"
    assert [(food.name, food.estimated_grams) for food in result.dishes] == [("Egg", 60), ("Pork", 100), ("Chicken", 200)]
    assert [food.name_zh for food in result.dishes] == ["蛋", "豬肉", "雞肉"]
    assert result.requires_confirmation
    assert "photo estimates" in result.message and "not measured" in result.message
    assert "total_grams" not in result.model_dump()
    assert all("grams" not in food.model_dump() for food in result.dishes)


@pytest.mark.parametrize("weight", [1, 60, 100.5, 200.0, None])
def test_estimated_grams_accepts_positive_finite_numbers_or_unknown(weight):
    candidate = DishCandidate(name="Egg", estimated_grams=weight)
    assert candidate.estimated_grams == weight


@pytest.mark.parametrize("weight", [True, False, "60", "60g", "", 0, -1, float("nan"), float("inf"), float("-inf"), [], {}])
def test_estimated_grams_rejects_invalid_weights_in_direct_contract(weight):
    with pytest.raises(ValidationError):
        DishCandidate(name="Egg", estimated_grams=weight)


@pytest.mark.parametrize("weight", [True, False, "60", "60g", "", 0, -1, float("nan"), float("inf"), float("-inf"), [], {}])
def test_invalid_weight_from_provider_is_not_exposed_as_food_result(prepared, weight):
    payload = vision_payload(dishes=[{"name": "Egg", "estimated_grams": weight}])
    result = FoodRecognizer(client=FakeClient(json.dumps(payload))).recognize(prepared)
    assert result.status == "error"
    assert result.error_code == "invalid_response"
    assert not result.dishes


def test_unknown_ingredient_weight_requires_manual_review(prepared):
    payload = vision_payload(dishes=[{"name": "Pork", "estimated_grams": None}])
    result = FoodRecognizer(client=FakeClient(json.dumps(payload))).recognize(prepared)
    assert result.status == "uncertain"
    assert result.dishes[0].estimated_grams is None
    assert result.requires_confirmation


def test_unknown_ingredient_translation_arrives_in_the_same_provider_call(prepared):
    client = FakeClient(json.dumps(vision_payload(dishes=[{
        "name": "Amaranth seeds", "name_zh": "莧籽", "estimated_grams": 20,
    }])))
    result = FoodRecognizer(client=client).recognize(prepared)
    assert result.status == "ok"
    assert result.dishes[0].name == "Amaranth seeds"
    assert result.dishes[0].name_zh == "莧籽"
    assert len(client.calls) == 1
    assert "Traditional Chinese" in client.calls[0]["contents"][0]
    assert "database_name" not in result.dishes[0].model_dump()


@pytest.mark.parametrize("name,name_zh", [
    ("Amaranth seeds", None), ("Amaranth seeds", "Amaranth seeds"),
    ("Egg", "豬肉"), ("Chicken breast", "雞肉"),
])
def test_missing_or_conflicting_translation_requires_manual_review(prepared, name, name_zh):
    result = FoodRecognizer(client=FakeClient(json.dumps(vision_payload(dishes=[{
        "name": name, "name_zh": name_zh, "estimated_grams": 60,
    }])))).recognize(prepared)
    assert result.status == "uncertain"
    assert result.dishes == []
    assert result.error_code is None
    assert "English and Traditional Chinese" in result.message
    assert result.requires_confirmation


def test_model_chinese_synonyms_use_the_same_local_mapping(prepared):
    result = FoodRecognizer(client=FakeClient(json.dumps(vision_payload(dishes=[
        {"name": "Fish", "name_zh": "魚", "estimated_grams": 100},
        {"name": "Broccoli", "name_zh": "綠花椰菜", "estimated_grams": 50},
    ])))).recognize(prepared)
    assert result.status == "ok"
    assert [candidate.name_zh for candidate in result.dishes] == ["魚肉", "青花菜"]


@pytest.mark.parametrize("recipe", ["Egg fried rice", "Chicken curry", "Salad"])
def test_mixed_dish_cannot_be_returned_as_one_ingredient_or_partial_meal(prepared, recipe):
    payload = vision_payload(dishes=[
        {"name": "Egg", "estimated_grams": 60},
        {"name": recipe, "estimated_grams": 300},
    ])
    result = FoodRecognizer(client=FakeClient(json.dumps(payload))).recognize(prepared)
    assert result.status == "uncertain"
    assert result.dishes == []
    assert result.error_code is None
    assert "separate the visible ingredients manually" in result.message
    assert "each ingredient's own weight" in result.message
    assert result.requires_confirmation


@pytest.mark.parametrize("name,canonical", [("Scrambled eggs", "Egg"), ("Grilled chicken", "Chicken")])
def test_common_single_ingredient_aliases_use_shared_canonical_names(prepared, name, canonical):
    payload = vision_payload(dishes=[{"name": name, "estimated_grams": 100}])
    result = FoodRecognizer(client=FakeClient(json.dumps(payload))).recognize(prepared)
    assert result.status == "ok"
    assert result.dishes[0].name == canonical
    assert result.dishes[0].estimated_grams == 100


def test_identifiable_ingredient_specificity_is_preserved(prepared):
    names = ["Brown rice", "White rice", "Chicken breast", "Salmon"]
    payload = vision_payload(dishes=[{"name": name, "estimated_grams": 100} for name in names])
    result = FoodRecognizer(client=FakeClient(json.dumps(payload))).recognize(prepared)
    assert result.status == "ok"
    assert [ingredient.name for ingredient in result.dishes] == names


def test_alternatives_exclude_recipes_and_repeated_ingredient_aliases(prepared):
    payload = vision_payload(dishes=[{
        "name": "Egg", "estimated_grams": 60,
        "alternatives": ["Boiled eggs", "Tofu", "Chicken curry", "tofu", "Egg fried rice"],
    }])
    result = FoodRecognizer(client=FakeClient(json.dumps(payload))).recognize(prepared)
    assert result.status == "ok"
    assert result.dishes[0].alternatives == ["Tofu"]


def test_alias_normalization_happens_before_duplicate_weight_check(prepared):
    payload = vision_payload(dishes=[{"name": "Fried egg", "estimated_grams": 60}, {"name": "Egg", "estimated_grams": 60}])
    result = FoodRecognizer(client=FakeClient(json.dumps(payload))).recognize(prepared)
    assert result.error_code == "invalid_response"
    assert result.dishes == []


def test_duplicate_food_names_are_rejected_before_weight_can_be_double_counted(prepared):
    payload = vision_payload(dishes=[{"name": "Egg", "estimated_grams": 60}, {"name": " Egg ", "estimated_grams": 60}])
    result = FoodRecognizer(client=FakeClient(json.dumps(payload))).recognize(prepared)
    assert result.error_code == "invalid_response"
    assert not result.dishes


def test_response_schema_marks_weight_as_optional_numeric_estimate():
    schema = VisionResponse.model_json_schema()
    dish_schema = schema["$defs"]["DishCandidate"]
    weight_schema = dish_schema["properties"]["estimated_grams"]
    assert {option["type"] for option in weight_schema["anyOf"]} == {"number", "null"}
    assert next(option for option in weight_schema["anyOf"] if option["type"] == "number")["exclusiveMinimum"] == 0
    assert "estimated_grams" not in dish_schema["required"]
    assert "total_grams" not in schema["properties"]
    translation = dish_schema["properties"]["name_zh"]
    assert {option["type"] for option in translation["anyOf"]} == {"string", "null"}
    assert "name_zh" not in dish_schema["required"]
    assert "database_name" not in dish_schema["properties"]


@pytest.mark.parametrize("payload,status", [
    (vision_payload(image_is_food=False, can_identify=False, dishes=[]), "no_food"),
    (vision_payload(can_identify=False), "uncertain"),
    (vision_payload(can_identify=False, dishes=[]), "uncertain"),
])
def test_classification_states(prepared, payload, status):
    result = FoodRecognizer(client=FakeClient(json.dumps(payload))).recognize(prepared)
    assert result.status == status
    assert result.error_code is None


@pytest.mark.parametrize("payload", [
    {"unexpected": "shape"},
    vision_payload(image_is_food=False),
    vision_payload(dishes=[]),
    vision_payload(image_is_food="true"),
    vision_payload(dishes=[{"name": "", "alternatives": []}]),
    vision_payload(dishes=[{"name": "White rice", "grams": 100}]),
    vision_payload(dishes=[{"name": "Rice"}] * 21),
    vision_payload(dishes=[{"name": "Rice", "alternatives": ["A", "B", "C", "D", "E", "F"]}]),
    vision_payload(total_grams=360),
])
def test_invalid_or_inconsistent_schema_is_rejected(prepared, payload):
    result = FoodRecognizer(client=FakeClient(json.dumps(payload))).recognize(prepared)
    assert result.status == "error"
    assert result.error_code == "invalid_response"
    assert not result.dishes


@pytest.mark.parametrize("text,error_code", [(None, "empty_response"), ("", "empty_response"), ("not json", "invalid_response"), ("x" * 30_001, "invalid_response")])
def test_empty_or_malformed_model_output(prepared, text, error_code):
    result = FoodRecognizer(client=FakeClient(text)).recognize(prepared)
    assert result.error_code == error_code
    assert not result.dishes


class ProviderError(Exception):
    def __init__(self, code):
        self.code = code
        super().__init__("private-key-value and confidential-provider-detail")


@pytest.mark.parametrize("code,expected,retryable", [(401, "authentication_failed", False), (403, "authentication_failed", False), (404, "model_unavailable", False), (429, "rate_limited", True), (503, "upstream_error", True), (400, "request_rejected", False)])
def test_provider_errors_are_typed_without_leaking_raw_details(prepared, code, expected, retryable):
    client = FakeClient(error=ProviderError(code))
    result = FoodRecognizer(client=client).recognize(prepared)
    assert result.error_code == expected
    assert result.retryable is retryable
    assert "private-key" not in result.model_dump_json()
    assert "confidential" not in result.model_dump_json()
    assert len(client.calls) == 1


@pytest.mark.parametrize("error,expected", [(httpx.ReadTimeout("private transport detail"), "timeout"), (httpx.ConnectError("private address"), "network_error"), (RuntimeError("secret"), "service_error")])
def test_transport_errors_do_not_raise_into_ui(prepared, error, expected):
    result = FoodRecognizer(client=FakeClient(error=error)).recognize(prepared)
    assert result.error_code == expected
    assert "private" not in result.message and "secret" not in result.message


def test_environment_config_and_explicit_overrides(monkeypatch):
    monkeypatch.setenv("GOOGLE_API_KEY", "test-only-fallback")
    monkeypatch.setenv("GEMINI_MODEL", "fallback-model")
    assert FoodRecognizer().is_configured
    assert FoodRecognizer().model == "fallback-model"
    monkeypatch.setenv("GEMINI_VISION_MODEL", "vision-model")
    assert FoodRecognizer().model == "vision-model"
    assert FoodRecognizer(model="explicit-model").model == "explicit-model"


def test_whitespace_environment_values_do_not_hide_valid_fallbacks(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "   ")
    monkeypatch.setenv("GOOGLE_API_KEY", "unit-test-fallback")
    monkeypatch.setenv("GEMINI_VISION_MODEL", "  ")
    monkeypatch.setenv("GEMINI_MODEL", "fallback-model")
    assert FoodRecognizer().is_configured
    assert FoodRecognizer().model == "fallback-model"


def test_sdk_invalid_key_reason_is_an_authentication_error(prepared):
    from google.genai import errors

    error = errors.ClientError(400, {"error": {"code": 400, "status": "INVALID_ARGUMENT", "message": "unit-test secret detail", "details": [{"reason": "API_KEY_INVALID"}]}})
    result = FoodRecognizer(client=FakeClient(error=error)).recognize(prepared)
    assert result.error_code == "authentication_failed"
    assert "secret" not in result.message


def test_invalid_model_configuration_never_calls_provider(prepared):
    client = FakeClient(json.dumps(vision_payload()))
    result = FoodRecognizer(model="https://example.invalid/models", client=client).recognize(prepared)
    assert result.error_code == "invalid_model"
    assert client.calls == []


def test_owned_client_uses_timeout_no_retries_and_closes_on_failure(prepared, monkeypatch):
    from google import genai

    client = FakeClient(error=httpx.ReadTimeout("test timeout"))
    settings = {}

    def create_client(**kwargs):
        settings.update(kwargs)
        return client

    monkeypatch.setattr(genai, "Client", create_client)
    result = FoodRecognizer(api_key="unit-test-key").recognize(prepared)
    assert result.error_code == "timeout"
    assert settings["http_options"].timeout == REQUEST_TIMEOUT_MS
    assert settings["http_options"].retry_options.attempts == 1
    assert settings["vertexai"] is False
    assert client.closed
    assert len(client.calls) == 1


def test_actual_sdk_request_encoding_and_structured_response_with_mock_transport(prepared):
    """Exercise the real installed Google SDK without a network call or API key."""
    from google import genai
    from google.genai import types

    requests = []

    def handle(request):
        requests.append(request)
        body = json.loads(request.content)
        parts = [part for content in body["contents"] for part in content["parts"]]
        image_parts = [part["inlineData"] for part in parts if "inlineData" in part]
        assert len(image_parts) == 1
        assert image_parts[0]["mimeType"] == "image/jpeg"
        assert base64.urlsafe_b64decode(image_parts[0]["data"]) == prepared.jpeg_bytes
        assert body["generationConfig"]["responseMimeType"] == "application/json"
        assert body["generationConfig"]["responseJsonSchema"]["type"] == "object"
        assert body["generationConfig"]["maxOutputTokens"] == 4096
        dish_schema = body["generationConfig"]["responseJsonSchema"]["$defs"]["DishCandidate"]
        assert "estimated_grams" in dish_schema["properties"]
        payload = vision_payload(dishes=[{"name": "White rice", "estimated_grams": 150}])
        return httpx.Response(200, json={"candidates": [{"content": {"role": "model", "parts": [{"text": json.dumps(payload)}]}, "finishReason": "STOP"}]})

    # Both SDK transports are mocked so this test never depends on a host proxy
    # or opens a real connection, including SDK asynchronous initialization.
    transport = httpx.MockTransport(handle)
    http_client = httpx.Client(transport=transport)
    async_client = httpx.AsyncClient(transport=transport)
    client = genai.Client(api_key="unit-test-key", vertexai=False, http_options=types.HttpOptions(httpx_client=http_client, httpx_async_client=async_client, retry_options=types.HttpRetryOptions(attempts=1)))
    try:
        result = FoodRecognizer(client=client).recognize(prepared)
        assert result.status == "ok"
        assert result.dishes[0].name == "White rice"
        assert result.dishes[0].estimated_grams == 150
        assert len(requests) == 1
        assert not http_client.is_closed
    finally:
        client.close()
        asyncio.run(async_client.aclose())
