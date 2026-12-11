"""Stable task modes for Tuzi's native Nano Banana 3 endpoint."""

TUZI_BANANA_MODEL = "gemini-nano-banana-3"
TUZI_BANANA_MODES = {
    "tuzi_banana_2k": "2K",
    "tuzi_banana_4k": "4K",
    "tuzi_banana_8k": "8K",
}
TUZI_UPSCALE_ENGINE = "tuzi_8k"
TUZI_UPSCALE_PROMPT = "高清图中图案，其他不变"
TRANSPARENT_PRESET = "去除图中底色，生成透明底，其他不变"


def prompt_edit_mode(value):
    return str(value or "").strip().lower().replace("-", "_")


def tuzi_banana_resolution(task_type, options):
    if task_type == "prompt_edit":
        return TUZI_BANANA_MODES.get(prompt_edit_mode(options.get("model")))
    if (
        task_type == "upscale"
        and str(options.get("engine") or "").strip().lower() == TUZI_UPSCALE_ENGINE
    ):
        return "8K"
    return None


def requests_transparent_background(instruction: str) -> bool:
    # No hidden preset flag: deleting or changing the request in the textarea
    # removes the native transparency requirement. Extra directions may follow it.
    return instruction.strip().startswith(TRANSPARENT_PRESET.split("，其他不变")[0])
