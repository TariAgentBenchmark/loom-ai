import json
import logging
from copy import deepcopy
from pathlib import Path
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from app.models.system_setting import SystemSetting
from app.core.config import settings
from app.services.ai_route_catalog import (
    PROMPT_EDIT_8K_ROUTE, UPSCALE_8K_ROUTE, extend_route_catalog, task_route_keys,
)

logger = logging.getLogger(__name__)

AI_MODEL_ROUTES_SETTING_KEY = "ai_model_routes"
AI_MODEL_ROUTES_OPTION_KEY = "ai_model_routes"
EXTRACT_PATTERN_COMBINED_GENERAL2_ROUTE_KEY = "extract_pattern.combined.general_2"
EXTRACT_PATTERN_COMBINED_T2_ROUTE_KEY = "extract_pattern.combined_t2.gemini"
TUZI_BANANA_ROUTES = {"prompt_edit.tuzi_banana", PROMPT_EDIT_8K_ROUTE, UPSCALE_8K_ROUTE}


class AIModelRouteConfigError(ValueError):
    """Raised when an AI model route config is not supported."""


SUPPORTED_AI_MODEL_ROUTES: Dict[str, Dict[str, Any]] = {
    EXTRACT_PATTERN_COMBINED_GENERAL2_ROUTE_KEY: {
        "label": "AI提取花型 / 综合模型 / Gemini3 Pro",
        "description": "控制综合模型里 Gemini 图像模型这一路的服务商与分辨率；只影响新建任务。",
        "default_provider": "apyi",
        "providers": {
            "apyi": {
                "label": "Apyi",
                "client": "apyi_gemini",
                "models": [
                    {
                        "value": "gemini-3-pro-image-preview-4k",
                        "api_model": "gemini-3-pro-image-preview-4k",
                        "resolution": "4K",
                    },
                    {
                        "value": "gemini-3-pro-image-preview-2k",
                        "api_model": "gemini-3-pro-image-preview",
                        "resolution": "2K",
                    },
                    {
                        "value": "gemini-3.1-flash-image-preview-4k",
                        "api_model": "gemini-3.1-flash-image-preview",
                        "resolution": "4K",
                    },
                    {
                        "value": "gemini-3.1-flash-image-preview-2k",
                        "api_model": "gemini-3.1-flash-image-preview",
                        "resolution": "2K",
                    },
                ],
                "default_model": "gemini-3-pro-image-preview-4k",
                "description": "通过 Apyi 平台调用 Gemini3 Pro / Nano Banana 2 图像模型。",
            },
            "tuzi": {
                "label": "Tuzi",
                "client": "tuzi_gemini",
                "models": [
                    {
                        "value": "gemini-3-pro-image-preview-4k",
                        "api_model": "gemini-3-pro-image-preview",
                        "resolution": "4K",
                    },
                    {
                        "value": "gemini-3-pro-image-preview-2k",
                        "api_model": "gemini-3-pro-image-preview",
                        "resolution": "2K",
                    },
                    {
                        "value": "gemini-3.1-flash-image-preview-4k",
                        "api_model": "gemini-3.1-flash-image-preview",
                        "resolution": "4K",
                    },
                    {
                        "value": "gemini-3.1-flash-image-preview-2k",
                        "api_model": "gemini-3.1-flash-image-preview",
                        "resolution": "2K",
                    },
                ],
                "default_model": "gemini-3-pro-image-preview-4k",
                "description": "通过 Tuzi 平台调用 Gemini3 Pro / Nano Banana 2 图像模型。",
            },
            "haoee": {
                "label": "Haoee",
                "client": "haoee_gemini",
                "models": [
                    {
                        "value": "gemini-3-pro-image-preview-4k",
                        "api_model": "gemini-3-pro-image-preview-lite",
                        "resolution": "4K",
                    },
                    {
                        "value": "gemini-3-pro-image-preview-2k",
                        "api_model": "gemini-3-pro-image-preview-lite",
                        "resolution": "2K",
                    },
                    {
                        "value": "gemini-3.1-flash-image-preview-4k",
                        "api_model": "gemini-3.1-flash-image-preview",
                        "resolution": "4K",
                    },
                    {
                        "value": "gemini-3.1-flash-image-preview-2k",
                        "api_model": "gemini-3.1-flash-image-preview",
                        "resolution": "2K",
                    },
                ],
                "default_model": "gemini-3-pro-image-preview-4k",
                "description": "通过 Haoee MaaS 调用 Gemini3 Pro / Nano Banana 2 图像模型。",
            },
            "krapi": {
                "label": "Kr API",
                "client": "krapi_gemini",
                "models": [
                    {
                        "value": "T香蕉pro",
                        "api_model": "T香蕉pro",
                        "resolution": "4K",
                    },
                    {
                        "value": "T香蕉2",
                        "api_model": "T香蕉2",
                        "resolution": "2K",
                    },
                    {
                        "value": "T香蕉2-4K",
                        "api_model": "T香蕉2",
                        "resolution": "4K",
                    },
                ],
                "default_model": "T香蕉pro",
                "description": "通过 Kr API / New API 调用 Google T香蕉pro / T香蕉2 图像模型，T香蕉2 支持 2K/4K。",
            },
        },
    },
    EXTRACT_PATTERN_COMBINED_T2_ROUTE_KEY: {
        "label": "AI提取花型 / 综合T2 / Gemini分支",
        "description": "控制综合T2的 Gemini 分支；固定的 Tuzi 4K 分支不受影响，只影响新建任务。",
        "default_provider": "haoee",
        "providers": {
            "apyi": {
                "label": "Apyi",
                "client": "apyi_gemini",
                "models": [
                    {
                        "value": "gemini-3-pro-image-preview-2k",
                        "api_model": "gemini-3-pro-image-preview",
                        "resolution": "2K",
                    },
                    {
                        "value": "gemini-3.1-flash-image-preview-2k",
                        "api_model": "gemini-3.1-flash-image-preview",
                        "resolution": "2K",
                    },
                ],
                "default_model": "gemini-3-pro-image-preview-2k",
                "description": "通过 Apyi 平台调用 2K Gemini 图像模型作为综合T2分支。",
            },
            "tuzi": {
                "label": "Tuzi",
                "client": "tuzi_gemini",
                "models": [
                    {
                        "value": "gemini-3-pro-image-preview-2k",
                        "api_model": "gemini-3-pro-image-preview",
                        "resolution": "2K",
                    },
                    {
                        "value": "gemini-3.1-flash-image-preview-2k",
                        "api_model": "gemini-3.1-flash-image-preview",
                        "resolution": "2K",
                    },
                ],
                "default_model": "gemini-3-pro-image-preview-2k",
                "description": "通过 Tuzi 平台调用 2K Gemini 图像模型作为综合T2分支。",
            },
            "haoee": {
                "label": "Haoee",
                "client": "haoee_gemini",
                "models": [
                    {
                        "value": "gemini-3-pro-image-preview-2k",
                        "api_model": "gemini-3-pro-image-preview-lite",
                        "resolution": "2K",
                    },
                    {
                        "value": "gemini-3.1-flash-image-preview-2k",
                        "api_model": "gemini-3.1-flash-image-preview",
                        "resolution": "2K",
                    },
                ],
                "default_model": "gemini-3-pro-image-preview-2k",
                "description": "通过 Haoee MaaS 调用 2K Gemini 图像模型作为综合T2分支（默认保持原有行为）。",
            },
            "krapi": {
                "label": "Kr API",
                "client": "krapi_gemini",
                "models": [
                    {
                        "value": "T香蕉2",
                        "api_model": "T香蕉2",
                        "resolution": "2K",
                    },
                    {
                        "value": "T香蕉2-4K",
                        "api_model": "T香蕉2",
                        "resolution": "4K",
                    },
                    {
                        "value": "T香蕉pro",
                        "api_model": "T香蕉pro",
                        "resolution": "2K",
                    },
                ],
                "default_model": "T香蕉2",
                "description": "通过 Kr API / New API 调用 Google T香蕉2 2K/4K 或 T香蕉pro 作为综合T2分支。",
            },
        },
    },
}


extend_route_catalog(SUPPORTED_AI_MODEL_ROUTES)


class AIModelRouteService:
    """Read, validate, and snapshot configurable AI model routes."""

    def _provider_model_definition(
        self, provider_definition: Dict[str, Any], model: str
    ) -> Dict[str, Any]:
        for model_definition in provider_definition.get("models", []):
            if isinstance(model_definition, str):
                if model_definition == model:
                    return {
                        "value": model_definition,
                        "api_model": model_definition,
                        "resolution": "4K",
                    }
                continue

            if (
                isinstance(model_definition, dict)
                and model_definition.get("value") == model
            ):
                return model_definition

        raise AIModelRouteConfigError(f"不支持模型: {model}")

    def _provider_model_values(self, provider_definition: Dict[str, Any]) -> List[str]:
        values: List[str] = []
        for model_definition in provider_definition.get("models", []):
            if isinstance(model_definition, str):
                values.append(model_definition)
            elif isinstance(model_definition, dict) and model_definition.get("value"):
                values.append(str(model_definition["value"]))
        return values

    def _default_selection(self, route_key: str) -> Dict[str, str]:
        definition = self._get_definition(route_key)
        provider = definition["default_provider"]
        provider_definition = definition["providers"][provider]
        return {
            "provider": provider,
            "model": provider_definition["default_model"],
        }

    def _get_definition(self, route_key: str) -> Dict[str, Any]:
        definition = SUPPORTED_AI_MODEL_ROUTES.get(route_key)
        if not definition:
            raise AIModelRouteConfigError(f"不支持的模型路由: {route_key}")
        return definition

    def _normalize_selection(
        self,
        route_key: str,
        raw_selection: Optional[Dict[str, Any]],
        *,
        allow_defaults: bool,
    ) -> Dict[str, str]:
        definition = self._get_definition(route_key)
        if raw_selection is None:
            selection: Dict[str, Any] = {}
        elif isinstance(raw_selection, dict):
            selection = raw_selection
        else:
            raise AIModelRouteConfigError(f"模型路由 {route_key} 配置格式无效")
        default_selection = self._default_selection(route_key)

        raw_provider = selection.get("provider")
        provider = (
            str(raw_provider).strip().lower()
            if raw_provider is not None and str(raw_provider).strip()
            else default_selection["provider"]
            if allow_defaults
            else ""
        )
        if provider not in definition["providers"]:
            raise AIModelRouteConfigError(
                f"模型路由 {route_key} 不支持 provider: {provider or raw_provider}"
            )

        provider_definition = definition["providers"][provider]
        raw_model = selection.get("model")
        model = (
            str(raw_model).strip()
            if raw_model is not None and str(raw_model).strip()
            else provider_definition["default_model"]
            if allow_defaults
            else ""
        )
        model_values = self._provider_model_values(provider_definition)
        if model not in model_values:
            raise AIModelRouteConfigError(
                f"模型路由 {route_key} 的 provider {provider} 不支持模型: {model or raw_model}"
            )

        return {"provider": provider, "model": model}

    def _load_persisted_config(self, db: Session) -> Dict[str, Any]:
        row = (
            db.query(SystemSetting)
            .filter(SystemSetting.key == AI_MODEL_ROUTES_SETTING_KEY)
            .first()
        )
        if not row:
            return {}

        try:
            parsed = json.loads(row.value or "{}")
        except json.JSONDecodeError:
            logger.warning("Invalid JSON in %s; falling back to defaults", AI_MODEL_ROUTES_SETTING_KEY)
            return {}

        if not isinstance(parsed, dict):
            logger.warning("%s is not a JSON object; falling back to defaults", AI_MODEL_ROUTES_SETTING_KEY)
            return {}
        return parsed

    def get_effective_route(self, db: Session, route_key: str) -> Dict[str, str]:
        persisted = self._load_persisted_config(db)
        try:
            return self._normalize_selection(
                route_key,
                persisted.get(route_key) if isinstance(persisted, dict) else None,
                allow_defaults=True,
            )
        except AIModelRouteConfigError as exc:
            logger.warning("Invalid persisted AI model route %s: %s", route_key, exc)
            return self._default_selection(route_key)

    @staticmethod
    def provider_configured(provider: str, route_key: str = "") -> bool:
        fields = {
            "apyi": ("apiyi_api_key",), "tuzi": ("tuzi_api_key",),
            "haoee": ("haoee_maas_api_key",), "krapi": ("krapi_api_key",),
            "runninghub": ("runninghub_api_key",), "runninghub_vr2": ("runninghub_api_key",),
            "meitu_v2": ("meitu_api_key", "meitu_api_secret"),
            "zfy": ("vector_zfy_api_key",), "a8": ("vector_zfy_api_key",),
            "webapi": ("vector_webapi_key",),
        }
        if provider == "tuzi" and route_key in TUZI_BANANA_ROUTES:
            return bool(settings.effective_tuzi_banana_key)
        if provider == "current":
            if route_key == "vectorize.provider":
                original = str(settings.vectorizer_primary_provider or "zfy").strip().lower()
                original = "zfy" if original in {"zfy", "a6", "new"} else "webapi" if original in {"webapi", "mm"} else "a8"
                return AIModelRouteService.provider_configured(original)
            return bool(settings.runninghub_api_key.strip() or (settings.meitu_api_key.strip() and settings.meitu_api_secret.strip()) or (settings.liblib_access_key.strip() and settings.liblib_secret_key.strip()))
        if provider == "seedream":
            if settings.seedream_api_key.strip():
                return True
            try:
                return bool(Path(settings.seedream_api_key_file).read_text().strip())
            except (OSError, UnicodeError):
                return False
        return bool(provider in fields and all(str(getattr(settings, field, "")).strip() for field in fields[provider]))

    def get_admin_routes(self, db: Session) -> Dict[str, List[Dict[str, Any]]]:
        routes: List[Dict[str, Any]] = []
        for route_key, definition in SUPPORTED_AI_MODEL_ROUTES.items():
            selection = self.get_effective_route(db, route_key)
            providers = []
            for provider_key, provider_definition in definition["providers"].items():
                providers.append(
                    {
                        "provider": provider_key,
                        "label": provider_definition["label"],
                        "client": provider_definition["client"],
                        "models": self._provider_model_values(provider_definition),
                        "defaultModel": provider_definition["default_model"],
                        "description": provider_definition.get("description"),
                        "configured": self.provider_configured(provider_key, route_key),
                    }
                )
            description = definition.get("description")
            if route_key in TUZI_BANANA_ROUTES and settings.effective_tuzi_banana_key:
                source = "香蕉 3 专用" if settings.tuzi_banana_api_key.strip() else "通用"
                description = f"{description} 兔子线路使用{source}凭据，计费方式以兔子平台分组为准。"
            routes.append(
                {
                    "routeKey": route_key,
                    "label": definition["label"],
                    "description": description,
                    "provider": selection["provider"],
                    "model": selection["model"],
                    "providers": providers,
                    "readOnly": bool(definition.get("read_only")),
                }
            )
        return {"routes": routes}

    def update_routes(
        self,
        db: Session,
        route_updates: List[Dict[str, Any]],
    ) -> Dict[str, List[Dict[str, Any]]]:
        next_config: Dict[str, Dict[str, str]] = {}
        for route_key, definition in SUPPORTED_AI_MODEL_ROUTES.items():
            if not definition.get("read_only"):
                next_config[route_key] = self.get_effective_route(db, route_key)

        for item in route_updates:
            route_key = str(item.get("routeKey") or item.get("route_key") or "").strip()
            if not route_key:
                raise AIModelRouteConfigError("模型路由不能为空")
            if route_key not in SUPPORTED_AI_MODEL_ROUTES:
                raise AIModelRouteConfigError(f"不支持的模型路由: {route_key}")

            if self._get_definition(route_key).get("read_only"):
                raise AIModelRouteConfigError("该功能只有单线路，不能修改")
            selection = self._normalize_selection(
                route_key,
                {
                    "provider": item.get("provider"),
                    "model": item.get("model"),
                },
                allow_defaults=True,
            )
            if selection != next_config[route_key] and not self.provider_configured(selection["provider"], route_key):
                raise AIModelRouteConfigError("所选线路未配置凭据，请先在服务器配置")
            next_config[route_key] = selection

        row = (
            db.query(SystemSetting)
            .filter(SystemSetting.key == AI_MODEL_ROUTES_SETTING_KEY)
            .first()
        )
        serialized = json.dumps(next_config, ensure_ascii=False, sort_keys=True)
        if row:
            row.value = serialized
            row.description = "AI模型路由配置"
        else:
            db.add(
                SystemSetting(
                    key=AI_MODEL_ROUTES_SETTING_KEY,
                    value=serialized,
                    description="AI模型路由配置",
                )
            )
        db.commit()
        return self.get_admin_routes(db)

    def _routes_for_task(self, task_type: str, options: Dict[str, Any]) -> List[str]:
        return task_route_keys(task_type, options)

    def apply_route_snapshot(
        self,
        db: Session,
        task_type: str,
        options: Optional[Dict[str, Any]],
        *,
        overwrite: bool,
    ) -> Dict[str, Any]:
        next_options = dict(options or {})
        route_keys = self._routes_for_task(task_type, next_options)
        if not route_keys:
            return next_options

        existing_routes = next_options.get(AI_MODEL_ROUTES_OPTION_KEY)
        route_snapshots: Dict[str, Any] = (
            deepcopy(existing_routes) if isinstance(existing_routes, dict) else {}
        )

        for route_key in route_keys:
            if overwrite:
                route_snapshots[route_key] = self.get_effective_route(db, route_key)
            elif route_key not in route_snapshots:
                # A task created before this route existed must retain its old
                # default provider, not adopt a later admin change on recovery.
                route_snapshots[route_key] = self._default_selection(route_key)
            else:
                route_snapshots[route_key] = self._normalize_selection(
                    route_key,
                    route_snapshots[route_key],
                    allow_defaults=False,
                )

        next_options[AI_MODEL_ROUTES_OPTION_KEY] = route_snapshots
        return next_options

    @classmethod
    def resolve_snapshot_from_options(
        cls,
        options: Optional[Dict[str, Any]],
        route_key: str,
    ) -> Dict[str, str]:
        service = cls()
        route_options = (options or {}).get(AI_MODEL_ROUTES_OPTION_KEY)
        if not isinstance(route_options, dict) or route_key not in route_options:
            return service._default_selection(route_key)

        return service._normalize_selection(
            route_key,
            route_options[route_key],
            allow_defaults=False,
        )

    @classmethod
    def resolve_runtime_from_options(
        cls,
        options: Optional[Dict[str, Any]],
        route_key: str,
    ) -> Dict[str, str]:
        service = cls()
        selection = cls.resolve_snapshot_from_options(options, route_key)
        definition = service._get_definition(route_key)
        provider_definition = definition["providers"][selection["provider"]]
        model_definition = service._provider_model_definition(
            provider_definition,
            selection["model"],
        )
        api_model = str(model_definition.get("api_model") or selection["model"])
        resolution = str(model_definition.get("resolution") or "4K").upper()
        return {
            **selection,
            "api_model": api_model,
            "resolution": resolution,
        }
