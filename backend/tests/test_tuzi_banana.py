import base64
import json
from decimal import Decimal
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from app.core.config import settings
from app.models.membership_package import ServicePriceVariant
from app.services.ai_client import tuzi_banana_client as module
from app.services.ai_client.ai_client import AIClient
from app.services.ai_client.exceptions import AIClientException
from app.services.ai_client.tuzi_banana_client import TuziBananaClient, _decode_result
from app.services.ai_route_catalog import PROMPT_EDIT_8K_ROUTE, UPSCALE_8K_ROUTE, task_route_keys
from app.services.membership_service import MembershipService
from app.services.service_pricing import resolve_pricing_key
from app.services.tuzi_banana_options import TRANSPARENT_PRESET, TUZI_UPSCALE_PROMPT
from PIL import Image, ImageDraw


def png(size, *, alpha=False):
    image = Image.new(
        "RGBA" if alpha else "RGB", size, (0, 90, 240, 255) if alpha else (0, 90, 240)
    )
    if alpha:
        ImageDraw.Draw(image).rectangle((0, 0, 32, 32), fill=(0, 0, 0, 0))
    with BytesIO() as buf:
        image.save(buf, format="PNG")
        return buf.getvalue()


def image_response(raw):
    return {
        "candidates": [
            {
                "content": {
                    "parts": [
                        {
                            "thought": True,
                            "inlineData": {
                                "mimeType": "image/png",
                                "data": "not-a-result",
                            },
                        },
                        {
                            "inlineData": {
                                "mimeType": "image/png",
                                "data": base64.b64encode(raw).decode(),
                            }
                        },
                    ]
                }
            }
        ]
    }


@pytest.mark.parametrize(
    ("resolution", "size"),
    [("2K", (2048, 2048)), ("4K", (4096, 4096)), ("8K", (8192, 8192))],
)
def test_native_pixels_and_transparency(resolution, size):
    raw = png(size, alpha=True)
    output, ext, width, height = _decode_result(
        json.dumps(image_response(raw)), resolution, True
    )
    assert (output, ext, (width, height)) == (raw, "png", size)


def test_wrong_size_or_opaque_output_is_not_delivered():
    raw = png((2048, 2048))
    message = json.dumps(image_response(raw))
    with pytest.raises(AIClientException, match="未返回所选 8K"):
        _decode_result(message, "8K", False)
    with pytest.raises(AIClientException, match="没有返回透明底 PNG"):
        _decode_result(message, "2K", True)


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", [False, True])
@pytest.mark.parametrize("dedicated_key", ["  ", " banana-only-key "])
async def test_native_http_uses_selected_size_two_images_and_never_retries(
    monkeypatch, failure, dedicated_key
):
    raw = png((2048, 2048), alpha=True)
    source = png((32, 32))
    monkeypatch.setattr(settings, "tuzi_base_url", "https://tuzi.test/")
    monkeypatch.setattr(settings, "tuzi_banana_api_key", dedicated_key)
    monkeypatch.setattr(settings, "tuzi_api_key", "fake-test-key")
    checkpoints = []
    posts = []

    def mock(request):
        posts.append(request)
        assert checkpoints == [{"status": "submitting"}]
        assert request.url.path == "/v1beta/models/gemini-nano-banana-3:generateContent"
        assert request.method == "POST"
        expected_key = "banana-only-key" if dedicated_key.strip() else "fake-test-key"
        assert request.headers["authorization"] == f"Bearer {expected_key}"
        body = json.loads(request.content)
        assert body["generationConfig"]["imageConfig"] == {
            "imageSize": "2K",
            "background": "TRANSPARENT",
        }
        parts = body["contents"][0]["parts"]
        assert parts[0]["text"] == TRANSPARENT_PRESET
        assert [part["inlineData"]["mimeType"] for part in parts[1:]] == [
            "image/png",
            "image/png",
        ]
        if failure:
            return httpx.Response(
                502, text="untrusted data that should not leak into logs"
            )
        return httpx.Response(200, json=image_response(raw))

    original_client = httpx.AsyncClient
    monkeypatch.setattr(
        module.httpx,
        "AsyncClient",
        lambda **kw: original_client(transport=httpx.MockTransport(mock), **kw),
    )

    async def run(name, fn, **_):
        assert name == "tuzi_banana"
        return await fn()

    monkeypatch.setattr(module.api_limiter, "run", run)
    save = AsyncMock(return_value="/files/results/transparent.png")
    monkeypatch.setattr(
        module, "FileService", lambda: SimpleNamespace(save_upload_file=save)
    )
    client = TuziBananaClient()
    if failure:
        with pytest.raises(AIClientException, match="502") as exc:
            await client.generate(
                [source, source],
                TRANSPARENT_PRESET,
                "2K",
                transparent=True,
                checkpoint=checkpoints.append,
            )
        assert not exc.value.response_body
        save.assert_not_awaited()
        with pytest.raises(AIClientException, match="未自动重发"):
            await client.generate(
                [source], TRANSPARENT_PRESET, "2K", state=checkpoints[-1]
            )
    else:
        assert (
            await client.generate(
                [source, source],
                TRANSPARENT_PRESET,
                "2K",
                transparent=True,
                checkpoint=checkpoints.append,
            )
            == "/files/results/transparent.png"
        )
        assert checkpoints[-1]["width"] == 2048
        assert (
            await client.generate(
                [source], TRANSPARENT_PRESET, "2K", state=checkpoints[-1]
            )
            == "/files/results/transparent.png"
        )
        assert save.await_args.args[0] == raw
        save.assert_awaited_once()
    assert len(posts) == 1


@pytest.mark.asyncio
async def test_slot_timeout_does_not_mark_paid_submission(monkeypatch):
    monkeypatch.setattr(settings, "tuzi_api_key", "fake-test-key")
    monkeypatch.setattr(module.api_limiter, "run", AsyncMock(side_effect=TimeoutError))
    client = TuziBananaClient()
    post = AsyncMock()
    monkeypatch.setattr(client, "_post", post)
    checkpoints = []
    with pytest.raises(AIClientException, match="尚未提交"):
        await client.generate([b"in"], "编辑图案", "8K", checkpoint=checkpoints.append)
    post.assert_not_awaited()
    assert not checkpoints


@pytest.mark.asyncio
async def test_selected_model_uses_edited_text_and_upscale_does_not_use_legacy_route():
    client = AIClient.__new__(AIClient)
    call = AsyncMock(return_value="/files/results/tuzi.png")
    client.tuzi_banana_client = SimpleNamespace(generate=call)
    client._ensure_image_bytes = AsyncMock(return_value=b"photo")
    for mode, requested in [
        ("tuzi_banana_2k", "2K"),
        ("tuzi_banana_4k", "4K"),
        ("tuzi_banana_8k", "8K"),
    ]:
        opt = {
            "model": mode,
            "instruction": "改成蓝色",
            "secondary_image_bytes": b"ref",
        }
        assert task_route_keys("prompt_edit", opt) == ([PROMPT_EDIT_8K_ROUTE] if requested == "8K" else [])
        await client.prompt_edit_image(b"photo", opt)
        assert call.await_args.args == ([b"photo", b"ref"], "改成蓝色", requested)
        assert not call.await_args.kwargs["transparent"]
    await client.prompt_edit_image(
        b"photo",
        {"model": "tuzi_banana_4k", "instruction": TRANSPARENT_PRESET + "。保留渐变。"},
    )
    assert call.await_args.kwargs["transparent"]
    options = {
        "engine": "tuzi_8k",
        "ai_model_routes": {"upscale.standard": {"provider": "meitu_v2"}},
    }
    assert task_route_keys("upscale", options) == [UPSCALE_8K_ROUTE]
    await client.upscale_image("original.png", options=options)
    assert call.await_args.args == ([b"photo"], TUZI_UPSCALE_PROMPT, "8K")


@pytest.mark.asyncio
async def test_same_tier_prices_and_dynamic_double_4k(db_session):
    service = MembershipService()
    service._ensure_service_prices_seeded(db_session)
    # 4K upscale inherits the base price if no independent price is configured.
    existing_4k = await service.calculate_service_cost(
        db_session, "upscale_runninghub_4k_ultra"
    )
    assert (
        await service.calculate_service_cost(db_session, "upscale_tuzi_8k")
        == existing_4k * 2
    )
    # Without explicit overrides both derived tiers follow the source price.
    for parent, key, price in [
        ("prompt_edit", "pro_4k", "2.35"),
        ("upscale", "runninghub_4k_ultra", "3.15"),
    ]:
        row = (
            db_session.query(ServicePriceVariant)
            .filter_by(parent_service_key=parent, variant_key=key)
            .one_or_none()
        )
        if row is None:
            row = ServicePriceVariant(
                parent_service_key=parent,
                variant_key=key,
                variant_name="4K",
                active=True,
            )
            db_session.add(row)
        row.price_credits = Decimal(price)
    db_session.commit()

    async def cost(service_key, options=None, count=1):
        return await service.calculate_service_cost(
            db_session, service_key, count, options
        )

    assert await cost("prompt_edit", {"model": "tuzi_banana_2k"}) == await cost(
        "prompt_edit"
    )
    assert (
        await cost("prompt_edit", {"model": "tuzi_banana_4k"})
        == await cost("prompt_edit_pro_4k")
        == Decimal("2.35")
    )
    assert await cost("prompt_edit", {"model": "tuzi_banana_8k"}, 3) == Decimal("14.10")
    assert await cost("upscale", {"engine": "tuzi_8k"}, 2) == Decimal("12.60")
    assert await cost("upscale_runninghub_4k_ultra") == Decimal("3.15")
    assert resolve_pricing_key("upscale", {"engine": "tuzi_8k"}) == "upscale_tuzi_8k"
    prices = {
        row["service_key"]: row["price_credits"]
        for row in await service.get_service_prices(db_session)
    }
    assert prices["prompt_edit_tuzi_banana_8k"] == 4.7
    assert prices["upscale_tuzi_8k"] == 6.3
