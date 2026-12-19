from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from app.api.dependencies import get_current_user
from app.api.v1 import batch_processing, processing
from app.core.database import get_db
from app.models.credit import CreditTransaction
from app.models.task import Task
from app.models.user import User, UserStatus
from app.services.ai_client.tuzi_banana_client import TUZI_BANANA_STATE_KEY
from app.services.processing_service import ProcessingService
from app.services.tuzi_banana_options import TRANSPARENT_PRESET, TUZI_PROMPT_PRESETS
from fastapi import FastAPI


@pytest.mark.asyncio
async def test_single_and_batch_routes_forward_modes_and_references(monkeypatch):
    app = FastAPI()
    app.include_router(processing.router, prefix="/processing")
    app.include_router(batch_processing.router)
    app.dependency_overrides[get_db] = lambda: None
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=42)
    now = datetime.now(UTC)
    single = AsyncMock(
        return_value=SimpleNamespace(
            task_id="task",
            status="queued",
            estimated_time=60,
            created_at=now,
            credits_used=Decimal(2),
            extra_metadata={},
        )
    )
    batch = AsyncMock(
        return_value=SimpleNamespace(
            batch_id="batch",
            status="queued",
            total_images=1,
            estimated_time=60,
            created_at=now,
            total_credits_used=Decimal(2),
        )
    )
    monkeypatch.setattr(processing.processing_service, "create_task", single)
    monkeypatch.setattr(
        batch_processing.batch_processing_service, "create_batch_task", batch
    )
    image = ("sample.png", b"primary", "image/png")
    reference = ("reference.png", b"reference", "image/png")
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        r = await client.post(
            "/processing/prompt-edit",
            files={"image": image, "image2": reference},
            data={"model": "tuzi_banana_8k", "instruction": "编辑过的指令"},
        )
        assert r.status_code == 200, r.text
        assert single.await_args.kwargs["options"] == {
            "model": "tuzi_banana_8k",
            "instruction": "编辑过的指令",
        }
        assert single.await_args.kwargs["image_bytes_secondary"] == b"reference"

        r = await client.post(
            "/batch/prompt_edit",
            files={"images": image, "reference_image": reference},
            data={"model": "tuzi_banana_4k", "instruction": "编辑过的批量指令"},
        )
        assert r.status_code == 200, r.text
        assert batch.await_args.kwargs["options"] == {
            "model": "tuzi_banana_4k",
            "instruction": "编辑过的批量指令",
        }
        assert batch.await_args.kwargs["base_image"] == (b"reference", "reference.png")

        for path, upload_field, method in [
            ("/processing/prompt-edit", "image", single),
            ("/batch/prompt_edit", "images", batch),
        ]:
            model = "tuzi_banana_8k"
            for preset, expected in TUZI_PROMPT_PRESETS.items():
                r = await client.post(
                    path,
                    files={upload_field: image},
                    data={"model": model, "preset": preset},
                )
                assert r.status_code == 200, r.text
                assert method.await_args.kwargs["options"] == {
                    "model": model,
                    "preset": preset,
                    "instruction": expected,
                }
            r = await client.post(
                path,
                files={upload_field: image},
                data={
                    "model": model,
                    "preset": "remove_background",
                    "instruction": "手写优先",
                },
            )
            assert r.status_code == 200, r.text
            assert method.await_args.kwargs["options"] == {
                "model": model,
                "instruction": "手写优先",
            }
            assert (
                method.await_args.kwargs["options"]["instruction"] != TRANSPARENT_PRESET
            )
            calls = method.await_count
            for invalid in [
                {"model": "new", "preset": "remove_background"},
                {"model": model, "preset": "unknown"},
                {"model": model},
            ]:
                r = await client.post(path, files={upload_field: image}, data=invalid)
                assert r.status_code == 400
            assert method.await_count == calls

        r = await client.post(
            "/processing/upscale", files={"image": image}, data={"engine": "tuzi_8k"}
        )
        assert r.status_code == 200, r.text
        assert single.await_args.kwargs["options"]["engine"] == "tuzi_8k"

        r = await client.post(
            "/batch/upscale",
            files={"images": image},
            data={"upscale_engine": "tuzi_8k"},
        )
        assert r.status_code == 200, r.text
        assert batch.await_args.kwargs["options"]["engine"] == "tuzi_8k"


@pytest.mark.asyncio
@pytest.mark.parametrize("initial", ["submitting", "completed", "fresh", "kr_pending", "kr_submitting"])
async def test_native_task_restart_refunds_unknown_and_delivers_cached_output(
    db_session, monkeypatch, initial
):
    user = User(
        user_id="qa-banana",
        phone="fake-phone",
        hashed_password="test",
        status=UserStatus.ACTIVE,
        credits=Decimal("7.50"),
    )
    db_session.add(user)
    db_session.flush()
    saved = {
        "status": "completed",
        "resultRef": "/files/results/native.png",
        "width": 8192,
        "height": 8192,
    }
    tracked = {"creditsReserved": True, "reservedCredits": 2.5}
    if initial != "fresh":
        tracked[TUZI_BANANA_STATE_KEY] = (
            saved if initial == "completed" else {"status": "submitting"}
        )
    options = {"model": "tuzi_banana_8k", "instruction": "改颜色"}
    if initial.startswith("kr_"):
        options["ai_model_routes"] = {
            "prompt_edit.tuzi_banana_8k": {"provider": "krapi", "model": "T香蕉3-8K"}
        }
        if initial == "kr_pending":
            tracked.pop(TUZI_BANANA_STATE_KEY)
    task = Task(
        task_id="tuzi-qa-task",
        user_id=user.id,
        type="prompt_edit",
        status="queued",
        original_image_url="/files/originals/example.png",
        original_filename="example.png",
        original_file_size=1,
        options=options,
        credits_used=Decimal("2.50"),
        extra_metadata=tracked,
    )
    db_session.add(task)
    db_session.commit()
    from sqlalchemy.orm import sessionmaker

    monkeypatch.setattr(
        "app.core.database.SessionLocal", sessionmaker(bind=db_session.bind)
    )
    service = ProcessingService()
    monkeypatch.setattr(
        service.file_service, "read_file", AsyncMock(return_value=b"image")
    )
    monkeypatch.setattr(
        service.file_service,
        "ensure_accessible_url",
        AsyncMock(return_value="/files/originals/example.png"),
    )
    limiter = AsyncMock(
        side_effect=AssertionError(
            "A recovered task must not reserve another upstream slot"
        )
    )
    monkeypatch.setattr(
        "app.services.ai_client.tuzi_banana_client.api_limiter.run", limiter
    )
    if initial == "fresh":

        async def simulate_done(_image, options):
            options["_tuzi_banana_checkpoint"]({"status": "submitting"})
            options["_tuzi_banana_checkpoint"](saved)
            return saved["resultRef"]

        monkeypatch.setattr(
            "app.services.processing_service.ai_client.prompt_edit_image", simulate_done
        )
    if initial == "kr_pending":
        from app.core.config import settings
        from app.services.ai_client.krapi_banana_8k import KrBananaPendingError

        monkeypatch.setattr(settings, "task_watchdog_enabled", True)
        polling = {"status": "polling", "provider": "krapi", "taskId": "task_123"}

        async def simulate_kr(*args, state, checkpoint, **kwargs):
            if not state:
                checkpoint({"status": "submitting", "provider": "krapi"})
                checkpoint(polling)
                raise KrBananaPendingError("pending", api_name="krapi_banana_8k")
            assert state == polling
            checkpoint(saved)
            return saved["resultRef"]

        monkeypatch.setattr(
            "app.services.processing_service.ai_client.krapi_banana_8k_client.generate", simulate_kr
        )
        await service._process_task_async(task.task_id)
        db_session.refresh(task)
        assert task.status == "processing"
        assert task.extra_metadata[TUZI_BANANA_STATE_KEY] == polling
        assert db_session.query(CreditTransaction).filter_by(related_task_id=task.task_id).count() == 0
        task.status = "queued"
        db_session.commit()
    await service._process_task_async(task.task_id)
    db_session.refresh(task)
    db_session.refresh(user)
    ledger = (
        db_session.query(CreditTransaction)
        .filter_by(related_task_id=task.task_id)
        .one()
    )
    if initial in {"submitting", "kr_submitting"}:
        assert task.status == "failed"
        assert task.credits_used == 0
        assert ledger.source == "processing_refund" and ledger.amount == Decimal("2.50")
        assert user.credits == Decimal("10.00")
    else:
        assert task.status == "completed"
        assert task.result_image_url == saved["resultRef"]
        assert task.result_dimensions == {"width": 8192, "height": 8192}
        assert task.extra_metadata[TUZI_BANANA_STATE_KEY] == saved
        assert ledger.source == "processing" and ledger.amount == Decimal("-2.50")
        assert user.credits == Decimal("7.50")
    limiter.assert_not_awaited()
