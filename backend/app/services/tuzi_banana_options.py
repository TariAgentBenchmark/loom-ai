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
TUZI_PROMPT_PRESETS = {
    "seamless_fill": "补齐图中空白纯色处图案，其他不变",
    "remove_background": TRANSPARENT_PRESET,
}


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


def resolve_prompt_edit_options(
    model: str | None, instruction: str | None, preset: str | None
) -> dict[str, str]:
    """Resolve the public input once, so single/batch and resumed tasks agree."""
    mode = prompt_edit_mode(model) or "new"
    manual = (instruction or "").strip()
    if manual:
        # Defend against a stale preset in a client request.
        return {"model": mode, "instruction": manual}

    if not preset:
        raise ValueError("请填写修改指令或选择快捷指令")
    if mode not in TUZI_BANANA_MODES or preset not in TUZI_PROMPT_PRESETS:
        raise ValueError("所选模型或快捷指令无效")
    return {"model": mode, "instruction": TUZI_PROMPT_PRESETS[preset], "preset": preset}


def requests_transparent_background(instruction: str) -> bool:
    # Both the server-resolved preset and manual instructions can explicitly
    # ask for the native transparent PNG output.
    return instruction.strip().startswith(TRANSPARENT_PRESET.split("，其他不变")[0])
