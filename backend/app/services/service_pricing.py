"""Service pricing helpers for variant-aware costs."""

from dataclasses import dataclass
import re
from typing import Any, Dict, Optional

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
PROMPT_EDIT_VARIANTS = {"pro_4k", "tuzi_banana_8k"}

# (parent, derived variant, name) -> (existing 4K variant, multiplier).
DERIVED_PRICES = {
    ("prompt_edit", "tuzi_banana_8k", "兔子模型 8K"): ("pro_4k", 2),
    ("upscale", TUZI_UPSCALE_ENGINE, "8K超清（兔子）"): ("runninghub_4k_ultra", 2),
}
_DERIVED_PRICE_SOURCES = {
    (parent, variant): (source, multiplier)
    for (parent, variant, _), (source, multiplier) in DERIVED_PRICES.items()
}


def _normalize_pattern_type(raw_value: Optional[str]) -> Optional[str]:
    """Normalize pattern type to supported pricing variants."""
    normalized = (raw_value or "").strip().lower().replace("-", "_")

    if re.match(r"general_?1_\d+img", normalized):
        return "general_1"

    if re.match(r"combined_t2_\d+img", normalized):
        return "combined_t2"

    if normalized in {
        "general",
        "general1",
        "general_1",
        "general2",
        "general_2",
        "general_model",
    }:
        return "general_1"

    if normalized in {"combined", "composite"}:
        return "combined"

    if normalized in {"combined_t2", "composite_t2", "t2"}:
        return "combined_t2"

    if normalized == "denim":
        return "denim"

    return None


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
    if normalized == "tuzi_banana_8k":
        return normalized
    if normalized in {
        "tuzi_banana_4k",
        "pro_4k",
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


def _extract_variant_image_count(
    raw_value: Optional[str],
    variant_prefix: str,
) -> Optional[int]:
    if not raw_value:
        return None
    normalized = str(raw_value).strip().lower().replace("-", "_")
    match = re.match(rf"{re.escape(variant_prefix)}_(\d)img", normalized)
    if match:
        try:
            return int(match.group(1))
        except ValueError:
            return None
    return None


@dataclass(frozen=True)
class PricingTarget:
    service_key: str
    variant_key: Optional[str]
    pricing_key: str
    source_variant_key: Optional[str] = None
    multiplier: int = 1

    @property
    def price_variant_key(self) -> Optional[str]:
        return self.source_variant_key or self.variant_key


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
        raw_pattern = opts.get("pattern_type", legacy_variant)
        num_images = _normalize_num_images(
            opts.get("num_images") or opts.get("numImages")
        )
        pattern_type = _normalize_pattern_type(raw_pattern) or "general_1"
        if pattern_type == "general_1":
            count_from_pattern = _extract_variant_image_count(raw_pattern, "general_1")
            if count_from_pattern is not None:
                num_images = count_from_pattern
            count = num_images or 4
            variant_key = f"general_1_{count}img"
        elif pattern_type == "combined_t2":
            count_from_pattern = _extract_variant_image_count(
                raw_pattern,
                "combined_t2",
            )
            if count_from_pattern is not None:
                num_images = count_from_pattern
            count = num_images or 4
            variant_key = f"combined_t2_{count}img"
        else:
            variant_key = pattern_type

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
    source, multiplier = _DERIVED_PRICE_SOURCES.get((base_key, variant_key), (None, 1))
    return PricingTarget(base_key, variant_key, pricing_key, source, multiplier)


def resolve_pricing_key(service_key: str, options: Optional[Dict[str, Any]] = None) -> str:
    """Return a legacy composite pricing key string for logging/debugging."""
    return resolve_pricing_target(service_key, options).pricing_key
