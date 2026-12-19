import json
from contextlib import asynccontextmanager
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from PIL import Image

from app.core.config import settings
from app.services.ai_client import krapi_banana_8k as kr
from app.services.ai_client.ai_client import AIClient
from app.services.ai_client.exceptions import AIClientException
from app.services.ai_model_route_service import AIModelRouteConfigError, AIModelRouteService
from app.services.ai_route_catalog import PROMPT_EDIT_8K_ROUTE, UPSCALE_8K_ROUTE
from app.services.processing_service import ProcessingService
from app.services.tuzi_banana_options import TRANSPARENT_PRESET, TUZI_UPSCALE_PROMPT

KR = {"provider": "krapi", "model": "T香蕉3-8K"}
EDIT = {"model": "tuzi_banana_8k", "instruction": "改蓝色"}
HD = {"engine": "tuzi_8k"}
POLLING = {"status": "polling", "provider": "krapi", "taskId": "task_123"}


def jpeg(size):
    with Image.new("RGB", (size, size), "blue") as source, BytesIO() as buf:
        source.save(buf, "JPEG")
        return buf.getvalue()


@pytest.mark.parametrize(
    "kind,options,key",
    [
        ("prompt_edit", EDIT, PROMPT_EDIT_8K_ROUTE),
        ("upscale", HD, UPSCALE_8K_ROUTE),
    ],
)
def test_admin_only_independent_8k_selection(db_session, monkeypatch, kind, options, key):
    service = AIModelRouteService()
    monkeypatch.setattr(settings, "krapi_api_key", "")
    update = [{"routeKey": key, **KR}]
    with pytest.raises(AIModelRouteConfigError, match="凭据"):
        service.update_routes(db_session, update)
    monkeypatch.setattr(settings, "krapi_api_key", "offline-test")
    routes = service.update_routes(db_session, update)["routes"]
    assert {
        r["routeKey"] for r in routes if any(KR["model"] in p["models"] for p in r["providers"])
    } == {
        PROMPT_EDIT_8K_ROUTE,
        UPSCALE_8K_ROUTE,
    }
    other = UPSCALE_8K_ROUTE if key == PROMPT_EDIT_8K_ROUTE else PROMPT_EDIT_8K_ROUTE
    assert service.get_effective_route(db_session, other)["provider"] == "tuzi"
    for model in ["T香蕉3-4K", "T香蕉2", "T香蕉3"]:
        with pytest.raises(AIModelRouteConfigError):
            service.update_routes(
                db_session, [{"routeKey": key, "provider": "krapi", "model": model}]
            )
    old = service.apply_route_snapshot(db_session, kind, options, overwrite=False)
    assert old["ai_model_routes"][key]["provider"] == "tuzi"
    new = service.apply_route_snapshot(db_session, kind, old, overwrite=True)
    assert new["ai_model_routes"] == {key: KR}
    desc = ProcessingService()._describe_downstream(kind, new)
    assert (desc["provider"], desc["model"], desc["resolution"]) == (
        "krapi_banana_8k",
        "T香蕉3",
        "8K",
    )


@pytest.mark.asyncio
async def test_dispatch_8k_only_and_no_tuzi_fallback():
    client = AIClient.__new__(AIClient)
    client.tuzi_banana_client = SimpleNamespace(generate=AsyncMock())
    client.krapi_banana_8k_client = SimpleNamespace(
        generate=AsyncMock(side_effect=RuntimeError("failed"))
    )
    client._ensure_image_bytes = AsyncMock(return_value=b"source")
    routes = {PROMPT_EDIT_8K_ROUTE: KR, UPSCALE_8K_ROUTE: KR}
    with pytest.raises(RuntimeError):
        await client.prompt_edit_image(
            b"source",
            {
                **EDIT,
                "instruction": TRANSPARENT_PRESET,
                "secondary_image_bytes": b"ref",
                "ai_model_routes": routes,
            },
        )
    call = client.krapi_banana_8k_client.generate.await_args
    assert (
        call.args == ([b"source", b"ref"], TRANSPARENT_PRESET, "8K") and call.kwargs["transparent"]
    )
    with pytest.raises(RuntimeError):
        await client.upscale_image("x", options={**HD, "ai_model_routes": routes})
    assert client.krapi_banana_8k_client.generate.await_args.args == (
        [b"source"],
        TUZI_UPSCALE_PROMPT,
        "8K",
    )
    client.tuzi_banana_client.generate.assert_not_awaited()
    for mode in ["tuzi_banana_2k", "tuzi_banana_4k"]:
        await client.prompt_edit_image(
            b"source", {**EDIT, "model": mode, "ai_model_routes": routes}
        )
    assert client.tuzi_banana_client.generate.await_count == 2
    assert client.krapi_banana_8k_client.generate.await_count == 2


@pytest.fixture
def client(monkeypatch):
    @asynccontextmanager
    async def slot(name, **kwargs):
        assert name == "krapi_gemini"
        yield

    async def run(name, factory, **kwargs):
        assert name == "krapi_banana_8k"
        return await factory()

    monkeypatch.setattr(kr.api_limiter, "slot", slot)
    monkeypatch.setattr(kr.api_limiter, "run", run)
    monkeypatch.setattr(settings, "krapi_api_key", "fake-kr-key")
    monkeypatch.setattr(settings, "krapi_base_url", "https://kr.test")
    obj = kr.KrapiBanana8KClient()
    obj.task_poll_interval_seconds = 0
    return obj


@pytest.mark.asyncio
async def test_paid_post_once_then_resume_with_get_and_save_validated_bytes(client, monkeypatch):
    raw = jpeg(8192)
    source = jpeg(64)
    checkpoints, methods = [], []
    save = AsyncMock(return_value="/files/results/kr.jpg")
    monkeypatch.setattr(kr, "FileService", lambda: SimpleNamespace(save_upload_file=save))

    async def api(self, req):
        methods.append(req.method)
        if req.url.host == "pic.krapi.cn":
            assert req.method == "GET" and "authorization" not in req.headers
            return httpx.Response(200, content=raw)
        assert req.headers["authorization"] == "Bearer fake-kr-key"
        if req.method == "POST":
            assert checkpoints == [{"status": "submitting", "provider": "krapi"}]
            assert req.url.path == "/v1beta/models/T香蕉3:generateContent"
            body = json.loads(req.content)
            assert body["generationConfig"]["imageConfig"] == {
                "imageSize": "8K",
                "aspectRatio": "1:1",
            }
            parts = body["contents"][0]["parts"]
            assert len(parts) == 3 and parts[0]["text"] == "改蓝色"
            return httpx.Response(
                200, json={"object": "image.task", "task_id": "task_123", "status": "queued"}
            )
        assert req.url.path == "/v1/images/tasks/task_123"
        assert checkpoints[-1] == POLLING
        if methods.count("GET") == 1:
            return httpx.Response(503)
        return httpx.Response(
            200,
            json={
                "status": "succeeded",
                "result": {
                    "candidates": [],
                    "data": [{"url": "https://pic.krapi.cn/test?sign=private"}],
                },
            },
        )

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", api)
    args = ([source, source], "改蓝色", "8K")
    with pytest.raises(kr.KrBananaPendingError):
        await client.generate(*args, aspect_ratio="1:1", checkpoint=checkpoints.append)
    assert checkpoints[-1] == POLLING
    for _ in range(2):
        assert (
            await client.generate(*args, state=checkpoints[-1], checkpoint=checkpoints.append)
            == save.return_value
        )
    assert methods == ["POST", "GET", "GET", "GET"]
    assert checkpoints[-1]["width"] == checkpoints[-1]["height"] == 8192
    assert "private" not in str(checkpoints)
    save.assert_awaited_once()
    assert save.await_args.args[0] == raw


@pytest.mark.asyncio
async def test_submission_unknown_never_reposts_and_transparent_flag_survives(client, monkeypatch):
    calls, checkpoints = [], []

    async def post(self, request):
        calls.append(request.method)
        config = json.loads(request.content)["generationConfig"]["imageConfig"]
        assert config == {"imageSize": "8K", "background": "TRANSPARENT"}
        return httpx.Response(502)

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", post)
    args = ([jpeg(64)], TRANSPARENT_PRESET, "8K")
    with pytest.raises(AIClientException, match="502"):
        await client.generate(*args, transparent=True, checkpoint=checkpoints.append)
    with pytest.raises(AIClientException, match="未自动重发"):
        await client.generate(*args, state=checkpoints[-1])
    assert calls == ["POST"]


@pytest.mark.asyncio
@pytest.mark.parametrize("case", ["small", "opaque", "redirect", "wrong_host", "oversize"])
async def test_kr_8k_never_delivers_invalid_output(client, case, monkeypatch):
    url = "https://pic.krapi.cn/image?signature=private"
    if case == "wrong_host":
        url = "https://pic.krapi.cn.invalid/x"
    if case == "oversize":
        monkeypatch.setattr(kr, "MAX_IMAGE_BYTES", 20)
    monkeypatch.setattr(client, "_poll_result", AsyncMock(return_value={"url": url}))
    calls = []

    async def get(self, req):
        calls.append(req.method)
        if case == "redirect":
            return httpx.Response(302, headers={"location": "https://example.org/"})
        return httpx.Response(200, content=jpeg(8192 if case == "opaque" else 4096))

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", get)
    with pytest.raises(AIClientException) as exc:
        await client.generate(
            [b"unused"], "test", "8K", state=POLLING, transparent=case == "opaque"
        )
    assert "private" not in str(exc.value)
    assert calls == ([] if case == "wrong_host" else ["GET"])
    if case == "small":
        assert "未返回所选 8K" in str(exc.value)
    if case == "opaque":
        assert "透明底" in str(exc.value)
