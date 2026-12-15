"""Native Tuzi Nano Banana 3 transport, isolated from legacy Gemini routes."""

import asyncio
import base64
import json
from collections.abc import Callable
from io import BytesIO
from typing import Any

import httpx
from PIL import Image, ImageOps

from app.core.config import settings
from app.services.ai_client.exceptions import AIClientException
from app.services.api_limiter import api_limiter
from app.services.file_service import FileService
from app.services.tuzi_banana_options import TUZI_BANANA_MODEL

TUZI_BANANA_STATE_KEY = "tuziBananaState"
_API = "tuzi_banana"
_TIMEOUT_SECONDS = 350
_MAX_IMAGE_BYTES = 96 * 1024 * 1024
_MAX_RESPONSE_BYTES = 4 * ((_MAX_IMAGE_BYTES + 2) // 3) + 1024 * 1024
_FORMATS = {"PNG": "png", "JPEG": "jpg", "WEBP": "webp"}
# Banana 3 tiers are based on pixel area (e.g. 8K 8192² or 10880×6120).
# Leave tolerance for provider rounding, not for downshifts to the previous tier.
_MIN_PIXELS = {"2K": 3_700_000, "4K": 15_000_000, "8K": 60_000_000}
_MAX_PIXELS = 72_000_000


def _error(message, **kwargs):
    return AIClientException(message, api_name=_API, **kwargs)


def _parts(body):
    if not isinstance(body, dict) or not isinstance(body.get("candidates"), list):
        return
    for candidate in body["candidates"]:
        if not isinstance(candidate, dict) or not isinstance(
            candidate.get("content"), dict
        ):
            continue
        parts = candidate["content"].get("parts")
        if not isinstance(parts, list):
            continue
        for part in parts:
            if not isinstance(part, dict) or part.get("thought"):
                continue
            inline = part.get("inlineData") or part.get("inline_data")
            if not isinstance(inline, dict):
                continue
            if str(inline.get("mimeType") or inline.get("mime_type") or "").startswith(
                "image/"
            ):
                yield inline.get("data")


def _decode_result(raw_response, resolution, transparent):
    try:
        body = json.loads(raw_response)
    except ValueError:
        raise _error("兔子模型返回了无法解析的响应") from None
    encoded = next(
        (part for part in _parts(body) if isinstance(part, str) and part), None
    )
    if not encoded:
        raise _error("兔子模型未返回图片")
    # Drop parsed text and other multimodal fields before decoding large images.
    del body
    if len(encoded) > _MAX_RESPONSE_BYTES:
        raise _error("兔子模型返回的图片超出大小限制")
    try:
        raw = base64.b64decode(encoded, validate=True)
        del encoded
        if len(raw) > _MAX_IMAGE_BYTES:
            raise _error("兔子模型返回的图片超出大小限制")
        with Image.open(BytesIO(raw)) as im:
            width, height = im.size
            image_format = im.format
            if (
                image_format not in _FORMATS
                or width * height > _MAX_PIXELS
                or getattr(im, "is_animated", False)
            ):
                raise _error("兔子模型返回了不支持的图片格式或尺寸")
            if width * height < _MIN_PIXELS[resolution]:
                raise _error(
                    f"兔子模型未返回所选 {resolution} 档的实际像素尺寸",
                    response_body={
                        "width": width,
                        "height": height,
                        "requested": resolution,
                    },
                )
            if transparent:
                if image_format != "PNG" or (
                    "A" not in im.getbands() and "transparency" not in im.info
                ):
                    raise _error("兔子模型没有返回透明底 PNG")
                alpha = (
                    im.getchannel("A")
                    if "A" in im.getbands()
                    else im.convert("RGBA").getchannel("A")
                )
                minimum, maximum = alpha.getextrema()
                if minimum != 0 or maximum == 0:
                    raise _error("兔子模型没有返回包含有效透明区域的 PNG")
            else:
                im.load()
        return raw, _FORMATS[image_format], width, height
    except (OSError, ValueError, Image.DecompressionBombError):
        raise _error("兔子模型返回的图片损坏或格式无效") from None


def _input_part(raw_image: bytes) -> dict:
    with Image.open(BytesIO(raw_image)) as source:
        im = ImageOps.exif_transpose(source)
        has_alpha = "A" in im.getbands() or "transparency" in im.info
        fmt = "PNG" if has_alpha or source.format != "JPEG" else "JPEG"
        with BytesIO() as buf:
            im.convert("RGBA" if has_alpha else "RGB").save(buf, format=fmt, quality=94)
            return {
                "inlineData": {
                    "mimeType": "image/png" if fmt == "PNG" else "image/jpeg",
                    "data": base64.b64encode(buf.getbuffer()).decode("ascii"),
                }
            }


class TuziBananaClient:
    async def generate(
        self,
        images: list[bytes],
        prompt: str,
        resolution: str,
        *,
        transparent: bool = False,
        aspect_ratio: str | None = None,
        state: dict[str, Any] | None = None,
        checkpoint: Callable[[dict[str, Any]], None] | None = None,
    ) -> str:
        if state:
            if state.get("status") == "completed" and state.get("resultRef"):
                return state["resultRef"]
            # No job ID on the native synchronous endpoint. Never resubmit a
            # possibly billed generation after a crash or watchdog takeover.
            raise _error("兔子模型的上次提交结果无法确认，未自动重发")
        api_key = settings.effective_tuzi_banana_key
        if not api_key:
            raise _error("兔子 API 未配置")
        if (
            resolution not in _MIN_PIXELS
            or not prompt.strip()
            or not 1 <= len(images) <= 2
        ):
            raise ValueError("兔子模型参数无效")
        if aspect_ratio in (None, "auto", "original"):
            aspect_ratio = None
        if aspect_ratio and aspect_ratio not in {
            "1:1",
            "1:4",
            "1:8",
            "2:3",
            "3:2",
            "3:4",
            "4:1",
            "4:3",
            "4:5",
            "5:4",
            "8:1",
            "9:16",
            "16:9",
            "21:9",
        }:
            raise ValueError("兔子模型不支持所选图片比例")

        async def run():
            parts = [{"text": prompt}] + await asyncio.to_thread(
                lambda: [_input_part(image) for image in images]
            )
            config = {"imageSize": resolution}
            if transparent:
                config["background"] = "TRANSPARENT"
            if aspect_ratio:
                config["aspectRatio"] = aspect_ratio
            payload = {
                "contents": [{"parts": parts}],
                "generationConfig": {
                    "responseModalities": ["TEXT", "IMAGE"],
                    "imageConfig": config,
                },
            }
            try:
                raw, ext, width, height = await self._post(
                    payload, resolution, transparent, checkpoint, api_key=api_key
                )
            except (httpx.RequestError, TimeoutError):
                raise _error("兔子模型连接失败或等待超时，未自动重发") from None
            ref = await FileService().save_upload_file(
                raw,
                f"tuzi_banana.{ext}",
                "results",
                validate_dimensions=False,
                validate_file_size=False,
            )
            if checkpoint:
                checkpoint(
                    {
                        "status": "completed",
                        "resultRef": ref,
                        "width": width,
                        "height": height,
                    }
                )
            return ref

        try:
            return await api_limiter.run(
                _API, run, timeout_seconds=180, lease_seconds=660
            )
        except TimeoutError:
            raise _error("兔子模型线路繁忙，尚未提交", status_code=429) from None

    async def _post(self, payload, resolution, transparent, checkpoint, *, api_key: str):
        url = f"{settings.tuzi_base_url.rstrip('/')}/v1beta/models/{TUZI_BANANA_MODEL}:generateContent"
        headers = {"Authorization": f"Bearer {api_key}"}
        timeout = httpx.Timeout(_TIMEOUT_SECONDS, connect=15, write=30, pool=15)
        response_bytes = bytearray()
        async with asyncio.timeout(_TIMEOUT_SECONDS):
            async with httpx.AsyncClient(
                timeout=timeout, follow_redirects=False
            ) as client:
                if checkpoint:
                    checkpoint({"status": "submitting"})
                async with client.stream(
                    "POST", url, headers=headers, json=payload
                ) as response:
                    if response.status_code != 200:
                        raise _error(
                            f"兔子模型请求失败：HTTP {response.status_code}",
                            status_code=response.status_code,
                        )
                    async for chunk in response.aiter_bytes():
                        if len(response_bytes) + len(chunk) > _MAX_RESPONSE_BYTES:
                            raise _error("兔子模型响应超出大小限制")
                        response_bytes.extend(chunk)
        return await asyncio.to_thread(
            _decode_result, response_bytes, resolution, transparent
        )
