"""Service pricing helpers for variant-aware costs."""

from dataclasses import dataclass
from typing import Any, Dict, Optional

from app.services.pattern_options import normalize_pattern_type
from app.services.tuzi_banana_options import TUZI_UPSCALE_ENGINE

PATTERN_VARIANTS = {
    "general_1_1img",
    "general_1_2img",
    "general_1_4img",
    "combined",
    "combined_t2",
    "combined_t2_1img",
    "combined_t2_2img",
    "combined_t2_4img",
    "denim",
}
UPSCALE_VARIANTS = {"meitu_v2", "runninghub_vr2", "runninghub_4k_ultra", TUZI_UPSCALE_ENGINE}
PROMPT_EDIT_VARIANTS = {"pro_4k", "tuzi_banana_4k", "tuzi_banana_8k"}


@dataclass(frozen=True)
class PriceDefault:
    source: str
    multiplier: int
    label: str


# Each default follows the effective price of its source, not its raw override.
DERIVED_PRICE_SOURCES = {
    ("prompt_edit", "tuzi_banana_4k"): PriceDefault("pro_4k", 1, "香蕉Pro 4K 的生效积分"),
    ("prompt_edit", "tuzi_banana_8k"): PriceDefault("tuzi_banana_4k", 2, "对应 4K 积分的 2 倍"),
    ("upscale", TUZI_UPSCALE_ENGINE): PriceDefault("runninghub_4k_ultra", 2, "对应 4K 积分的 2 倍"),
}


def _normalize_upscale_engine(raw_value: Optional[str]) -> Optional[str]:
    """Normalize upscale engine names to known identifiers."""
    if raw_value is None:
        return "meitu_v2"
    normalized = str(raw_value).strip().lower()
    if normalized not in UPSCALE_VARIANTS:
        return "meitu_v2"
    return normalized


def _normalize_prompt_edit_model(raw_value: Optional[Any]) -> Optional[str]:
    """Normalize prompt-edit output/model choices for pricing."""
    if raw_value is None:
        return None
    normalized = str(raw_value).strip().lower().replace("-", "_")
    if normalized in PROMPT_EDIT_VARIANTS:
        return normalized
    if normalized in {
        "pro4k",
        "banana_pro_4k",
        "nano_banana_pro_4k",
        "gemini_3_pro_4k",
        "gemini_3_pro_image_preview_4k",
    }:
        return "pro_4k"
    return None


def _split_legacy_variant_key(service_key: str) -> tuple[str, Optional[str]]:
    if service_key.startswith("extract_pattern_"):
        legacy = service_key[len("extract_pattern_") :]
        if legacy == "general_1":
            legacy = "general_1_4img"
        return "extract_pattern", legacy
    if service_key.startswith("upscale_"):
        return "upscale", service_key[len("upscale_") :]
    if service_key.startswith("prompt_edit_"):
        return "prompt_edit", service_key[len("prompt_edit_") :]
    return service_key, None


def _normalize_num_images(raw_value: Optional[Any]) -> Optional[int]:
    if raw_value is None:
        return None
    try:
        value = int(raw_value)
    except (TypeError, ValueError):
        return None
    return value if value in {1, 2, 4} else None


@dataclass(frozen=True)
class PricingTarget:
    service_key: str
    variant_key: Optional[str]
    pricing_key: str


def resolve_pricing_target(
    service_key: str, options: Optional[Dict[str, Any]] = None
) -> PricingTarget:
    """
    Resolve base service key + variant key for pricing, supporting legacy composite keys.
    """
    opts = options or {}
    base_key, legacy_variant = _split_legacy_variant_key(service_key)
    variant_key = legacy_variant

    if base_key == "extract_pattern":
        # Explicit price keys already include the selected number of outputs.
        counted_key = legacy_variant in PATTERN_VARIANTS and legacy_variant.endswith("img")
        if legacy_variant and not counted_key:
            variant_key = normalize_pattern_type(legacy_variant)
        if "pattern_type" in opts or not counted_key:
            mode = normalize_pattern_type(opts.get("pattern_type", variant_key))
            if mode in {"general_1", "combined_t2"}:
                count = _normalize_num_images(opts.get("num_images") or opts.get("numImages"))
                variant_key = f"{mode}_{count or 4}img"
            else:
                variant_key = mode

    if base_key == "upscale":
        raw_engine = opts.get("engine") or opts.get("upscale_engine") or legacy_variant
        variant_key = _normalize_upscale_engine(raw_engine)

    if base_key == "prompt_edit":
        raw_model = (
            opts.get("prompt_edit_model")
            or opts.get("model")
            or opts.get("resolution_mode")
            or legacy_variant
        )
        variant_key = _normalize_prompt_edit_model(raw_model)

    if variant_key and base_key == "extract_pattern" and variant_key not in PATTERN_VARIANTS:
        variant_key = None
    if variant_key and base_key == "upscale" and variant_key not in UPSCALE_VARIANTS:
        variant_key = None
    if variant_key and base_key == "prompt_edit" and variant_key not in PROMPT_EDIT_VARIANTS:
        variant_key = None

    pricing_key = f"{base_key}_{variant_key}" if variant_key else base_key
    return PricingTarget(base_key, variant_key, pricing_key)


def resolve_pricing_key(service_key: str, options: Optional[Dict[str, Any]] = None) -> str:
    """Return a legacy composite pricing key string for logging/debugging."""
    return resolve_pricing_target(service_key, options).pricing_key
