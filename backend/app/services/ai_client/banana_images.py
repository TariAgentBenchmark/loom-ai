"""Shared Banana image encoding and actual pixel/alpha validation."""

import base64
from io import BytesIO

from PIL import Image, ImageOps

from app.services.ai_client.exceptions import AIClientException

MAX_IMAGE_BYTES = 96 * 1024 * 1024
_FORMATS = {"PNG": "png", "JPEG": "jpg", "WEBP": "webp"}
# Banana 3 tiers are based on pixel area (e.g. 8K 8192² or 10880×6120).
# Leave tolerance for provider rounding, not for downshifts to the previous tier.
MIN_PIXELS = {"2K": 3_700_000, "4K": 15_000_000, "8K": 60_000_000}
_MAX_PIXELS = 72_000_000


def validate_result(raw: bytes, resolution: str, transparent: bool, *, api_name: str, label: str):
    def error(message, **kwargs):
        return AIClientException(label + message, api_name=api_name, **kwargs)

    try:
        if len(raw) > MAX_IMAGE_BYTES:
            raise error("返回的图片超出大小限制")
        with Image.open(BytesIO(raw)) as im:
            width, height = im.size
            image_format = im.format
            if (
                image_format not in _FORMATS
                or width * height > _MAX_PIXELS
                or getattr(im, "is_animated", False)
            ):
                raise error("返回了不支持的图片格式或尺寸")
            if width * height < MIN_PIXELS[resolution]:
                raise error(
                    f"未返回所选 {resolution} 档的实际像素尺寸",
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
                    raise error("没有返回透明底 PNG")
                alpha = (
                    im.getchannel("A")
                    if "A" in im.getbands()
                    else im.convert("RGBA").getchannel("A")
                )
                minimum, maximum = alpha.getextrema()
                if minimum != 0 or maximum == 0:
                    raise error("没有返回包含有效透明区域的 PNG")
            else:
                im.load()
        return raw, _FORMATS[image_format], width, height
    except (OSError, ValueError, Image.DecompressionBombError):
        raise error("返回的图片损坏或格式无效") from None


def input_part(raw_image: bytes) -> dict:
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
