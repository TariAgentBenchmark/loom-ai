import json
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest
from fastapi import FastAPI

from app.api.dependencies import get_current_user
from app.api.v1 import batch_processing, membership, processing
from app.core.database import get_db
from app.models.system_setting import SystemSetting
from app.models.task import Task
from app.services.ai_client.ai_client import AIClient
from app.services.ai_client.runninghub_client import RunningHubClient
from app.services.ai_model_route_service import (
    AI_MODEL_ROUTES_SETTING_KEY,
    EXTRACT_PATTERN_COMBINED_GENERAL2_ROUTE_KEY,
    AIModelRouteConfigError,
    AIModelRouteService,
)
from app.services.pattern_options import UnsupportedPatternType
from app.services.service_pricing import resolve_pricing_key


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "mode",
    [
        "general2", "general_2", "general-2", "positioning", "fine", "combined_detail",
        "general1", "general_model", "composite", "composite_t2", "compositet2", "unknown",
    ],
)
async def test_disabled_modes_rejected_before_upload_or_payment(db_session, monkeypatch, mode):
    app = FastAPI()
    app.include_router(processing.router)
    app.include_router(batch_processing.router)
    app.include_router(membership.router)
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=1)
    prepare = Mock(side_effect=AssertionError("unexpected upload"))
    for service in [processing.processing_service, batch_processing.batch_processing_service]:
        monkeypatch.setattr(service.file_service, "prepare_upload_image", prepare)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        for url, field in [("/extract-pattern", "image"), ("/batch/extract_pattern", "images")]:
            response = await client.post(
                url, data={"pattern_type": mode}, files={field: ("test.png", b"test", "image/png")}
            )
            assert response.status_code == 400, response.text
            assert "已停用" in response.json()["detail"]
        for params in [
            {"service_key": "extract_pattern", "pattern_type": mode},
            {"service_key": f"extract_pattern_{mode}"},
            {"service_key": f"extract_pattern_{mode}", "pattern_type": "general"},
        ]:
            response = await client.get("/service-cost", params=params)
            assert response.status_code == 404
    prepare.assert_not_called()
    assert db_session.query(Task).count() == 0
    with pytest.raises(UnsupportedPatternType):
        await AIClient.__new__(AIClient).extract_pattern(b"test", {"pattern_type": mode})


def test_remove_stale_routes_without_changing_combined_selection(db_session):
    service = AIModelRouteService()
    retired = {"extract_pattern.general_2", "extract_pattern.positioning", "extract_pattern.fine"}
    selected = {"provider": "krapi", "model": "T香蕉3-4K"}
    combined = EXTRACT_PATTERN_COMBINED_GENERAL2_ROUTE_KEY
    row = SystemSetting(
        key=AI_MODEL_ROUTES_SETTING_KEY,
        value=json.dumps({key: selected for key in [*retired, combined]}),
    )
    db_session.add(row)
    db_session.commit()
    routes = {r["routeKey"]: r for r in service.get_admin_routes(db_session)["routes"]}
    assert not retired.intersection(routes)
    assert routes[combined]["model"] == selected["model"]
    for key in retired:
        with pytest.raises(AIModelRouteConfigError):
            service.update_routes(db_session, [{"routeKey": key, **selected}])
    service.update_routes(db_session, [{"routeKey": combined, **selected}])
    saved = json.loads(row.value)
    assert not retired.intersection(saved)
    assert saved[combined] == selected
    assert "extract_pattern.combined_t2.gemini" in saved


@pytest.mark.asyncio
async def test_runninghub_requires_explicit_settings_before_upload():
    client = RunningHubClient(api_key="test-key")
    client._upload_file = Mock(side_effect=AssertionError("unexpected upload"))
    for args in [(None, "1", "image"), ("workflow", None, "image"), ("workflow", "1", None)]:
        with pytest.raises(Exception, match="RunningHub"):
            await client.run_workflow_with_custom_nodes(b"test", *args)
    client._upload_file.assert_not_called()


@pytest.mark.parametrize("mode", ["general_1", "combined_t2"])
@pytest.mark.parametrize("count", [1, 2, 4])
def test_active_price_keys_agree_with_task_options(mode, count):
    key = f"extract_pattern_{mode}_{count}img"
    options = {"pattern_type": mode, "num_images": count}
    assert resolve_pricing_key(key) == resolve_pricing_key("extract_pattern", options) == key
