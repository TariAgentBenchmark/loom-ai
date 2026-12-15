import logging
import asyncio
import time
from copy import deepcopy
from datetime import timedelta
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models.user import User
from app.services.batch_processing_service import BatchProcessingService
from app.services.auth_service import AuthService
from app.api.dependencies import get_current_user
from app.schemas.common import SuccessResponse
from app.utils.exceptions import UserFacingException
from app.utils.task_errors import mask_task_error_message
from app.utils.streaming_downloads import build_download_response
from app.services.tuzi_banana_options import resolve_prompt_edit_options

router = APIRouter()
batch_processing_service = BatchProcessingService()
auth_service = AuthService()
logger = logging.getLogger(__name__)

BATCH_STATUS_CACHE_TTL_SECONDS = 1.0
BATCH_DOWNLOAD_TOKEN_EXPIRE_SECONDS = 300
_batch_status_cache: dict[tuple[str, int, bool], tuple[float, dict]] = {}
_batch_status_locks: dict[tuple[str, int, bool], asyncio.Lock] = {}


@router.post("/batch/{task_type}")
async def create_batch_task(
    task_type: str,
    images: List[UploadFile] = File(...),
    reference_image: Optional[UploadFile] = File(None),
    instruction: Optional[str] = Form(None),
    model: str = Form("new"),
    preset: Optional[str] = Form(None),
    pattern_type: Optional[str] = Form(None),
    embroidery_mode: Optional[str] = Form(None),
    quality: Optional[str] = Form(None),
    aspect_ratio: Optional[str] = Form(None),
    width: Optional[int] = Form(None),
    height: Optional[int] = Form(None),
    num_images: Optional[int] = Form(None),
    upscale_engine: Optional[str] = Form(None),
    scale_factor: Optional[int] = Form(None),
    expand_top: Optional[float] = Form(None),
    expand_bottom: Optional[float] = Form(None),
    expand_left: Optional[float] = Form(None),
    expand_right: Optional[float] = Form(None),
    expand_ratio: Optional[str] = Form(None),
    expand_prompt: Optional[str] = Form(None),
    seam_direction: Optional[int] = Form(None),
    seam_fit: Optional[float] = Form(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """创建批量处理任务"""
    try:
        # 验证任务类型
        valid_types = [
            "prompt_edit", "seamless", "vectorize", "extract_pattern",
            "remove_watermark", "denoise", "embroidery", "flat_to_3d",
            "upscale", "expand_image", "seamless_loop"
        ]
        
        if task_type not in valid_types:
            raise HTTPException(status_code=400, detail=f"不支持的任务类型: {task_type}")
        
        options = {}
        if task_type == "prompt_edit":
            try:
                options = resolve_prompt_edit_options(model, instruction, preset)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc

        # 读取所有图片
        images_data = []
        for image in images:
            image_bytes = await image.read()
            images_data.append((image_bytes, image.filename))
        
        logger.info(f"Batch upload: {len(images_data)} images, total size: {sum(len(b) for b, _ in images_data) / 1024 / 1024:.2f} MB")
        
        # 读取基准图（仅用于 prompt_edit）
        reference_image_data = None
        if reference_image and task_type == "prompt_edit":
            reference_bytes = await reference_image.read()
            reference_image_data = (reference_bytes, reference_image.filename)
            logger.info(f"Reference image uploaded: {reference_image.filename}, size: {len(reference_bytes) / 1024 / 1024:.2f} MB")
        
        if task_type == "extract_pattern":
            options["pattern_type"] = pattern_type or "combined"
            options["quality"] = quality or "standard"
            if num_images is not None:
                options["num_images"] = num_images

        if task_type == "embroidery":
            options["embroidery_mode"] = embroidery_mode or "embroidery"
        
        if task_type == "upscale":
            options["engine"] = (upscale_engine or "meitu_v2").strip().lower() or "meitu_v2"
            options["scale_factor"] = scale_factor or 2
        
        # 添加分辨率参数
        if aspect_ratio:
            options["aspect_ratio"] = aspect_ratio
        if width:
            options["width"] = width
        if height:
            options["height"] = height

        if task_type in ["expand_image", "seamless_loop"]:
            if expand_ratio:
                options["expand_ratio"] = expand_ratio
            if expand_prompt:
                options["prompt"] = expand_prompt.strip()
            if expand_top is not None:
                options["expand_top"] = expand_top
            if expand_bottom is not None:
                options["expand_bottom"] = expand_bottom
            if expand_left is not None:
                options["expand_left"] = expand_left
            if expand_right is not None:
                options["expand_right"] = expand_right

        if task_type == "seamless_loop":
            if seam_direction is not None:
                options["direction"] = seam_direction
            if seam_fit is not None:
                options["fit"] = seam_fit
        
        # 创建批量任务
        batch_task = await batch_processing_service.create_batch_task(
            db=db,
            user=current_user,
            task_type=task_type,
            images_data=images_data,
            options=options,
            base_image=reference_image_data
        )
        
        return SuccessResponse(
            data={
                "batchId": batch_task.batch_id,
                "status": batch_task.status,
                "totalImages": batch_task.total_images,
                "estimatedTime": batch_task.estimated_time,
                "totalCreditsUsed": float(batch_task.total_credits_used),
                "createdAt": batch_task.created_at
            },
            message=f"批量任务创建成功，共 {batch_task.total_images} 张图片"
        )
        
    except HTTPException:
        raise
    except UserFacingException as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    except Exception as e:
        logger.error(f"Failed to create batch task: {str(e)}", exc_info=True)
        error_msg = str(e)
        if "积分不足" in error_msg:
            raise HTTPException(status_code=400, detail=error_msg)
        raise HTTPException(status_code=500, detail="服务器火爆，重试一下。")


@router.get("/batch/status/{batch_id}")
async def get_batch_status(
    batch_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """获取批量任务状态"""
    try:
        cache_key = (batch_id, current_user.id, bool(current_user.is_admin))
        now = time.monotonic()
        cached_entry = _batch_status_cache.get(cache_key)
        if cached_entry and now - cached_entry[0] < BATCH_STATUS_CACHE_TTL_SECONDS:
            return SuccessResponse(
                data=deepcopy(cached_entry[1]),
                message="获取批量任务状态成功"
            )

        lock = _batch_status_locks.setdefault(cache_key, asyncio.Lock())
        async with lock:
            now = time.monotonic()
            cached_entry = _batch_status_cache.get(cache_key)
            if cached_entry and now - cached_entry[0] < BATCH_STATUS_CACHE_TTL_SECONDS:
                return SuccessResponse(
                    data=deepcopy(cached_entry[1]),
                    message="获取批量任务状态成功"
                )

            status = await batch_processing_service.get_batch_status(db, batch_id, current_user.id)
        
            if not status:
                raise HTTPException(status_code=404, detail="批量任务不存在")

            if not current_user.is_admin and status.get("tasks"):
                for task in status["tasks"]:
                    task["errorMessage"] = mask_task_error_message(
                        task.get("errorMessage"),
                        None,
                        is_admin=False,
                    )

            _batch_status_cache[cache_key] = (time.monotonic(), deepcopy(status))
        
        return SuccessResponse(
            data=deepcopy(status),
            message="获取批量任务状态成功"
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to get batch status: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail="服务器火爆，重试一下。")



@router.get("/batch/download/{batch_id}")
async def download_batch_results(
    batch_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """获取批量任务结果下载链接"""
    try:
        result_files = await batch_processing_service.get_batch_download_urls(db, batch_id, current_user.id)
        
        if not result_files:
            raise HTTPException(status_code=404, detail="批量任务不存在或没有已完成的结果")
        
        return SuccessResponse(
            data={
                "files": result_files
            },
            message="获取下载链接成功"
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to get batch download URLs: {str(e)}", exc_info=True)
        error_msg = str(e)
        if "尚未完成" in error_msg or "没有已完成" in error_msg:
            raise HTTPException(status_code=400, detail=error_msg)
        raise HTTPException(status_code=500, detail="服务器火爆,重试一下。")


@router.post("/batch/download/{batch_id}/download-token")
async def create_batch_download_token(
    batch_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """创建批量结果短期下载令牌，用于原生流式 ZIP 下载。"""
    try:
        result_files = await batch_processing_service.get_batch_download_urls(
            db,
            batch_id,
            current_user.id,
        )

        if not result_files:
            raise HTTPException(status_code=404, detail="批量任务不存在或没有已完成的结果")

        token = auth_service.create_access_token(
            {
                "sub": current_user.user_id,
                "scope": "batch_result_download",
                "batch_id": batch_id,
            },
            expires_delta=timedelta(seconds=BATCH_DOWNLOAD_TOKEN_EXPIRE_SECONDS),
        )

        return SuccessResponse(
            data={
                "token": token,
                "expiresIn": BATCH_DOWNLOAD_TOKEN_EXPIRE_SECONDS,
            },
            message="下载链接创建成功",
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error("Failed to create batch download token: %s", str(e), exc_info=True)
        error_msg = str(e)
        if "尚未完成" in error_msg or "没有已完成" in error_msg:
            raise HTTPException(status_code=400, detail=error_msg)
        raise HTTPException(status_code=500, detail="服务器火爆,重试一下。")


@router.get("/batch/download/{batch_id}/stream-download")
async def stream_batch_download_results(
    batch_id: str,
    token: str,
    db: Session = Depends(get_db),
):
    """通过短期令牌流式下载批量任务结果 ZIP。"""
    try:
        payload = auth_service.verify_token(token)
        if not payload or payload.get("scope") != "batch_result_download":
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="下载链接无效")

        if payload.get("batch_id") != batch_id:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="下载链接无效")

        user_id = payload.get("sub")
        if not user_id:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="下载链接无效")

        user = db.query(User).filter(User.user_id == user_id).first()
        if not user:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="下载链接无效")

        if user.status.value != "active":
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="账户已被暂停")

        result_files = await batch_processing_service.get_batch_download_urls(
            db,
            batch_id,
            user.id,
        )

        if not result_files:
            raise HTTPException(status_code=404, detail="批量任务不存在或没有已完成的结果")

        from app.services.file_service import FileService
        return await build_download_response(
            FileService(),
            [
                (file_info["url"], file_info.get("filename", ""))
                for file_info in result_files
            ],
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error("Failed to stream batch download: %s", str(e), exc_info=True)
        error_msg = str(e)
        if "尚未完成" in error_msg or "没有已完成" in error_msg:
            raise HTTPException(status_code=400, detail=error_msg)
        raise HTTPException(status_code=500, detail="服务器火爆,重试一下。")
