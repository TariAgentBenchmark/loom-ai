import asyncio
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.core.config import settings
from app.services.ai_client.ai_client import (
    AIClient,
    _COMBINED_T2_GEMINI_PROMPT_VARIANT_2,
    _COMBINED_T2_GEMINI_PROMPT_VARIANT_3,
    SEEDREAM_PATTERN_PROMPT,
)
from app.services.ai_client.seedream_recovery import SeedreamRecovery, seedream_recovery
from app.services.ai_route_catalog import COMBINED_RH_ROUTE
from app.services.ai_model_route_service import (
    AI_MODEL_ROUTES_OPTION_KEY,
    EXTRACT_PATTERN_COMBINED_GENERAL2_ROUTE_KEY,
    EXTRACT_PATTERN_COMBINED_T2_ROUTE_KEY,
)


def _build_client() -> AIClient:
    client = AIClient.__new__(AIClient)
    client.image_utils = SimpleNamespace(
        _build_pattern_prompt=lambda pattern_type: f"prompt:{pattern_type}",
        extract_pattern=None,
        apyi_gemini_client=SimpleNamespace(
            generate_image_preview=None,
            _extract_image_url=lambda _result: None,
        ),
    )
    client.apyi_gemini_client = SimpleNamespace(
        generate_image_preview=None,
        _extract_image_url=lambda _result: None,
    )
    client.tuzi_gemini_client = SimpleNamespace(
        generate_image_preview=None,
        _extract_image_url=lambda _result: None,
    )
    client.tuzi_openai_client = SimpleNamespace(edit_image=None, extract_image_url=None)
    client.haoee_gemini_client = SimpleNamespace(
        generate_image_preview=None,
        _extract_image_url=lambda _result: None,
    )
    client.krapi_gemini_client = SimpleNamespace(
        generate_image_preview=None,
        _extract_image_url=lambda _result: None,
    )
    client.runninghub_client = SimpleNamespace(run_workflow_with_custom_nodes=None)
    client.seedream_client = SimpleNamespace(generate=AsyncMock(side_effect=RuntimeError("Seedream unavailable")))
    return client


@pytest.mark.asyncio
async def test_extract_pattern_combined_runs_four_fixed_branches(monkeypatch):
    client = _build_client()
    seedream_calls = []

    async def fake_apyi_generate_image_preview(*_args, **_kwargs):
        await asyncio.sleep(0.01)
        return {"candidates": [{"content": {"parts": [{"text": "https://example.com/general.png"}]}}]}

    async def fast_seedream(**kwargs):
        seedream_calls.append(kwargs)
        return ["https://example.com/seedream.png"]

    async def fast_edit_image(**_kwargs):
        return {"data": [{"url": "https://example.com/gpt2.png"}]}

    async def fast_runninghub(**_kwargs):
        return ["https://example.com/runninghub.png"]

    monkeypatch.setattr(settings, "extract_pattern_combined_branch_timeout_seconds", 180)
    monkeypatch.setattr(settings, "extract_pattern_combined_early_return_success_count", 3)
    monkeypatch.setattr(client.seedream_client, "generate", fast_seedream)
    monkeypatch.setattr(
        client.apyi_gemini_client,
        "generate_image_preview",
        fake_apyi_generate_image_preview,
    )
    monkeypatch.setattr(
        client.apyi_gemini_client,
        "_extract_image_url",
        lambda _result: "https://example.com/general.png",
    )
    monkeypatch.setattr(
        client.runninghub_client,
        "run_workflow_with_custom_nodes",
        fast_runninghub,
    )
    monkeypatch.setattr(client.tuzi_openai_client, "edit_image", fast_edit_image)
    monkeypatch.setattr(
        client.tuzi_openai_client,
        "extract_image_url",
        lambda result: result["data"][0]["url"],
    )

    result = await client._extract_pattern_combined(
        b"fake-image",
        {"original_image_url": "https://example.com/source.png", "aspect_ratio": "1:1"},
    )

    assert set(result.split(",")) == {
        "https://example.com/general.png",
        "https://example.com/gpt2.png",
        "https://example.com/runninghub.png",
        "https://example.com/seedream.png",
    }
    assert seedream_calls == [
        {"images": [b"fake-image"], "prompt": SEEDREAM_PATTERN_PROMPT, "ratio": "1:1", "slot": "combined_detail"}
    ]


@pytest.mark.asyncio
async def test_extract_pattern_combined_allows_timeouts_when_other_branches_succeed(monkeypatch):
    client = _build_client()

    async def fake_apyi_generate_image_preview(*_args, **_kwargs):
        return {"candidates": [{"content": {"parts": [{"text": "https://example.com/general.png"}]}}]}

    async def fast_seedream(**kwargs):
        assert kwargs["slot"] == "combined_detail"
        return ["https://example.com/seedream.png"]

    async def fast_edit_image(**_kwargs):
        return {"data": [{"url": "https://example.com/gpt2.png"}]}

    async def slow_runninghub(**_kwargs):
        await asyncio.sleep(1)
        return ["https://example.com/runninghub.png"]

    monkeypatch.setattr(settings, "extract_pattern_combined_branch_timeout_seconds", 0.05)
    monkeypatch.setattr(settings, "extract_pattern_combined_early_return_success_count", 4)
    monkeypatch.setattr(client.seedream_client, "generate", fast_seedream)
    monkeypatch.setattr(
        client.apyi_gemini_client,
        "generate_image_preview",
        fake_apyi_generate_image_preview,
    )
    monkeypatch.setattr(
        client.apyi_gemini_client,
        "_extract_image_url",
        lambda _result: "https://example.com/general.png",
    )
    monkeypatch.setattr(
        client.runninghub_client,
        "run_workflow_with_custom_nodes",
        slow_runninghub,
    )
    monkeypatch.setattr(client.tuzi_openai_client, "edit_image", fast_edit_image)
    monkeypatch.setattr(
        client.tuzi_openai_client,
        "extract_image_url",
        lambda result: result["data"][0]["url"],
    )

    started = time.monotonic()
    result = await client._extract_pattern_combined(
        b"fake-image",
        {"original_image_url": "https://example.com/source.png", "aspect_ratio": "1:1"},
    )
    elapsed = time.monotonic() - started

    assert set(result.split(",")) == {
        "https://example.com/general.png",
        "https://example.com/gpt2.png",
        "https://example.com/seedream.png",
    }
    assert elapsed < 0.3


@pytest.mark.asyncio
async def test_extract_pattern_combined_routes_general_2_to_apyi_by_default(monkeypatch):
    client = _build_client()
    captured = {}

    async def fake_apyi_generate_image_preview(image_bytes, prompt, mime_type, **kwargs):
        captured["image_bytes"] = image_bytes
        captured["prompt"] = prompt
        captured["mime_type"] = mime_type
        captured["kwargs"] = kwargs
        return {"ok": True}

    async def fast_edit_image(**_kwargs):
        return {"data": [{"url": "https://example.com/gpt2.png"}]}

    async def slow_runninghub(**_kwargs):
        await asyncio.sleep(10)

    monkeypatch.setattr(settings, "extract_pattern_combined_branch_timeout_seconds", 0.02)
    monkeypatch.setattr(settings, "extract_pattern_combined_early_return_success_count", 2)
    monkeypatch.setattr(
        client.apyi_gemini_client,
        "generate_image_preview",
        fake_apyi_generate_image_preview,
    )
    monkeypatch.setattr(
        client.apyi_gemini_client,
        "_extract_image_url",
        lambda _result: "https://example.com/general.png",
    )
    monkeypatch.setattr(
        client.runninghub_client,
        "run_workflow_with_custom_nodes",
        slow_runninghub,
    )
    monkeypatch.setattr(client.tuzi_openai_client, "edit_image", fast_edit_image)
    monkeypatch.setattr(
        client.tuzi_openai_client,
        "extract_image_url",
        lambda result: result["data"][0]["url"],
    )

    result = await client._extract_pattern_combined(
        b"fake-image",
        {"original_image_url": "https://example.com/source.png", "aspect_ratio": "1:1"},
    )

    assert set(result.split(",")) == {
        "https://example.com/general.png",
        "https://example.com/gpt2.png",
    }
    assert captured["image_bytes"] == b"fake-image"
    assert captured["prompt"] == "prompt:general_2"
    assert captured["mime_type"] == "image/png"
    assert captured["kwargs"] == {
        "aspect_ratio": "1:1",
        "resolution": "4K",
        "model_name": "gemini-3-pro-image-preview-4k",
    }


@pytest.mark.asyncio
async def test_extract_pattern_combined_routes_general_2_to_tuzi_from_snapshot(monkeypatch):
    client = _build_client()
    called = {"apyi": False, "tuzi": False}
    captured = {}

    async def fake_apyi_generate_image_preview(*_args, **_kwargs):
        called["apyi"] = True
        return {"ok": True}

    async def fake_tuzi_generate_image_preview(image_bytes, prompt, mime_type, **kwargs):
        called["tuzi"] = True
        captured["image_bytes"] = image_bytes
        captured["prompt"] = prompt
        captured["mime_type"] = mime_type
        captured["kwargs"] = kwargs
        return {"ok": True}

    async def fast_edit_image(**_kwargs):
        return {"data": [{"url": "https://example.com/gpt2.png"}]}

    async def slow_runninghub(**_kwargs):
        await asyncio.sleep(10)

    monkeypatch.setattr(settings, "extract_pattern_combined_branch_timeout_seconds", 0.02)
    monkeypatch.setattr(settings, "extract_pattern_combined_early_return_success_count", 2)
    monkeypatch.setattr(
        client.apyi_gemini_client,
        "generate_image_preview",
        fake_apyi_generate_image_preview,
    )
    monkeypatch.setattr(
        client.apyi_gemini_client,
        "_extract_image_url",
        lambda _result: "https://example.com/apyi.png",
    )
    monkeypatch.setattr(
        client.tuzi_gemini_client,
        "generate_image_preview",
        fake_tuzi_generate_image_preview,
    )
    monkeypatch.setattr(
        client.tuzi_gemini_client,
        "_extract_image_url",
        lambda _result: "https://example.com/tuzi.png",
    )
    monkeypatch.setattr(
        client.runninghub_client,
        "run_workflow_with_custom_nodes",
        slow_runninghub,
    )
    monkeypatch.setattr(client.tuzi_openai_client, "edit_image", fast_edit_image)
    monkeypatch.setattr(
        client.tuzi_openai_client,
        "extract_image_url",
        lambda result: result["data"][0]["url"],
    )

    result = await client._extract_pattern_combined(
        b"fake-image",
        {
            "original_image_url": "https://example.com/source.png",
            "aspect_ratio": "1:1",
            "ai_model_routes": {
                "extract_pattern.combined.general_2": {
                    "provider": "tuzi",
                    "model": "gemini-3.1-flash-image-preview-2k",
                }
            },
        },
    )

    assert set(result.split(",")) == {
        "https://example.com/tuzi.png",
        "https://example.com/gpt2.png",
    }
    assert called == {"apyi": False, "tuzi": True}
    assert captured["image_bytes"] == b"fake-image"
    assert captured["prompt"] == "prompt:general_2"
    assert captured["mime_type"] == "image/png"
    assert captured["kwargs"] == {
        "aspect_ratio": "1:1",
        "resolution": "2K",
        "model_name": "gemini-3.1-flash-image-preview",
    }


@pytest.mark.asyncio
async def test_extract_pattern_combined_routes_general_2_to_haoee_from_snapshot(monkeypatch):
    client = _build_client()
    called = {"apyi": False, "haoee": False}
    captured = {}

    async def fake_apyi_generate_image_preview(*_args, **_kwargs):
        called["apyi"] = True
        return {"ok": True}

    async def fake_haoee_generate_image_preview(image_bytes, prompt, mime_type, **kwargs):
        called["haoee"] = True
        captured["image_bytes"] = image_bytes
        captured["prompt"] = prompt
        captured["mime_type"] = mime_type
        captured["kwargs"] = kwargs
        return {"ok": True}

    async def fast_edit_image(**_kwargs):
        return {"data": [{"url": "https://example.com/gpt2.png"}]}

    async def slow_runninghub(**_kwargs):
        await asyncio.sleep(10)

    monkeypatch.setattr(settings, "extract_pattern_combined_branch_timeout_seconds", 0.02)
    monkeypatch.setattr(settings, "extract_pattern_combined_early_return_success_count", 2)
    monkeypatch.setattr(
        client.apyi_gemini_client,
        "generate_image_preview",
        fake_apyi_generate_image_preview,
    )
    monkeypatch.setattr(
        client.apyi_gemini_client,
        "_extract_image_url",
        lambda _result: "https://example.com/apyi.png",
    )
    monkeypatch.setattr(
        client.haoee_gemini_client,
        "generate_image_preview",
        fake_haoee_generate_image_preview,
    )
    monkeypatch.setattr(
        client.haoee_gemini_client,
        "_extract_image_url",
        lambda _result: "https://example.com/haoee.png",
    )
    monkeypatch.setattr(
        client.runninghub_client,
        "run_workflow_with_custom_nodes",
        slow_runninghub,
    )
    monkeypatch.setattr(client.tuzi_openai_client, "edit_image", fast_edit_image)
    monkeypatch.setattr(
        client.tuzi_openai_client,
        "extract_image_url",
        lambda result: result["data"][0]["url"],
    )

    result = await client._extract_pattern_combined(
        b"fake-image",
        {
            "original_image_url": "https://example.com/source.png",
            "aspect_ratio": "1:1",
            "ai_model_routes": {
                "extract_pattern.combined.general_2": {
                    "provider": "haoee",
                    "model": "gemini-3-pro-image-preview-4k",
                }
            },
        },
    )

    assert set(result.split(",")) == {
        "https://example.com/haoee.png",
        "https://example.com/gpt2.png",
    }
    assert called == {"apyi": False, "haoee": True}
    assert captured["image_bytes"] == b"fake-image"
    assert captured["prompt"] == "prompt:general_2"
    assert captured["mime_type"] == "image/png"
    assert captured["kwargs"] == {
        "aspect_ratio": "1:1",
        "resolution": "4K",
        "model_name": "gemini-3-pro-image-preview-lite",
    }


@pytest.mark.asyncio
async def test_extract_pattern_combined_t2_runs_three_2k_and_one_gpt2(monkeypatch):
    client = _build_client()
    haoee_captured = []
    tuzi_captured = []

    async def fake_haoee_generate_image_preview(image_bytes, prompt, mime_type, **kwargs):
        index = len(haoee_captured) + 1
        haoee_captured.append(
            {
                "image_bytes": image_bytes,
                "prompt": prompt,
                "mime_type": mime_type,
                "kwargs": kwargs,
            }
        )
        return {"url": f"https://example.com/banana-{index}.png"}

    async def fake_tuzi_edit_image(**kwargs):
        tuzi_captured.append(kwargs)
        return {"data": [{"url": "https://example.com/gpt2.png"}]}

    monkeypatch.setattr(settings, "extract_pattern_combined_branch_timeout_seconds", 1)
    monkeypatch.setattr(
        settings,
        "haoee_maas_default_preview_model",
        "gemini-3-pro-image-preview-lite",
    )
    monkeypatch.setattr(
        client.haoee_gemini_client,
        "generate_image_preview",
        fake_haoee_generate_image_preview,
    )
    monkeypatch.setattr(
        client.haoee_gemini_client,
        "_extract_image_url",
        lambda result: result["url"],
    )
    monkeypatch.setattr(client.tuzi_openai_client, "edit_image", fake_tuzi_edit_image)
    monkeypatch.setattr(
        client.tuzi_openai_client,
        "extract_image_url",
        lambda result: result["data"][0]["url"],
    )

    result = await client._extract_pattern_combined_t2(
        b"fake-image",
        {"aspect_ratio": "1:1"},
    )

    assert result.split(",") == [
        "https://example.com/banana-1.png",
        "https://example.com/banana-2.png",
        "https://example.com/banana-3.png",
        "https://example.com/gpt2.png",
    ]
    assert [item["kwargs"]["resolution"] for item in haoee_captured] == [
        "2K",
        "2K",
        "2K",
    ]
    assert all(item["image_bytes"] == b"fake-image" for item in haoee_captured)
    assert [item["prompt"] for item in haoee_captured] == [
        "prompt:general_2",
        _COMBINED_T2_GEMINI_PROMPT_VARIANT_2,
        _COMBINED_T2_GEMINI_PROMPT_VARIANT_3,
    ]
    assert all(item["mime_type"] == "image/png" for item in haoee_captured)
    assert all(item["kwargs"]["aspect_ratio"] == "1:1" for item in haoee_captured)
    assert all(
        item["kwargs"]["model_name"] == "gemini-3-pro-image-preview-lite"
        for item in haoee_captured
    )
    assert tuzi_captured == [
        {
            "image_bytes": b"fake-image",
            "prompt": (
                "提取图中衣服上的图案，去掉褶皱、阴影，图案细节必须跟原图一模一样。"
                "输出4K高清平面印刷图案，只保留图案本身和干净底色，不要生成衣服形状。"
            ),
            "mime_type": "image/png",
            "model": "gpt-image-2-vip",
        }
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("num_images", "expected_urls", "expected_haoee_resolutions", "expected_tuzi_calls"),
    [
        (1, ["https://example.com/banana-1.png"], ["2K"], 0),
        (
            2,
            ["https://example.com/banana-1.png", "https://example.com/gpt2.png"],
            ["2K"],
            1,
        ),
        (
            4,
            [
                "https://example.com/banana-1.png",
                "https://example.com/banana-2.png",
                "https://example.com/banana-3.png",
                "https://example.com/gpt2.png",
            ],
            ["2K", "2K", "2K"],
            1,
        ),
    ],
)
async def test_extract_pattern_combined_t2_respects_num_images(
    monkeypatch,
    num_images,
    expected_urls,
    expected_haoee_resolutions,
    expected_tuzi_calls,
):
    client = _build_client()
    haoee_captured = []
    tuzi_captured = []

    async def fake_haoee_generate_image_preview(image_bytes, prompt, mime_type, **kwargs):
        index = len(haoee_captured) + 1
        haoee_captured.append(kwargs)
        return {"url": f"https://example.com/banana-{index}.png"}

    async def fake_tuzi_edit_image(**kwargs):
        tuzi_captured.append(kwargs)
        return {"data": [{"url": "https://example.com/gpt2.png"}]}

    monkeypatch.setattr(settings, "extract_pattern_combined_branch_timeout_seconds", 1)
    monkeypatch.setattr(
        settings,
        "haoee_maas_default_preview_model",
        "gemini-3-pro-image-preview-lite",
    )
    monkeypatch.setattr(
        client.haoee_gemini_client,
        "generate_image_preview",
        fake_haoee_generate_image_preview,
    )
    monkeypatch.setattr(
        client.haoee_gemini_client,
        "_extract_image_url",
        lambda result: result["url"],
    )
    monkeypatch.setattr(client.tuzi_openai_client, "edit_image", fake_tuzi_edit_image)
    monkeypatch.setattr(
        client.tuzi_openai_client,
        "extract_image_url",
        lambda result: result["data"][0]["url"],
    )

    result = await client._extract_pattern_combined_t2(
        b"fake-image",
        {"aspect_ratio": "1:1", "num_images": num_images},
    )

    assert result.split(",") == expected_urls
    assert [item["resolution"] for item in haoee_captured] == expected_haoee_resolutions
    assert len(tuzi_captured) == expected_tuzi_calls


@pytest.mark.asyncio
async def test_two_banana3_branches_submit_and_recover_independently():
    client = _build_client()
    selection = {"provider": "krapi", "model": "T香蕉3-4K"}
    options = {
        "pattern_type": "combined",
        "aspect_ratio": "3:4",
        AI_MODEL_ROUTES_OPTION_KEY: {
            EXTRACT_PATTERN_COMBINED_GENERAL2_ROUTE_KEY: selection,
            COMBINED_RH_ROUTE: selection,
        },
    }
    client.runninghub_client.run_workflow_with_custom_nodes = AsyncMock()
    client.tuzi_openai_client.edit_image = AsyncMock(return_value={})
    client.tuzi_openai_client.extract_image_url = lambda _: "/files/gpt.png"
    client.seedream_client.generate = AsyncMock(return_value=["/files/detail.png"])
    generate = AsyncMock(side_effect=["/files/kr1.png", "/files/kr2.png"])
    client.krapi_gemini_client.generate_image_preview = generate
    client.krapi_gemini_client._extract_image_url = lambda result: result
    checkpoints = []
    state = SeedreamRecovery(save=lambda records: checkpoints.append(dict(records)))
    token = seedream_recovery.set(state)
    try:
        first = await client.extract_pattern(b"source", options)
        resumed = await client.extract_pattern(b"source", options)
    finally:
        seedream_recovery.reset(token)

    assert set(first.split(",")) == set(resumed.split(",")) == {
        "/files/kr1.png", "/files/kr2.png", "/files/gpt.png", "/files/detail.png",
    }
    assert generate.await_count == 2
    for request in generate.await_args_list:
        assert request.args == (b"source", "prompt:general_2", "image/png")
        assert request.kwargs == {"aspect_ratio": "3:4", "resolution": "4K", "model_name": "T香蕉3"}
    keys = ["combined:general_2", "combined:runninghub_combined_4"]
    for key in keys:
        assert any(snapshot.get(key) == {"started": True} for snapshot in checkpoints)
    assert {state.records[key]["result"] for key in keys} == {"/files/kr1.png", "/files/kr2.png"}
    client.runninghub_client.run_workflow_with_custom_nodes.assert_not_awaited()
    client.tuzi_openai_client.edit_image.assert_awaited_once()
    client.seedream_client.generate.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("interrupted", [False, True])
async def test_combined_rh_kr_failure_or_interruption_does_not_retry_or_switch(interrupted):
    client = _build_client()
    client.apyi_gemini_client.generate_image_preview = AsyncMock(return_value={})
    client.apyi_gemini_client._extract_image_url = lambda _: "/files/original.png"
    client.tuzi_openai_client.edit_image = AsyncMock(return_value={})
    client.tuzi_openai_client.extract_image_url = lambda _: "/files/gpt.png"
    client.seedream_client.generate = AsyncMock(return_value=["/files/detail.png"])
    client.runninghub_client.run_workflow_with_custom_nodes = AsyncMock()
    kr = AsyncMock(side_effect=RuntimeError("Kr unavailable"))
    client.krapi_gemini_client.generate_image_preview = kr
    options = {
        "pattern_type": "combined",
        AI_MODEL_ROUTES_OPTION_KEY: {COMBINED_RH_ROUTE: {"provider": "krapi", "model": "T香蕉3-4K"}},
    }
    state = SeedreamRecovery()
    if interrupted:
        state.records["combined:runninghub_combined_4"] = {"started": True}
    token = seedream_recovery.set(state)
    try:
        for _ in range(2):
            result = await client.extract_pattern(b"source", options)
            assert set(result.split(",")) == {"/files/original.png", "/files/gpt.png", "/files/detail.png"}
    finally:
        seedream_recovery.reset(token)
    assert kr.await_count == (0 if interrupted else 1)
    client.apyi_gemini_client.generate_image_preview.assert_awaited_once()
    client.runninghub_client.run_workflow_with_custom_nodes.assert_not_awaited()


@pytest.mark.asyncio
async def test_combined_banana3_keeps_general_2_prompt():
    client = _build_client()
    generate = AsyncMock(return_value={"url": "https://example.com/kr3.png"})
    client.krapi_gemini_client.generate_image_preview = generate
    client.krapi_gemini_client._extract_image_url = lambda result: result["url"]
    client.runninghub_client.run_workflow_with_custom_nodes = AsyncMock(return_value=[])
    client.tuzi_openai_client.edit_image = AsyncMock(return_value={})
    client.tuzi_openai_client.extract_image_url = lambda _: None
    result = await client._extract_pattern_combined(
        b"source",
        {
            "aspect_ratio": "1:1",
            AI_MODEL_ROUTES_OPTION_KEY: {
                "extract_pattern.combined.general_2": {"provider": "krapi", "model": "T香蕉3-4K"}
            },
        },
    )
    assert result == "https://example.com/kr3.png"
    generate.assert_awaited_once_with(
        b"source", "prompt:general_2", "image/png",
        aspect_ratio="1:1", resolution="4K", model_name="T香蕉3",
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("model", ["T香蕉2", "T香蕉3"])
async def test_extract_pattern_combined_t2_uses_route_resolution(monkeypatch, model):
    client = _build_client()
    krapi_captured = []

    async def fake_krapi_generate_image_preview(image_bytes, prompt, mime_type, **kwargs):
        krapi_captured.append(
            {
                "image_bytes": image_bytes,
                "prompt": prompt,
                "mime_type": mime_type,
                "kwargs": kwargs,
            }
        )
        return {"url": "https://example.com/banana2-4k.png"}

    monkeypatch.setattr(settings, "extract_pattern_combined_branch_timeout_seconds", 1)
    monkeypatch.setattr(
        client.krapi_gemini_client,
        "generate_image_preview",
        fake_krapi_generate_image_preview,
    )
    monkeypatch.setattr(
        client.krapi_gemini_client,
        "_extract_image_url",
        lambda result: result["url"],
    )

    result = await client._extract_pattern_combined_t2(
        b"fake-image",
        {
            "aspect_ratio": "1:1",
            "num_images": 1,
            AI_MODEL_ROUTES_OPTION_KEY: {
                EXTRACT_PATTERN_COMBINED_T2_ROUTE_KEY: {
                    "provider": "krapi",
                    "model": f"{model}-4K",
                }
            },
        },
    )

    assert result == "https://example.com/banana2-4k.png"
    assert krapi_captured == [
        {
            "image_bytes": b"fake-image",
            "prompt": "prompt:general_2",
            "mime_type": "image/png",
            "kwargs": {
                "aspect_ratio": "1:1",
                "resolution": "4K",
                "model_name": model,
            },
        }
    ]


@pytest.mark.asyncio
async def test_extract_pattern_general_1_retries_missing_workflow_result(monkeypatch):
    client = _build_client()
    attempts = {"wf-1": 0, "wf-2": 0}

    async def fake_runninghub(**kwargs):
        workflow_id = kwargs["workflow_id"]
        attempts[workflow_id] += 1
        if workflow_id == "wf-1":
            if attempts[workflow_id] == 1:
                return []
            return ["https://example.com/one.png"]
        if workflow_id == "wf-2":
            return ["https://example.com/two.png"]
        raise AssertionError(f"unexpected workflow_id: {workflow_id}")

    monkeypatch.setattr(settings, "extract_pattern_general_workflow_attempts", 2)
    monkeypatch.setattr(settings, "runninghub_workflow_id_extract_general1_2img_1", "wf-1")
    monkeypatch.setattr(settings, "runninghub_workflow_id_extract_general1_2img_2", "wf-2")
    monkeypatch.setattr(
        client.runninghub_client,
        "run_workflow_with_custom_nodes",
        fake_runninghub,
    )

    result = await client._extract_pattern_general_1(
        b"fake-image",
        {"num_images": 2},
    )

    assert result == "https://example.com/one.png,https://example.com/two.png"
    assert attempts == {"wf-1": 2, "wf-2": 1}


@pytest.mark.asyncio
async def test_extract_pattern_general_1_returns_partial_four_image_result(monkeypatch):
    client = _build_client()

    async def fake_runninghub(**kwargs):
        workflow_id = kwargs["workflow_id"]
        if workflow_id == "wf-4":
            return []
        return [f"https://example.com/{workflow_id}.png"]

    monkeypatch.setattr(settings, "extract_pattern_general_workflow_attempts", 1)
    monkeypatch.setattr(settings, "runninghub_workflow_id_extract_general1_1", "wf-1")
    monkeypatch.setattr(settings, "runninghub_workflow_id_extract_general1_2", "wf-2")
    monkeypatch.setattr(settings, "runninghub_workflow_id_extract_general1_3", "wf-3")
    monkeypatch.setattr(settings, "runninghub_workflow_id_extract_general1_4", "wf-4")
    monkeypatch.setattr(
        client.runninghub_client,
        "run_workflow_with_custom_nodes",
        fake_runninghub,
    )

    result = await client._extract_pattern_general_1(
        b"fake-image",
        {"num_images": 4},
    )

    assert result.split(",") == [
        "https://example.com/wf-1.png",
        "https://example.com/wf-2.png",
        "https://example.com/wf-3.png",
    ]


@pytest.mark.asyncio
async def test_extract_pattern_general_1_does_not_truncate_slow_four_image_branch(monkeypatch):
    client = _build_client()
    outer_timeouts = []
    original_wait_for = asyncio.wait_for

    async def fake_runninghub(**kwargs):
        if kwargs["workflow_id"] == "wf-4":
            await asyncio.sleep(0.02)
        return [f"https://example.com/{kwargs['workflow_id']}.png"]

    async def observe_wait_for(coroutine, timeout):
        outer_timeouts.append(timeout)
        return await original_wait_for(coroutine, timeout)

    monkeypatch.setattr(asyncio, "wait_for", observe_wait_for)
    monkeypatch.setattr(settings, "extract_pattern_general_workflow_attempts", 1)
    for index in range(1, 5):
        monkeypatch.setattr(settings, f"runninghub_workflow_id_extract_general1_{index}", f"wf-{index}")
    monkeypatch.setattr(client.runninghub_client, "run_workflow_with_custom_nodes", fake_runninghub)

    result = await client._extract_pattern_general_1(b"fake-image", {"num_images": 4})

    assert result.split(",") == [f"https://example.com/wf-{i}.png" for i in range(1, 5)]
    assert outer_timeouts == []


@pytest.mark.asyncio
async def test_extract_pattern_general_1_returns_single_of_four_image_result(monkeypatch):
    client = _build_client()

    async def fake_runninghub(**kwargs):
        workflow_id = kwargs["workflow_id"]
        if workflow_id == "wf-1":
            return ["https://example.com/one.png"]
        return []

    monkeypatch.setattr(settings, "extract_pattern_general_workflow_attempts", 1)
    monkeypatch.setattr(settings, "runninghub_workflow_id_extract_general1_1", "wf-1")
    monkeypatch.setattr(settings, "runninghub_workflow_id_extract_general1_2", "wf-2")
    monkeypatch.setattr(settings, "runninghub_workflow_id_extract_general1_3", "wf-3")
    monkeypatch.setattr(settings, "runninghub_workflow_id_extract_general1_4", "wf-4")
    monkeypatch.setattr(
        client.runninghub_client,
        "run_workflow_with_custom_nodes",
        fake_runninghub,
    )

    result = await client._extract_pattern_general_1(
        b"fake-image",
        {"num_images": 4},
    )

    assert result == "https://example.com/one.png"


@pytest.mark.asyncio
async def test_extract_pattern_general_1_fails_when_no_image_result(monkeypatch):
    client = _build_client()

    async def fake_runninghub(**kwargs):
        return []

    monkeypatch.setattr(settings, "extract_pattern_general_workflow_attempts", 1)
    monkeypatch.setattr(settings, "runninghub_workflow_id_extract_general1_1", "wf-1")
    monkeypatch.setattr(settings, "runninghub_workflow_id_extract_general1_2", "wf-2")
    monkeypatch.setattr(settings, "runninghub_workflow_id_extract_general1_3", "wf-3")
    monkeypatch.setattr(settings, "runninghub_workflow_id_extract_general1_4", "wf-4")
    monkeypatch.setattr(
        client.runninghub_client,
        "run_workflow_with_custom_nodes",
        fake_runninghub,
    )

    with pytest.raises(Exception, match="通用1未获得结果"):
        await client._extract_pattern_general_1(
            b"fake-image",
            {"num_images": 4},
        )
