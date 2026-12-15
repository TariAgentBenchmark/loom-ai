from io import BytesIO

import pytest
from PIL import Image

from app.services.ai_client.apyi_gemini_client import ApyiGeminiClient
from app.services.ai_client.image_utils import ImageProcessingUtils


def _build_png_bytes() -> bytes:
    image = Image.new("RGB", (1, 1), color="white")
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


@pytest.mark.asyncio
async def test_generate_image_preview_uses_overridden_model_endpoint(monkeypatch):
    client = ApyiGeminiClient()
    captured = {}

    async def fake_make_request(method, endpoint, data):
        captured["method"] = method
        captured["endpoint"] = endpoint
        captured["data"] = data
        return {"ok": True}

    monkeypatch.setattr(client, "_make_request", fake_make_request)

    result = await client.generate_image_preview(
        image_bytes=_build_png_bytes(),
        prompt="test prompt",
        mime_type="image/png",
        aspect_ratio="1:1",
        resolution="4K",
        model_name="gemini-3-pro-image-preview",
    )

    assert result == {"ok": True}
    assert captured["method"] == "POST"
    assert captured["endpoint"] == "/v1beta/models/gemini-3-pro-image-preview:generateContent"
    assert captured["data"]["generationConfig"]["imageConfig"] == {
        "aspectRatio": "1:1",
        "image_size": "4K",
    }


@pytest.mark.asyncio
async def test_process_image_uses_apyi_banana1_endpoint(monkeypatch):
    client = ApyiGeminiClient()
    captured = {}

    async def fake_make_request(method, endpoint, data):
        captured.update(method=method, endpoint=endpoint, data=data)
        return {"ok": True}

    monkeypatch.setattr(client, "_make_request", fake_make_request)

    result = await client.process_image(
        image_bytes=_build_png_bytes(),
        prompt="old combined detail prompt",
        mime_type="image/png",
        aspect_ratio="1:1",
    )

    assert result == {"ok": True}
    assert captured["method"] == "POST"
    assert captured["endpoint"] == (
        "/v1beta/models/gemini-2.5-flash-image:generateContent"
    )
    assert captured["data"]["contents"][0]["parts"][0] == {
        "text": "old combined detail prompt"
    }
    assert captured["data"]["generationConfig"] == {
        "responseModalities": ["IMAGE"],
        "imageConfig": {"aspectRatio": "1:1"},
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["general_2", "positioning", "fine", "combined_detail"])
async def test_removed_direct_modes_cannot_fall_back_to_apyi(mode):
    utils = ImageProcessingUtils.__new__(ImageProcessingUtils)
    with pytest.raises(ValueError, match="仅支持牛仔提花"):
        await utils.extract_pattern(_build_png_bytes(), {"pattern_type": mode})
