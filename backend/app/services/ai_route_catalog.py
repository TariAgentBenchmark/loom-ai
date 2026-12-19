"""Additional admin-only routes. No credentials or public task API overrides."""

from copy import deepcopy

from app.services.pattern_options import normalize_pattern_type
from app.services.tuzi_banana_options import TUZI_BANANA_MODEL, tuzi_banana_resolution

PROMPT_EDIT_2K_ROUTE = "prompt_edit.model1.2k"
PROMPT_EDIT_4K_ROUTE = "prompt_edit.model1.4k"
PROMPT_EDIT_PRO_ROUTE = "prompt_edit.pro.2k"
PROMPT_EDIT_8K_ROUTE = "prompt_edit.tuzi_banana_8k"
UPSCALE_8K_ROUTE = "upscale.tuzi_8k"
KR_BANANA_8K = {"value": "T香蕉3-8K", "api_model": "T香蕉3", "resolution": "8K"}
COMBINED_DETAIL_ROUTE = "extract_pattern.combined.detail"
COMBINED_RH_ROUTE = "extract_pattern.runninghub"
DENOISE_ROUTE = "denoise.4k"
FLAT_TO_3D_ROUTE = "flat_to_3d.2k"
YARN_ROUTE = "embroidery.yarn.2k"
SEAMLESS_ROUTE = "seamless.image"
VECTOR_ROUTE = "vectorize.provider"
UPSCALE_ROUTE = "upscale.standard"


def extend_route_catalog(catalog):
    template = catalog["extract_pattern.combined.general_2"]["providers"]

    def gemini(label, resolution, default_model, *, seedream=False, native=False):
        providers = deepcopy(template)
        for provider in providers.values():
            provider["models"] = [
                m for m in provider["models"] if m["resolution"] == resolution
            ]
            preferred = next(
                (m for m in provider["models"] if m["value"] == default_model),
                provider["models"][0],
            )
            provider["default_model"] = preferred["value"]
        if native:
            providers["apyi"]["models"].insert(
                0,
                {
                    "value": "gemini-2.5-flash-image",
                    "api_model": "gemini-2.5-flash-image",
                    "resolution": "NATIVE",
                },
            )
            providers["apyi"]["default_model"] = "gemini-2.5-flash-image"
        if seedream:
            providers["seedream"] = {
                "label": "Seedream",
                "client": "seedream",
                "models": [
                    {"value": "seedream", "api_model": "seedream", "resolution": "2K"}
                ],
                "default_model": "seedream",
                "description": "异步任务接口，当前实测2K；不支持作为4K线路。",
            }
        return {
            "label": label,
            "description": "仅后台手动切换，与原功能共用参数；只影响新任务，不改变积分。改图的单张/双参考图/批量使用同一配置。",
            "default_provider": "seedream" if seedream else "apyi",
            "providers": providers,
        }

    for key, label, resolution, model in [
        (
            PROMPT_EDIT_2K_ROUTE,
            "用嘴改图 / 模型1 / 2K",
            "2K",
            "gemini-3.1-flash-image-preview-2k",
        ),
        (
            PROMPT_EDIT_4K_ROUTE,
            "用嘴改图 / 模型1 / 4K",
            "4K",
            "gemini-3-pro-image-preview-4k",
        ),
        (DENOISE_ROUTE, "布纹去噪 / 4K", "4K", "gemini-3-pro-image-preview-4k"),
        (FLAT_TO_3D_ROUTE, "平面转3D / 2K", "2K", "gemini-3.1-flash-image-preview-2k"),
        (YARN_ROUTE, "刺绣 / 毛线效果 / 2K", "2K", "gemini-3.1-flash-image-preview-2k"),
    ]:
        catalog[key] = gemini(label, resolution, model)
    catalog[PROMPT_EDIT_PRO_ROUTE] = gemini(
        "用嘴改图 / 模型pro / 2K",
        "2K",
        "gemini-3.1-flash-image-preview-2k",
        seedream=True,
    )
    catalog[COMBINED_DETAIL_ROUTE] = gemini(
        "综合模型 / 细节分支（默认 Seedream）",
        "2K",
        "gemini-3.1-flash-image-preview-2k",
        seedream=True,
    )
    catalog[SEAMLESS_ROUTE] = gemini(
        "四方连续转换", "2K", "gemini-3.1-flash-image-preview-2k", native=True
    )

    banana3 = {"value": "T香蕉3-4K", "api_model": "T香蕉3", "resolution": "4K"}
    # Add only after cloning the shared Gemini template: other 4K tools
    # such as denoise must not inherit this option.
    for key in (
        "extract_pattern.combined.general_2",
        "extract_pattern.combined_t2.gemini",
        PROMPT_EDIT_4K_ROUTE,
    ):
        kr = catalog[key]["providers"]["krapi"]
        kr["models"].append(banana3.copy())
        kr["description"] += " T香蕉3-4K 使用原提示词，按 4K 请求。"

    def option(label, client, model="current"):
        return {
            "label": label,
            "client": client,
            "models": [{"value": model, "api_model": model, "resolution": "NATIVE"}],
            "default_model": model,
        }

    catalog[COMBINED_RH_ROUTE] = {
        "label": "综合模型 / RunningHub 分支",
        "description": (
            "默认使用 RunningHub。切到 Kr API 后，本分支使用香蕉3 4K，"
            "与 Gemini 分支独立出图。两路都选香蕉3时，上游分别计费，站内积分不变。"
        ),
        "default_provider": "runninghub",
        "providers": {
            "runninghub": option("RunningHub", "runninghub"),
            "krapi": {
                "label": "Kr API",
                "client": "krapi_gemini",
                "models": [banana3],
                "default_model": banana3["value"],
            },
        },
    }
    catalog[VECTOR_ROUTE] = {
        "label": "矢量化 / EPS、SVG",
        "description": "明确选择ZFY、A8或WebAPI时只调用该线路，不自动切换；原配置保留已有行为。",
        "default_provider": "current",
        "providers": {
            "current": option("原配置（保持既有行为）", "vector_current"),
            "zfy": option("ZFY / add_task", "zfy_vectorizer"),
            "a8": option("A8 / zfyai-api-key", "a8_vectorizer"),
            "webapi": option("WebAPI / mm.kknc", "vector_webapi"),
        },
    }
    catalog[UPSCALE_ROUTE] = {
        "label": "高清 / 普通高清",
        "description": "不改变前台引擎及计费；只替换普通高清，4K和8K超清不受此项影响。",
        "default_provider": "current",
        "providers": {
            "current": option("原配置（保持前台引擎）", "upscale_current"),
            "runninghub_vr2": option("RunningHub VR2", "runninghub"),
            "meitu_v2": option("美图超清V2", "meitu"),
        },
    }

    catalog["prompt_edit.tuzi_banana"] = {
        "label": "用嘴改图 / 多功能模型 / 2K、4K",
        "description": "多功能模型 2K、4K 固定使用兔子，8K 线路单独配置。",
        "read_only": True,
        "default_provider": "tuzi",
        "providers": {"tuzi": option("兔子 / Tuzi", "tuzi_banana", TUZI_BANANA_MODEL)},
    }
    for key, label in [
        (PROMPT_EDIT_8K_ROUTE, "用嘴改图 / 多功能模型 / 8K"),
        (UPSCALE_8K_ROUTE, "高清 / 8K超清"),
    ]:
        tuzi = option("兔子 / Tuzi", "tuzi_banana", TUZI_BANANA_MODEL)
        tuzi["models"][0]["resolution"] = "8K"
        catalog[key] = {
            "label": label,
            "description": "默认兔子，可独立切换 Kr 香蕉3 8K。只影响新任务，不自动换线或降档。",
            "default_provider": "tuzi",
            "providers": {
                "tuzi": tuzi,
                "krapi": {
                    "label": "Kr API",
                    "client": "krapi_banana_8k",
                    "models": [KR_BANANA_8K.copy()],
                    "default_model": KR_BANANA_8K["value"],
                },
            },
        }

    # These have no interchangeable, already-integrated second provider.
    for key, label, provider, client, description in [
        (
            "extract_pattern.general_1",
            "提取花型 / 通用四图",
            "runninghub",
            "runninghub",
            "专用RunningHub四图工作流，无兼容备用线路。",
        ),
        (
            "extract_pattern.denim",
            "提取花型 / 牛仔",
            "apyi",
            "apyi_openai",
            "GPT Image 2.5专用双图流程，无已接入的同能力备用线路。",
        ),
        (
            "extract_pattern.gpt",
            "综合模型、综合T2 / GPT分支",
            "tuzi",
            "tuzi_openai",
            "仅已接入Tuzi；保留已有VIP→标准兜底，本次不新增自动切换。",
        ),
        (
            "seamless_loop",
            "接循环",
            "runninghub",
            "runninghub",
            "含方向/贴合度的专用工作流，无兼容备用线路。",
        ),
        (
            "expand_image",
            "扩图",
            "runninghub",
            "runninghub",
            "含四边扩展参数的专用工作流，无兼容备用线路。",
        ),
        (
            "remove_watermark",
            "去水印",
            "runninghub",
            "runninghub",
            "专用去水印工作流，无兼容备用线路。",
        ),
        (
            "similar_image",
            "相似图",
            "runninghub",
            "runninghub",
            "专用相似图工作流，无兼容备用线路。",
        ),
        (
            "embroidery.stitch",
            "刺绣 / 刺绣效果",
            "runninghub",
            "runninghub",
            "专用刺绣工作流，无兼容备用线路。",
        ),
        (
            "upscale.4k",
            "高清 / 4K超清",
            "runninghub",
            "runninghub",
            "专用4K工作流，不能用2K生成接口替代。",
        ),
    ]:
        catalog[key] = {
            "label": label,
            "description": description,
            "read_only": True,
            "default_provider": provider,
            "providers": {provider: option(provider, client)},
        }


def task_route_keys(task_type, options):
    """Only dispatch routes actually consumed by this task, never user-supplied keys."""
    resolution = tuzi_banana_resolution(task_type, options)
    if resolution == "8K":
        return [PROMPT_EDIT_8K_ROUTE if task_type == "prompt_edit" else UPSCALE_8K_ROUTE]
    if resolution:
        return []  # Native 2K/4K remain fixed on Tuzi.
    if task_type == "prompt_edit":
        mode = str(options.get("model") or "new").strip().lower().replace("-", "_")
        if mode == "seedream_pro":
            return [PROMPT_EDIT_PRO_ROUTE]
        return [
            PROMPT_EDIT_4K_ROUTE
            if mode
            in {
                "pro_4k",
                "pro4k",
                "banana_pro_4k",
                "nano_banana_pro_4k",
                "gemini_3_pro_4k",
                "gemini_3_pro_image_preview_4k",
            }
            else PROMPT_EDIT_2K_ROUTE
        ]
    if task_type == "extract_pattern":
        kind = normalize_pattern_type(options.get("pattern_type"))
        if kind == "combined":
            return ["extract_pattern.combined.general_2", COMBINED_DETAIL_ROUTE, COMBINED_RH_ROUTE]
        if kind == "combined_t2":
            return ["extract_pattern.combined_t2.gemini"]
        return []
    if task_type == "embroidery":
        return (
            [YARN_ROUTE]
            if str(options.get("embroidery_mode") or "embroidery").strip().lower()
            in {"yarn", "wool", "woolen"}
            else []
        )
    if task_type == "upscale":
        return (
            []
            if str(options.get("engine") or "").strip().lower() == "runninghub_4k_ultra"
            else [UPSCALE_ROUTE]
        )
    key = {
        "denoise": DENOISE_ROUTE,
        "flat_to_3d": FLAT_TO_3D_ROUTE,
        "seamless": SEAMLESS_ROUTE,
        "vectorize": VECTOR_ROUTE,
    }.get(task_type)
    return [key] if key else []
