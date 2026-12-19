import asyncio
import logging
import uuid
from copy import deepcopy
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.task import Task, TaskStatus, TaskType
from app.models.batch_task import BatchTask
from app.models.user import User
from app.services.ai_client import ai_client
from app.services.ai_client.image_utils import DENIM_GPT_IMAGE_MODEL
from app.services.ai_client.tuzi_banana_client import TUZI_BANANA_STATE_KEY
from app.services.ai_client.krapi_banana_8k import KrBananaPendingError
from app.services.ai_client.seedream_recovery import (
    SEEDREAM_STATE_KEY, SeedreamPendingError, SeedreamRecovery, seedream_recovery,
)
from app.services.ai_client.runninghub_recovery import (
    RUNNINGHUB_CHECKPOINT_KEY,
    RunningHubPendingError,
    RunningHubRecovery,
    runninghub_recovery,
)
from app.services.ai_model_route_service import (
    AI_MODEL_ROUTES_OPTION_KEY,
    EXTRACT_PATTERN_COMBINED_GENERAL2_ROUTE_KEY,
    EXTRACT_PATTERN_COMBINED_T2_ROUTE_KEY,
    AIModelRouteService,
)
from app.services.ai_route_catalog import COMBINED_DETAIL_ROUTE, COMBINED_RH_ROUTE
from app.services.credit_math import to_decimal, to_float
from app.services.credit_service import CreditService
from app.services.file_service import FileService
from app.services.membership_service import MembershipService
from app.services.pattern_options import normalize_pattern_type
from app.services.service_pricing import resolve_pricing_key
from app.services.task_log_service import TaskLogService
from app.services.tuzi_banana_options import TUZI_BANANA_MODEL, tuzi_banana_resolution
from app.utils.result_filter import filter_result_lists, filter_result_strings
from app.utils.result_previews import (
    get_result_preview_urls,
    with_result_previews,
)

logger = logging.getLogger(__name__)


class ProcessingService:
    """图片处理服务"""

    def __init__(self):
        self.credit_service = CreditService()
        self.file_service = FileService()
        self.membership_service = MembershipService()
        self.task_log_service = TaskLogService()
        self.ai_model_route_service = AIModelRouteService()

        self.service_key_map = {
            TaskType.PROMPT_EDIT.value: "prompt_edit",
            TaskType.SEAMLESS.value: "seamless",
            TaskType.VECTORIZE.value: "style",
            TaskType.EXTRACT_PATTERN.value: "extract_pattern",
            TaskType.REMOVE_WATERMARK.value: "watermark_removal",
            TaskType.DENOISE.value: "noise_removal",
            TaskType.EMBROIDERY.value: "embroidery",
            TaskType.FLAT_TO_3D.value: "flat_to_3d",
            TaskType.UPSCALE.value: "upscale",
            TaskType.EXPAND.value: "expand_image",
            TaskType.SEAMLESS_LOOP.value: "seamless_loop",
            TaskType.SIMILAR_IMAGE.value: "similar_image",
        }

        # 预计处理时间（秒）
        self.estimated_times = {
            TaskType.PROMPT_EDIT.value: 150,
            TaskType.SEAMLESS.value: 120,
            TaskType.VECTORIZE.value: 180,
            TaskType.EXTRACT_PATTERN.value: 200,
            TaskType.REMOVE_WATERMARK.value: 90,
            TaskType.DENOISE.value: 420,
            TaskType.EMBROIDERY.value: 200,  # 处理时间更长
            TaskType.FLAT_TO_3D.value: 210,
            TaskType.UPSCALE.value: 180,  # 高清放大
            TaskType.EXPAND.value: 180,
            TaskType.SEAMLESS_LOOP.value: 210,
            TaskType.SIMILAR_IMAGE.value: 180,
        }

        # 服务成本兜底配置，避免未初始化价格时阻塞功能
        self.default_service_costs = {
            TaskType.FLAT_TO_3D.value: to_decimal(1.5),
            TaskType.SIMILAR_IMAGE.value: to_decimal(1.0),
        }

    @staticmethod
    def _coerce_positive_int(value: Any) -> Optional[int]:
        try:
            parsed = int(value)
        except (TypeError, ValueError):
            return None
        return parsed if parsed > 0 else None

    def _resolve_expected_result_count(
        self,
        task_type: str,
        options: Optional[Dict[str, Any]] = None,
    ) -> Optional[int]:
        if task_type != TaskType.EXTRACT_PATTERN.value:
            return None

        normalized_options = options or {}
        pattern_type = (
            str(normalized_options.get("pattern_type") or "general_1")
            .strip()
            .lower()
            .replace("-", "_")
        )
        requested_count = self._coerce_positive_int(
            normalized_options.get("num_images")
        )

        if pattern_type in {"combined_t2", "t2"}:
            return requested_count if requested_count in {1, 2, 4} else 4
        if pattern_type == "combined":
            return 4
        if requested_count is not None:
            return requested_count
        if pattern_type in {"general", "general_1"}:
            return 4
        if pattern_type == "denim":
            return 2
        return 1

    def _apply_partial_result_credit_adjustment(
        self,
        task: Task,
        actual_result_count: int,
    ) -> Dict[str, float]:
        expected_result_count = self._resolve_expected_result_count(
            task.type,
            task.options or {},
        )
        normalized_actual_count = max(0, int(actual_result_count))
        applied_discount = to_decimal(0)

        metadata = dict(task.extra_metadata or {})
        if expected_result_count is not None:
            metadata["expectedResultCount"] = expected_result_count
        metadata["actualResultCount"] = normalized_actual_count

        if (
            task.type == TaskType.EXTRACT_PATTERN.value
            and expected_result_count is not None
            and expected_result_count >= 3
            and normalized_actual_count > 0
            and normalized_actual_count < 3
        ):
            pattern_type = (
                str((task.options or {}).get("pattern_type") or "general_1")
                .strip()
                .lower()
                .replace("-", "_")
            )
            original_credits_used = to_decimal(task.credits_used or 0)
            applied_discount = (
                to_decimal("0.3")
                if pattern_type in {"combined_t2", "t2"}
                else to_decimal("0.5")
            )
            task.credits_used = max(
                to_decimal(0),
                original_credits_used - applied_discount,
            )
            metadata["originalCreditsUsed"] = to_float(original_credits_used)
            metadata["creditAdjustmentReason"] = "partial_extract_pattern_result"

        metadata["creditAdjustmentApplied"] = to_float(applied_discount)
        task.extra_metadata = metadata

        return {
            "expectedResultCount": float(expected_result_count or 0),
            "actualResultCount": float(normalized_actual_count),
            "creditAdjustmentApplied": to_float(applied_discount),
        }

    def _can_skip_result_materialization_failure(
        self,
        task: Task,
        total_result_count: int,
    ) -> bool:
        if task.type != TaskType.EXTRACT_PATTERN.value:
            return False

        pattern_type = (
            str((task.options or {}).get("pattern_type") or "general_1")
            .strip()
            .lower()
            .replace("-", "_")
        )
        return (
            pattern_type in {"combined", "combined_t2", "t2"}
            and total_result_count > 1
        )

    def _resolve_service_key(self, task_type: str) -> str:
        service_key = self.service_key_map.get(task_type)
        if not service_key:
            raise Exception(f"未配置的服务类型: {task_type}")
        return service_key

    def _summarize_options(self, options: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        """Remove large/binary fields so task logs stay readable."""
        if not options:
            return {}

        large_keys = {
            "secondary_image_bytes",
            "image_bytes",
            "mask_bytes",
            "base64",
            "image_base64",
        }
        summarized: Dict[str, Any] = {}
        for key, value in options.items():
            if key in large_keys:
                continue
            if isinstance(value, (bytes, bytearray)):
                summarized[key] = f"<{len(value)} bytes>"
                continue
            if isinstance(value, str) and len(value) > 500:
                summarized[key] = f"{value[:500]}...(truncated)"
                continue
            summarized[key] = value
        return summarized

    def _describe_downstream(self, task_type: str, options: Dict[str, Any]) -> Dict[str, Any]:
        """Best-effort downstream provider hints for task logs."""
        pattern_type = str(options.get("pattern_type") or "").lower()
        engine = str(options.get("engine") or "").lower()
        embroidery_mode = str(options.get("embroidery_mode") or "").lower()
        route_snapshots = options.get(AI_MODEL_ROUTES_OPTION_KEY)

        provider = "apyi_gemini"
        if task_type in {
            TaskType.EXPAND.value,
            TaskType.SEAMLESS_LOOP.value,
            TaskType.REMOVE_WATERMARK.value,
            TaskType.SIMILAR_IMAGE.value,
        }:
            provider = "runninghub"
        elif task_type == TaskType.EXTRACT_PATTERN.value:
            if pattern_type in {"general", "general_1"}:
                provider = "runninghub"
            elif pattern_type == "denim":
                provider = "apyi_openai"
            elif pattern_type == "combined":
                try:
                    route = AIModelRouteService.resolve_snapshot_from_options(
                        options,
                        EXTRACT_PATTERN_COMBINED_GENERAL2_ROUTE_KEY,
                    )
                    route_client = f"{route['provider']}_gemini"
                    rh_provider = AIModelRouteService.resolve_snapshot_from_options(
                        options, COMBINED_RH_ROUTE
                    )["provider"]
                    rh_client = "krapi_gemini" if rh_provider == "krapi" else "runninghub"
                    detail_provider = AIModelRouteService.resolve_snapshot_from_options(options, COMBINED_DETAIL_ROUTE)["provider"]
                    detail_client = "seedream" if detail_provider == "seedream" else f"{detail_provider}_gemini"
                    provider = (
                        f"{rh_client}+{route_client}+"
                        f"tuzi_gpt_image_2_vip+{detail_client}"
                    )
                except Exception:
                    provider = (
                        "runninghub+gemini+tuzi_gpt_image_2_vip+"
                        "seedream"
                    )
            elif pattern_type in {"combined_t2", "t2"}:
                try:
                    route = AIModelRouteService.resolve_snapshot_from_options(
                        options,
                        EXTRACT_PATTERN_COMBINED_T2_ROUTE_KEY,
                    )
                    route_provider = route["provider"]
                    route_client = (
                        "krapi_gemini"
                        if route_provider == "krapi"
                        else f"{route_provider}_gemini"
                    )
                    provider = f"{route_client}+tuzi_gpt_image_2_vip"
                except Exception:
                    provider = "haoee_maas+tuzi_gpt_image_2_vip"
        elif task_type == TaskType.PROMPT_EDIT.value and options.get("model") == "seedream_pro":
            provider = "seedream"
        elif task_type == TaskType.VECTORIZE.value:
            provider = f"{settings.vectorizer_primary_provider}_vectorizer+a8_vectorizer+webapi"
        elif task_type == TaskType.DENOISE.value:
            provider = "apyi_gemini"
        elif task_type == TaskType.EMBROIDERY.value and embroidery_mode == "embroidery":
            provider = "runninghub"
        elif task_type == TaskType.UPSCALE.value:
            if engine:
                provider = engine
            else:
                provider = "meitu_v2"

        # Snapshots are the authority for manually routed tasks; do not label a
        # Tuzi/Kr API request as Apyi in admin diagnostics.
        routed_keys = self.ai_model_route_service._routes_for_task(task_type, options)
        routed_selection = None
        if isinstance(route_snapshots, dict) and route_snapshots and task_type != TaskType.EXTRACT_PATTERN.value:
            from app.services.ai_model_route_service import SUPPORTED_AI_MODEL_ROUTES
            for key in routed_keys:
                if key in route_snapshots:
                    selected = AIModelRouteService.resolve_runtime_from_options(options, key)
                    if selected["provider"] != "current":
                        provider = SUPPORTED_AI_MODEL_ROUTES[key]["providers"][selected["provider"]]["client"]
                        routed_selection = selected

        banana_resolution = tuzi_banana_resolution(task_type, options)
        downstream: Dict[str, Any] = {"provider": provider}
        if banana_resolution and not routed_selection:
            downstream.update(provider="tuzi_banana", model=TUZI_BANANA_MODEL, resolution=banana_resolution)
        if engine:
            downstream["engine"] = engine
        if task_type == TaskType.EXTRACT_PATTERN.value and pattern_type == "denim":
            downstream["model"] = DENIM_GPT_IMAGE_MODEL
        if task_type == TaskType.DENOISE.value:
            downstream["model"] = "gemini-3-pro-image-preview-4k"
            downstream["resolution"] = "4K"
        if routed_selection and routed_selection["provider"] in {"apyi", "tuzi", "haoee", "krapi", "seedream"}:
            downstream["model"] = routed_selection["api_model"]
            downstream["resolution"] = routed_selection["resolution"]
        if pattern_type:
            downstream["patternType"] = pattern_type
        if embroidery_mode:
            downstream["embroideryMode"] = embroidery_mode
        if options.get("num_images") is not None:
            downstream["numImages"] = options.get("num_images")
        if isinstance(route_snapshots, dict) and route_snapshots:
            downstream["aiModelRoutes"] = route_snapshots
        return downstream

    def with_ai_model_route_snapshot(
        self,
        db: Session,
        task_type: str,
        options: Optional[Dict[str, Any]],
        *,
        overwrite: bool = False,
    ) -> Dict[str, Any]:
        return self.ai_model_route_service.apply_route_snapshot(
            db,
            task_type,
            options,
            overwrite=overwrite,
        )

    def _log_task_event(
        self,
        db: Session,
        task: Task,
        *,
        event: str,
        message: str,
        level: str = "info",
        details: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Best-effort per-task logging for admin diagnostics."""
        self.task_log_service.record(
            db,
            task,
            event=event,
            message=message,
            level=level,
            details=details,
        )

    def _capture_downstream_result_metadata(
        self,
        task: Task,
        task_options: Dict[str, Any],
    ) -> Optional[Dict[str, Any]]:
        """Persist provider task identity so UI results can be matched to upstream jobs."""
        runninghub_task_id = task_options.get("runninghub_task_id")
        runninghub_output_urls = task_options.get("runninghub_output_urls")

        if not runninghub_task_id and not runninghub_output_urls:
            return None

        details: Dict[str, Any] = {"provider": "runninghub"}
        if runninghub_task_id:
            details["taskId"] = runninghub_task_id
        if runninghub_output_urls:
            details["outputUrls"] = runninghub_output_urls

        metadata = dict(task.extra_metadata or {})
        metadata["downstreamResult"] = details
        task.extra_metadata = metadata
        return details

    @staticmethod
    def _get_result_extension(
        file_ref: Optional[str],
        filename: Optional[str] = None,
    ) -> str:
        candidate = filename or file_ref or ""
        sanitized = candidate.split("?", 1)[0].split("#", 1)[0]
        basename = sanitized.rsplit("/", 1)[-1]
        if "." not in basename:
            return ""
        return basename.rsplit(".", 1)[-1].lower()

    async def _maybe_create_result_preview(
        self,
        db: Session,
        task: Task,
        *,
        result_index: int,
        result_url: str,
        result_filename: str,
        result_bytes: bytes,
    ) -> Tuple[Optional[str], Optional[str]]:
        """Create a browser-previewable derivative for non-browser vector outputs."""
        if task.type != TaskType.VECTORIZE.value:
            return None, None

        result_ext = self._get_result_extension(result_url, result_filename)
        if result_ext != "eps":
            return None, None

        try:
            eps_bytes = result_bytes or await self.file_service.read_file(result_url)
            preview_bytes = await self.file_service.create_eps_preview(eps_bytes)
            preview_filename = f"preview_{task.task_id}_{result_index}.png"
            preview_url = await self.file_service.save_upload_file(
                preview_bytes,
                preview_filename,
                "results",
                validate_dimensions=False,
                validate_file_size=False,
            )
            saved_filename = preview_url.split("/")[-1]
            self._log_task_event(
                db,
                task,
                event="result_preview_created",
                message="Created browser preview for vector result",
                details={
                    "resultIndex": result_index,
                    "resultUrl": result_url,
                    "previewUrl": preview_url,
                },
            )
            return preview_url, saved_filename
        except Exception as exc:
            logger.warning(
                "生成 EPS 预览图失败: task=%s result=%s error=%s",
                task.task_id,
                result_url,
                exc,
            )
            self._log_task_event(
                db,
                task,
                event="result_preview_failed",
                message="Failed to create browser preview for vector result",
                level="warning",
                details={
                    "resultIndex": result_index,
                    "resultUrl": result_url,
                    "error": str(exc),
                },
            )
            return None, None

    async def ensure_result_previews(self, db: Session, task: Task) -> None:
        """Best-effort lazy backfill for completed EPS tasks missing preview metadata."""
        if not task.is_completed or not task.result_image_url:
            return

        filtered_urls, filtered_filenames = filter_result_strings(
            task.type,
            task.result_image_url,
            task.result_filename,
        )
        if not filtered_urls:
            return

        existing_urls = get_result_preview_urls(
            task.extra_metadata,
            expected_count=len(filtered_urls),
        )
        preview_urls: List[str] = list(existing_urls)
        preview_filenames: List[str] = [""] * len(filtered_urls)
        changed = False

        for idx, result_url in enumerate(filtered_urls):
            if preview_urls[idx]:
                continue
            result_filename = (
                filtered_filenames[idx]
                if idx < len(filtered_filenames) and filtered_filenames[idx]
                else result_url.rsplit("/", 1)[-1]
            )
            preview_url, preview_filename = await self._maybe_create_result_preview(
                db,
                task,
                result_index=idx,
                result_url=result_url,
                result_filename=result_filename,
                result_bytes=b"",
            )
            if preview_url:
                preview_urls[idx] = preview_url
                preview_filenames[idx] = preview_filename or ""
                changed = True

        if changed:
            task.extra_metadata = with_result_previews(
                task.extra_metadata,
                preview_urls,
                preview_filenames,
            )
            db.commit()
            db.refresh(task)

    async def _reserve_task_credits(self, db: Session, task: Task) -> bool:
        """预占任务积分，避免并发提交时余额被重复使用。"""
        metadata = dict(task.extra_metadata or {})
        if metadata.get("creditsReserved"):
            return True

        credits_needed = to_decimal(task.credits_used or 0)
        metadata["requiredCredits"] = to_float(credits_needed)

        user = (
            db.query(User)
            .filter(User.id == task.user_id)
            .with_for_update()
            .populate_existing()
            .first()
        )
        if not user:
            raise Exception(f"找不到用户 {task.user_id}")

        if credits_needed <= to_decimal(0) or user.is_admin:
            metadata["creditsReserved"] = True
            metadata["reservedCredits"] = 0.0
            metadata["creditsReservedAt"] = datetime.utcnow().isoformat()
            task.extra_metadata = metadata
            db.commit()
            return True

        if not user.deduct_credits(credits_needed):
            metadata["creditsReserved"] = False
            metadata["reservedCredits"] = 0.0
            metadata["insufficientCreditsAt"] = datetime.utcnow().isoformat()
            metadata["currentCredits"] = to_float(user.credits or 0)
            task.extra_metadata = metadata
            task.credits_used = to_decimal(0)
            task.mark_as_insufficient_credits()
            self._log_task_event(
                db,
                task,
                event="task_insufficient_credits",
                message="Task was not queued because user credits were insufficient",
                level="warning",
                details={
                    "requiredCredits": to_float(credits_needed),
                    "currentCredits": to_float(user.credits or 0),
                },
            )
            db.commit()
            return False

        metadata["creditsReserved"] = True
        metadata["reservedCredits"] = to_float(credits_needed)
        metadata["refundedCredits"] = 0.0
        metadata["creditsReservedAt"] = datetime.utcnow().isoformat()
        task.extra_metadata = metadata
        db.commit()
        return True

    async def _refund_reserved_credits(
        self,
        db: Session,
        task: Task,
        *,
        amount=None,
        description: Optional[str] = None,
        reason: str = "task_failed",
    ) -> float:
        """退回已预占积分。默认退回尚未退过的全部预占积分。"""
        metadata = dict(task.extra_metadata or {})
        if not metadata.get("creditsReserved"):
            return 0.0

        reserved = to_decimal(metadata.get("reservedCredits") or 0)
        refunded = to_decimal(metadata.get("refundedCredits") or 0)
        refundable = max(to_decimal(0), reserved - refunded)
        refund_amount = refundable if amount is None else min(to_decimal(amount), refundable)
        if refund_amount <= to_decimal(0):
            return 0.0

        user = (
            db.query(User)
            .filter(User.id == task.user_id)
            .with_for_update()
            .populate_existing()
            .first()
        )
        if not user:
            raise Exception(f"找不到用户 {task.user_id}")

        if not user.is_admin:
            user.add_credits(refund_amount)

        metadata["refundedCredits"] = to_float(refunded + refund_amount)
        metadata["lastCreditRefundAt"] = datetime.utcnow().isoformat()
        metadata["lastCreditRefundReason"] = reason
        task.extra_metadata = metadata
        db.commit()

        if not user.is_admin:
            await self.credit_service.record_transaction(
                db=db,
                user_id=user.id,
                amount=refund_amount,
                source="processing_refund",
                description=description or f"{task.type_name}处理退回",
                related_task_id=task.task_id,
                metadata={
                    "reason": reason,
                    "reservedCredits": to_float(reserved),
                    "refundAmount": to_float(refund_amount),
                },
            )

        return to_float(refund_amount)

    async def create_task(
        self,
        db: Session,
        user: User,
        task_type: str,
        image_bytes: bytes,
        original_filename: str,
        options: Dict[str, Any] = None,
        image_bytes_secondary: Optional[bytes] = None,
        secondary_filename: Optional[str] = None,
    ) -> Task:
        """创建处理任务"""

        options = dict(options or {})
        if task_type == TaskType.EXTRACT_PATTERN.value:
            # Reject retired modes before saving the original image.
            normalize_pattern_type(options.get("pattern_type"))

        image_bytes, original_filename, image_info, upload_metadata = (
            self.file_service.prepare_upload_image(image_bytes, original_filename)
        )

        # 保存原始图片
        original_url = await self.file_service.save_upload_file(
            image_bytes,
            original_filename,
            "originals",
            purpose="general",
        )

        if upload_metadata.get("compressed"):
            options["upload_compression"] = upload_metadata
        # 将原图格式信息写入任务选项，便于下游选择输出格式
        original_format = (image_info.get("format") or "").lower() if image_info else ""
        if original_format:
            options.setdefault("image_format", original_format)
        if original_filename:
            ext = original_filename.rsplit(".", 1)[-1].lower() if "." in original_filename else ""
            if ext:
                options.setdefault("image_ext", ext)

        # 保存第二张图片（可选）
        secondary_url: Optional[str] = None
        if image_bytes_secondary:
            image_bytes_secondary, secondary_filename, secondary_info, secondary_upload_metadata = (
                self.file_service.prepare_upload_image(
                    image_bytes_secondary,
                    secondary_filename or f"secondary_{original_filename}",
                )
            )
            secondary_url = await self.file_service.save_upload_file(
                image_bytes_secondary,
                secondary_filename,
                "originals",
                purpose="general",
            )
            options["secondary_image_info"] = secondary_info
            if secondary_upload_metadata.get("compressed"):
                options["secondary_upload_compression"] = secondary_upload_metadata
            options["secondary_image_url"] = secondary_url

        options = self.with_ai_model_route_snapshot(
            db,
            task_type,
            options,
            overwrite=True,
        )

        # 计算所需积分
        service_key = self._resolve_service_key(task_type)
        credits_needed = await self.membership_service.calculate_service_cost(
            db, service_key, options=options
        )
        pricing_key_used = resolve_pricing_key(service_key, options)
        logger.debug(
            "Resolved pricing key %s for task type %s", pricing_key_used, task_type
        )
        if credits_needed is None:
            if tuzi_banana_resolution(task_type, options):
                raise ValueError("兔子模型对应的服务价格未配置，请联系管理员")
            credits_needed = self.default_service_costs.get(task_type)
            if credits_needed is None:
                raise Exception("服务价格未配置，请联系管理员")

        # 创建任务记录
        task = Task(
            task_id=f"task_{task_type}_{uuid.uuid4().hex[:12]}",
            user_id=user.id,
            type=task_type,
            status=TaskStatus.QUEUED.value,
            original_image_url=original_url,
            original_filename=original_filename,
            original_file_size=len(image_bytes),
            original_dimensions={
                "width": image_info["width"],
                "height": image_info["height"],
            },
            options=options or {},
            credits_used=credits_needed,
            estimated_time=self.estimated_times.get(task_type, 120),
        )

        db.add(task)
        db.commit()
        db.refresh(task)

        credits_reserved = await self._reserve_task_credits(db, task)
        db.refresh(task)
        if not credits_reserved:
            logger.info(
                "Task %s stopped before processing due to insufficient credits",
                task.task_id,
            )
            return task

        self._log_task_event(
            db,
            task,
            event="task_created",
            message="Task created and queued",
            details={
                "taskType": task.type,
                "filename": task.original_filename,
                "estimatedTime": task.estimated_time,
                "creditsUsed": to_float(task.credits_used),
                "options": self._summarize_options(task.options),
            },
        )
        db.commit()

        # 异步开始处理任务
        asyncio.create_task(self._process_task_async(task.task_id))

        logger.info(f"Created task {task.task_id} for user {user.id}")
        return task

    def _sync_batch_progress(self, db: Session, task: Task) -> None:
        if task.batch_id is None:
            return
        db.flush()
        batch = (
            db.query(BatchTask).filter(BatchTask.id == task.batch_id)
            .with_for_update().first()
        )
        if not batch:
            return
        counts = dict(
            db.query(Task.status, func.count(Task.id))
            .filter(Task.batch_id == task.batch_id)
            .group_by(Task.status).all()
        )
        batch.update_progress(
            counts.get(TaskStatus.COMPLETED.value, 0),
            counts.get(TaskStatus.FAILED.value, 0)
            + counts.get(TaskStatus.INSUFFICIENT_CREDITS.value, 0),
        )

    def _runninghub_recovery_for_task(
        self, db: Session, task: Task, processing_token: str,
    ) -> RunningHubRecovery:
        records = deepcopy(
            (task.extra_metadata or {}).get(RUNNINGHUB_CHECKPOINT_KEY) or {}
        )

        def save(tasks: Dict[str, Dict[str, Any]]) -> None:
            db.refresh(task)
            metadata = dict(task.extra_metadata or {})
            if (
                metadata.get("processing_token") != processing_token
                or task.status != TaskStatus.PROCESSING.value
            ):
                raise asyncio.CancelledError(
                    "Newer task worker owns the RunningHub checkpoint"
                )
            metadata[RUNNINGHUB_CHECKPOINT_KEY] = deepcopy(tasks)
            task.extra_metadata = metadata
            db.commit()

        return RunningHubRecovery(tasks=records, save=save)

    def _seedream_recovery_for_task(
        self, db: Session, task: Task, processing_token: str,
    ) -> SeedreamRecovery:
        records = deepcopy((task.extra_metadata or {}).get(SEEDREAM_STATE_KEY) or {})

        def save(value):
            db.refresh(task)
            metadata = dict(task.extra_metadata or {})
            if metadata.get("processing_token") != processing_token or task.status != TaskStatus.PROCESSING.value:
                raise asyncio.CancelledError("Newer worker owns the Seedream task")
            metadata[SEEDREAM_STATE_KEY] = deepcopy(value)
            task.extra_metadata = metadata
            db.commit()

        return SeedreamRecovery(records=records, save=save)

    def _tuzi_banana_checkpoint(self, db: Session, task: Task, processing_token: str):
        def save(value):
            db.refresh(task, with_for_update=True)
            metadata = dict(task.extra_metadata or {})
            if (
                metadata.get("processing_token") != processing_token
                or task.status != TaskStatus.PROCESSING.value
                or (value.get("status") == "submitting" and metadata.get(TUZI_BANANA_STATE_KEY))
            ):
                db.rollback()
                raise asyncio.CancelledError("Banana task no longer owns the submission")
            metadata[TUZI_BANANA_STATE_KEY] = value
            task.extra_metadata = metadata
            db.commit()

        return save

    async def _process_task_async(self, task_id: str):
        """异步处理任务"""
        recovery_token = None
        seedream_token = None
        try:
            from app.core.database import SessionLocal

            db = SessionLocal()

            task = db.query(Task).filter(Task.task_id == task_id).first()
            if not task:
                logger.error(f"Task {task_id} not found")
                return
            if task.status in [
                TaskStatus.COMPLETED.value,
                TaskStatus.FAILED.value,
                TaskStatus.INSUFFICIENT_CREDITS.value,
            ]:
                logger.info(
                    "Task %s already %s, skip processing",
                    task_id,
                    task.status,
                )
                return

            if not (task.extra_metadata or {}).get("creditsReserved"):
                credits_reserved = await self._reserve_task_credits(db, task)
                db.refresh(task)
                if not credits_reserved:
                    logger.info(
                        "Task %s stopped before processing due to insufficient credits",
                        task.task_id,
                    )
                    return

            # Claim native Banana work as one queued->processing transaction so
            # a concurrently scheduled batch runner/watchdog cannot usurp it.
            is_tuzi_banana = bool(tuzi_banana_resolution(task.type, task.options or {}))
            if is_tuzi_banana:
                db.refresh(task, with_for_update=True)
                if task.status != TaskStatus.QUEUED.value:
                    db.rollback()
                    return
                task.mark_as_started()

            # Prevent concurrent duplicate processing runs.
            processing_token = uuid.uuid4().hex
            task_meta = dict(task.extra_metadata or {})
            task_meta["processing_token"] = processing_token
            task_meta["processing_started_at"] = datetime.utcnow().isoformat()
            task.extra_metadata = task_meta
            db.commit()
            self._log_task_event(
                db,
                task,
                event="processing_token_set",
                message="Processing token set for task",
                details={"processingToken": processing_token},
            )
            db.commit()

            self._log_task_event(
                db,
                task,
                event="task_loaded",
                message="Task loaded for async processing",
                details={
                    "status": task.status,
                    "taskType": task.type,
                    "batchId": task.batch_id,
                },
            )
            db.commit()

            # 标记任务开始
            if not is_tuzi_banana:
                task.mark_as_started()
                db.commit()

            self._log_task_event(
                db,
                task,
                event="task_started",
                message="Task marked as processing",
                details={
                    "taskType": task.type,
                    "batchId": task.batch_id,
                },
            )
            db.commit()

            # 读取原始图片
            self._log_task_event(
                db,
                task,
                event="read_original_start",
                message="Reading original image",
                details={"originalUrl": task.original_image_url},
            )
            db.commit()
            image_bytes = await self.file_service.read_file(task.original_image_url)
            self._log_task_event(
                db,
                task,
                event="read_original_success",
                message="Original image loaded",
                details={"bytes": len(image_bytes)},
            )
            db.commit()

            # 根据任务类型调用相应的AI处理方法
            start_time = datetime.utcnow()
            task_options = dict(task.options or {})
            task_options = self.with_ai_model_route_snapshot(
                db,
                task.type,
                task_options,
                overwrite=False,
            )
            if task_options != (task.options or {}):
                task.options = task_options
                db.commit()
            if task.original_filename:
                task_options.setdefault("original_filename", task.original_filename)
            if task.original_image_url:
                task_options.setdefault(
                    "original_image_url",
                    await self.file_service.ensure_accessible_url(task.original_image_url),
                )
            secondary_image_bytes: Optional[bytes] = None
            secondary_url = task_options.get("secondary_image_url")
            if secondary_url:
                try:
                    secondary_image_bytes = await self.file_service.read_file(
                        secondary_url
                    )
                except Exception as exc:
                    logger.warning("读取第二张图片失败: %s", exc)
                    secondary_image_bytes = None

            self._log_task_event(
                db,
                task,
                event="ai_processing_start",
                message="Invoking AI processing",
                details={
                    "taskType": task.type,
                    "options": self._summarize_options(task_options),
                    "hasSecondaryImage": bool(secondary_image_bytes),
                    "downstream": self._describe_downstream(task.type, task_options),
                },
            )
            db.commit()

            pattern_type = (
                str(task_options.get("pattern_type") or "general_1")
                .strip().lower().replace("-", "_")
            )
            if task.type == TaskType.EXTRACT_PATTERN.value and pattern_type in {
                "general", "general_1",
            }:
                recovery_token = runninghub_recovery.set(
                    self._runninghub_recovery_for_task(db, task, processing_token)
                )

            if (
                task.type == TaskType.EXTRACT_PATTERN.value and pattern_type == "combined"
            ) or (
                task.type == TaskType.PROMPT_EDIT.value and task_options.get("model") == "seedream_pro"
            ):
                seedream_token = seedream_recovery.set(
                    self._seedream_recovery_for_task(db, task, processing_token)
                )

            try:
                if is_tuzi_banana:
                    if secondary_url and not secondary_image_bytes:
                        raise ValueError("未能读取参考图，未提交多功能模型")
                    task_options["_tuzi_banana_state"] = (task.extra_metadata or {}).get(TUZI_BANANA_STATE_KEY)
                    task_options["_tuzi_banana_checkpoint"] = self._tuzi_banana_checkpoint(db, task, processing_token)

                if task.type == TaskType.SEAMLESS.value:
                    result_url = await ai_client.seamless_pattern_conversion(
                        image_bytes, task_options
                    )
                elif task.type == TaskType.PROMPT_EDIT.value:
                    if secondary_image_bytes:
                        task_options["secondary_image_bytes"] = secondary_image_bytes
                    result_url = await ai_client.prompt_edit_image(
                        image_bytes, task_options
                    )
                elif task.type == TaskType.VECTORIZE.value:
                    result_url = await ai_client.vectorize_image_webapi(
                        image_bytes, task_options
                    )
                elif task.type == TaskType.EXTRACT_PATTERN.value:
                    result_url = await ai_client.extract_pattern(
                        image_bytes, task_options
                    )
                elif task.type == TaskType.REMOVE_WATERMARK.value:
                    result_url = await ai_client.remove_watermark(
                        image_bytes, task_options
                    )
                elif task.type == TaskType.DENOISE.value:
                    result_url = await ai_client.denoise_image(
                        image_bytes, task_options
                    )
                elif task.type == TaskType.EMBROIDERY.value:
                    result_url = await ai_client.enhance_embroidery(
                        image_bytes, task_options
                    )
                elif task.type == TaskType.FLAT_TO_3D.value:
                    result_url = await ai_client.convert_flat_to_3d(
                        image_bytes, task_options
                    )
                elif task.type == TaskType.UPSCALE.value:
                    # For upscale, we need to first save the image and get its URL
                    temp_filename = f"temp_upscale_{task.task_id}.jpg"
                    # save_upload_file 返回的是完整的URL路径（如 /files/originals/xxx.jpg）
                    image_url = await self.file_service.save_upload_file(
                        image_bytes, temp_filename, "originals", purpose="upscale"
                    )
                    if task_options.get("engine") == "meitu_v2":
                        image_format = (
                            task_options.get("image_format")
                            or task_options.get("image_ext")
                            or ""
                        ).lower()
                        save_photo_format = 1
                        if image_format == "png":
                            save_photo_format = 2
                        task_options["save_photo_format"] = save_photo_format
                    # image_url 现在已经是正确的格式了，直接使用
                    result_url = await ai_client.upscale_image(
                        image_url,
                        task_options.get("scale_factor", 2),
                        task_options.get("custom_width"),
                        task_options.get("custom_height"),
                        task_options,
                        image_bytes=image_bytes,
                    )
                elif task.type == TaskType.EXPAND.value:
                    result_url = await ai_client.expand_image(
                        image_bytes,
                        task_options,
                        task.original_filename,
                    )
                elif task.type == TaskType.SEAMLESS_LOOP.value:
                    result_url = await ai_client.seamless_loop(
                        image_bytes,
                        task_options,
                        task.original_filename,
                    )
                elif task.type == TaskType.SIMILAR_IMAGE.value:
                    result_url = await ai_client.generate_similar_image(
                        image_bytes,
                        task_options,
                    )
                else:
                    raise Exception(f"不支持的任务类型: {task.type}")

                logger.info("Task %s generated result URL: %s", task_id, result_url)
                raw_result_urls = [
                    url.strip() for url in str(result_url).split(",") if url.strip()
                ]
                downstream_result_metadata = self._capture_downstream_result_metadata(
                    task,
                    task_options,
                )
                ai_result_details = {
                    "resultCount": len(raw_result_urls) or 1,
                    "resultUrl": result_url,
                }
                if downstream_result_metadata:
                    ai_result_details["downstreamResult"] = downstream_result_metadata
                self._log_task_event(
                    db,
                    task,
                    event="ai_processing_result",
                    message="AI returned result URLs",
                    details=ai_result_details,
                )
                db.commit()

                # 计算处理时间
                processing_time = int((datetime.utcnow() - start_time).total_seconds())

                # 拆分多图结果
                if "," in result_url:
                    result_urls = [
                        url.strip() for url in result_url.split(",") if url.strip()
                    ]
                else:
                    result_urls = [result_url.strip()]
                result_urls, _ = filter_result_lists(task.type, result_urls)
                if not result_urls:
                    raise Exception("未获取到有效的处理结果")

                # 处理所有结果图片
                final_result_urls = []
                result_filenames = []
                result_preview_urls = []
                result_preview_filenames = []
                total_size = 0
                result_dimensions = None
                if is_tuzi_banana:
                    state = (task.extra_metadata or {}).get(TUZI_BANANA_STATE_KEY) or {}
                    if state.get("width") and state.get("height"):
                        result_dimensions = {"width": state["width"], "height": state["height"]}
                downstream_details = self._describe_downstream(task.type, task_options)

                for idx, single_result_url in enumerate(result_urls):
                    result_source = self.file_service.describe_file_reference(
                        single_result_url
                    )
                    try:
                        # 获取结果文件信息
                        # 根据任务类型确定文件格式
                        if task.type == TaskType.VECTORIZE.value:
                            # 矢量化任务可能返回 SVG 或 EPS，按实际扩展名保存。
                            if single_result_url.startswith("/files/results/"):
                                # 本地文件，直接使用，不需要重新保存
                                final_url = single_result_url
                                # 从URL中提取文件名
                                filename = single_result_url.split("/")[-1]
                                # 读取文件内容以获取文件大小
                                result_bytes = await self.file_service.read_file(
                                    single_result_url
                                )
                            elif self.file_service.is_managed_oss_ref(single_result_url):
                                # 已经在当前OSS，直接使用
                                final_url = single_result_url
                                filename = single_result_url.split("/")[-1]
                                info = await self.file_service.oss_service.get_file_info(
                                    self.file_service.extract_oss_object_key(single_result_url)
                                )
                                if info and info.get("size") is not None:
                                    result_bytes = b""
                                    total_size += info["size"]
                                else:
                                    result_bytes = await self.file_service.download_from_url(
                                        single_result_url
                                    )
                            else:
                                # 远程URL，下载文件
                                result_bytes = await self.file_service.download_from_url(
                                    single_result_url
                                )
                                source_ext = result_source.get("extension") or "svg"
                                if source_ext not in {"svg", "eps"}:
                                    source_ext = "svg"
                                filename = f"result_{task.task_id}_{idx}.{source_ext}"
                                # 保存结果文件（AI生成的图片可能分辨率和文件大小都很高，跳过验证）
                                final_url = await self.file_service.save_upload_file(
                                    result_bytes, filename, "results", validate_dimensions=False, validate_file_size=False
                                )
                                filename = final_url.split("/")[-1]
                        else:
                            # 图片任务使用默认文件名；save_upload_file 会按真实图片格式修正扩展名。
                            if single_result_url.startswith("/files/results/"):
                                # 本地文件，直接使用，不需要重新保存
                                final_url = single_result_url
                                # 从URL中提取文件名
                                filename = single_result_url.split("/")[-1]
                                # 读取文件内容以获取文件大小
                                result_bytes = await self.file_service.read_file(
                                    single_result_url
                                )
                            elif self.file_service.is_managed_oss_ref(single_result_url):
                                # 已经在当前OSS，直接使用
                                final_url = single_result_url
                                filename = single_result_url.split("/")[-1]
                                info = await self.file_service.oss_service.get_file_info(
                                    self.file_service.extract_oss_object_key(single_result_url)
                                )
                                if info and info.get("size") is not None:
                                    result_bytes = b""
                                    total_size += info["size"]
                                else:
                                    result_bytes = await self.file_service.download_from_url(
                                        single_result_url
                                    )
                            else:
                                # 远程URL，下载文件
                                result_bytes = await self.file_service.download_from_url(
                                    single_result_url
                                )
                                target_ext = "png"
                                if task.type == TaskType.UPSCALE.value:
                                    save_photo_format = task_options.get("save_photo_format")
                                    image_format = (
                                        task_options.get("image_format")
                                        or task_options.get("image_ext")
                                        or ""
                                    ).lower()
                                    if save_photo_format == 1 or image_format in {"jpeg", "jpg"}:
                                        target_ext = "jpg"
                                    elif save_photo_format == 2 or image_format == "png":
                                        target_ext = "png"
                                filename = f"result_{task.task_id}_{idx}.{target_ext}"
                                # 保存结果文件（AI生成的图片可能分辨率和文件大小都很高，跳过验证）
                                final_url = await self.file_service.save_upload_file(
                                    result_bytes, filename, "results", validate_dimensions=False, validate_file_size=False
                                )
                                filename = final_url.split("/")[-1]
                    except Exception as exc:
                        can_skip_failure = self._can_skip_result_materialization_failure(
                            task,
                            len(result_urls),
                        )
                        self._log_task_event(
                            db,
                            task,
                            event="result_materialization_failed",
                            message=(
                                "Failed to download or persist downstream result file"
                                if not can_skip_failure
                                else "Skipped downstream result after download/persist failure"
                            ),
                            level="error" if not can_skip_failure else "warning",
                            details={
                                "resultIndex": idx,
                                "resultUrl": single_result_url,
                                "resultSource": result_source,
                                "downstream": downstream_details,
                                "error": str(exc),
                                "skipped": can_skip_failure,
                            },
                        )
                        db.commit()
                        if can_skip_failure:
                            continue
                        raise

                    final_result_urls.append(final_url)
                    result_filenames.append(filename)
                    preview_url, preview_filename = await self._maybe_create_result_preview(
                        db,
                        task,
                        result_index=idx,
                        result_url=final_url,
                        result_filename=filename,
                        result_bytes=result_bytes,
                    )
                    result_preview_urls.append(preview_url or "")
                    result_preview_filenames.append(preview_filename or "")
                    if result_bytes:
                        total_size += len(result_bytes)
                        if result_dimensions is None:
                            try:
                                result_info = await self.file_service.get_image_info(result_bytes)
                                result_dimensions = {
                                    "width": result_info["width"],
                                    "height": result_info["height"],
                                }
                            except Exception as exc:
                                logger.warning("获取结果图片尺寸失败: %s", exc)

                if not final_result_urls:
                    raise Exception("未获取到可保存的处理结果")

                # 合并结果URL和文件名
                final_result_url = ",".join(final_result_urls)
                result_filename = ",".join(result_filenames)

                db.refresh(task)
                current_token = (task.extra_metadata or {}).get("processing_token")
                if current_token != processing_token:
                    self._log_task_event(
                        db,
                        task,
                        event="processing_token_mismatch",
                        message="Skip completion due to newer processing token",
                        level="warning",
                        details={
                            "expected": processing_token,
                            "current": current_token,
                        },
                    )
                    db.commit()
                    return

                # 标记任务完成
                if any(result_preview_urls):
                    task.extra_metadata = with_result_previews(
                        task.extra_metadata,
                        result_preview_urls,
                        result_preview_filenames,
                    )

                task.mark_as_completed(
                    result_url=final_result_url,
                    result_filename=result_filename,
                    result_size=total_size,
                    processing_time=processing_time,
                )
                task.result_dimensions = result_dimensions

                adjustment_info = self._apply_partial_result_credit_adjustment(
                    task,
                    len(final_result_urls),
                )
                if adjustment_info["creditAdjustmentApplied"] > 0:
                    self._log_task_event(
                        db,
                        task,
                        event="partial_result_credit_adjustment",
                        message="Applied credit adjustment for partial extract pattern result",
                        details=adjustment_info,
                    )
                    db.commit()

                user = db.query(User).filter(User.id == task.user_id).first()
                if not user:
                    raise Exception(f"找不到用户 {task.user_id}")

                if adjustment_info["creditAdjustmentApplied"] > 0:
                    await self._refund_reserved_credits(
                        db,
                        task,
                        amount=adjustment_info["creditAdjustmentApplied"],
                        description=f"{task.type_name}部分出图退回",
                        reason="partial_extract_pattern_result",
                    )

                user.increment_processed_count()

                self._log_task_event(
                    db,
                    task,
                    event="task_completed",
                    message="Task completed successfully",
                    details={
                        "processingTime": processing_time,
                        "resultCount": len(final_result_urls),
                        "resultSize": total_size,
                    },
                )
                db.commit()

                if task.credits_used:
                    await self.credit_service.record_transaction(
                        db=db,
                        user_id=user.id,
                        amount=-task.credits_used,
                        source="processing",
                        description=f"{task.type_name}处理",
                        related_task_id=task.task_id,
                    )

                self._sync_batch_progress(db, task)
                db.commit()
                logger.info(f"Task {task_id} completed successfully")

            except Exception as e:
                if isinstance(e, (RunningHubPendingError, SeedreamPendingError, KrBananaPendingError)) and settings.task_watchdog_enabled:
                    db.refresh(task)
                    if (task.extra_metadata or {}).get("processing_token") != processing_token:
                        return
                    self._log_task_event(
                        db, task,
                        event=(
                            "krapi_8k_waiting" if isinstance(e, KrBananaPendingError)
                            else "seedream_waiting" if isinstance(e, SeedreamPendingError)
                            else "runninghub_waiting"
                        ),
                        message="Submitted upstream jobs await watchdog polling recovery",
                        details=e.to_debug_payload(truncate_large_fields=True),
                    )
                    db.commit()
                    # Keep processing and reserved credits; no new paid job on recovery.
                    return
                # 处理失败 - 保存详细错误信息供管理员查看
                import traceback
                from app.services.ai_client.exceptions import AIClientException

                error_msg = str(e)
                error_traceback = traceback.format_exc()

                # 区分下游API错误和服务自身错误
                error_code = "P006"  # 默认错误代码
                user_friendly_msg = "服务器火爆，重试一下。"  # 给用户看的友好提示

                # 检查是否是AIClientException，包含API响应详情
                if isinstance(e, AIClientException):
                    error_code = "API_ERROR"
                    # 获取详细的API错误信息（包含请求和响应）
                    detailed_error = e.get_detailed_error(truncate_large_fields=True)
                    admin_error_msg = f"[下游API错误]\n\n{detailed_error}\n\n调用栈:\n{error_traceback}"
                # 判断是否是下游API错误（旧方式，兼容未使用AIClientException的代码）
                elif any(keyword in error_msg for keyword in ["API", "即梦", "jimeng", "Liblib", "Meitu", "Vectorizer", "GQCH", "RunningHub"]):
                    error_code = "API_ERROR"
                    admin_error_msg = f"[下游API错误] {error_msg}\n\n调用栈:\n{error_traceback}"
                else:
                    error_code = "SERVICE_ERROR"
                    admin_error_msg = f"[服务内部错误] {error_msg}\n\n调用栈:\n{error_traceback}"

                # 保存详细错误信息到数据库（供管理员查看）
                db.refresh(task)
                current_token = (task.extra_metadata or {}).get("processing_token")
                if current_token != processing_token:
                    self._log_task_event(
                        db,
                        task,
                        event="processing_token_mismatch",
                        message="Skip failure update due to newer processing token",
                        level="warning",
                        details={
                            "expected": processing_token,
                            "current": current_token,
                        },
                    )
                    db.commit()
                    return

                refunded_credits = await self._refund_reserved_credits(
                    db,
                    task,
                    description=f"{task.type_name}处理失败退回",
                    reason="task_failed",
                )

                task.mark_as_failed(admin_error_msg, error_code)
                task.credits_used = to_decimal(0)
                self._sync_batch_progress(db, task)

                error_log_details = {
                    "errorCode": error_code,
                    "errorMessage": error_msg,
                    "traceback": error_traceback,
                    "refundedCredits": refunded_credits,
                }
                if isinstance(e, AIClientException):
                    error_log_details["downstreamError"] = e.to_debug_payload(
                        truncate_large_fields=True
                    )

                self._log_task_event(
                    db,
                    task,
                    event="task_failed",
                    message="Task failed during processing",
                    level="error",
                    details=error_log_details,
                )
                db.commit()
                logger.error(f"Task {task_id} failed with {error_code}: {error_msg}\n{error_traceback}")

        except Exception as e:
            logger.error(f"Unexpected error processing task {task_id}: {str(e)}")
            # Ensure tasks are not left stuck in processing/queued on pre-processing errors.
            try:
                task_ref = locals().get("task")
                db_ref = locals().get("db")
                if task_ref and db_ref:
                    import traceback

                    error_traceback = traceback.format_exc()
                    admin_error_msg = (
                        f"[服务内部错误] {str(e)}\n\n调用栈:\n{error_traceback}"
                    )
                    refunded_credits = await self._refund_reserved_credits(
                        db_ref,
                        task_ref,
                        description=f"{task_ref.type_name}处理失败退回",
                        reason="task_failed_preprocessing",
                    )
                    task_ref.mark_as_failed(admin_error_msg, "SERVICE_ERROR")
                    task_ref.credits_used = to_decimal(0)
                    self._log_task_event(
                        db_ref,
                        task_ref,
                        event="task_failed_preprocessing",
                        message="Unexpected error before task completion",
                        level="error",
                        details={
                            "errorCode": "SERVICE_ERROR",
                            "errorMessage": str(e),
                            "traceback": error_traceback,
                            "refundedCredits": refunded_credits,
                        },
                    )
                    db_ref.commit()
            except Exception:
                logger.exception(
                    "Failed to persist failure state for task %s after unexpected error",
                    task_id,
                )
        finally:
            if recovery_token is not None:
                runninghub_recovery.reset(recovery_token)
            if seedream_token is not None:
                seedream_recovery.reset(seedream_token)
            db.close()

    async def get_task_status(
        self, db: Session, task_id: str, user_id: int
    ) -> Optional[Task]:
        """获取任务状态"""
        task = (
            db.query(Task)
            .filter(Task.task_id == task_id, Task.user_id == user_id)
            .first()
        )
        return task

    async def get_user_tasks(
        self,
        db: Session,
        user_id: int,
        task_type: Optional[str] = None,
        status: Optional[str] = None,
        page: int = 1,
        limit: int = 20,
    ) -> Dict[str, Any]:
        """获取用户任务列表"""
        query = db.query(Task).filter(Task.user_id == user_id)

        if task_type:
            query = query.filter(Task.type == task_type)
        if status:
            query = query.filter(Task.status == status)

        # 分页
        total = query.count()
        tasks = query.offset((page - 1) * limit).limit(limit).all()

        return {
            "tasks": tasks,
            "pagination": {
                "page": page,
                "limit": limit,
                "total": total,
                "total_pages": (total + limit - 1) // limit,
            },
        }

    async def delete_task(self, db: Session, task_id: str, user_id: int) -> bool:
        """删除任务"""
        task = (
            db.query(Task)
            .filter(Task.task_id == task_id, Task.user_id == user_id)
            .first()
        )

        if not task:
            return False

        # 删除相关文件
        try:
            if task.original_image_url:
                await self.file_service.delete_file(task.original_image_url)
            if task.result_image_url:
                await self.file_service.delete_file(task.result_image_url)
        except Exception as e:
            logger.warning(f"Failed to delete files for task {task_id}: {str(e)}")

        # 删除任务记录
        db.delete(task)
        db.commit()

        logger.info(f"Deleted task {task_id}")
        return True

    async def estimate_credits(
        self,
        task_type: str,
        image_info: Dict[str, Any],
        user: User,
    ) -> Dict[str, Any]:
        """预估积分消耗"""
        service_key = self._resolve_service_key(task_type)
        unit_price = await self.membership_service.get_service_price(db, service_key)
        if unit_price is None:
            raise Exception("服务价格未配置，请联系管理员")

        final_credits = unit_price
        return {
            "unitPrice": to_float(unit_price),
            "estimatedCredits": to_float(final_credits),
            "finalCredits": to_float(final_credits),
            "quantity": 1,
            "canAfford": user.can_afford(final_credits),
            "currentBalance": to_float(user.credits),
            "currentBalance": to_float(user.credits),
        }
