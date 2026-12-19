import pytest
from app.core.config import settings
from app.services.ai_model_route_service import (
    AI_MODEL_ROUTES_OPTION_KEY,
    EXTRACT_PATTERN_COMBINED_GENERAL2_ROUTE_KEY,
    EXTRACT_PATTERN_COMBINED_T2_ROUTE_KEY,
    SUPPORTED_AI_MODEL_ROUTES,
    AIModelRouteConfigError,
    AIModelRouteService,
)
from app.services.ai_route_catalog import COMBINED_DETAIL_ROUTE, COMBINED_RH_ROUTE


@pytest.fixture(autouse=True)
def configured_route_providers(monkeypatch):
    for field in (
        "apiyi_api_key",
        "tuzi_api_key",
        "haoee_maas_api_key",
        "krapi_api_key",
        "runninghub_api_key",
    ):
        monkeypatch.setattr(settings, field, "offline-configured")


def test_ai_model_route_service_defaults_to_apyi(db_session):
    service = AIModelRouteService()

    data = service.get_admin_routes(db_session)
    route = next(
        item
        for item in data["routes"]
        if item["routeKey"] == EXTRACT_PATTERN_COMBINED_GENERAL2_ROUTE_KEY
    )

    assert len(data["routes"]) == len(SUPPORTED_AI_MODEL_ROUTES)
    assert route["routeKey"] == EXTRACT_PATTERN_COMBINED_GENERAL2_ROUTE_KEY
    assert route["provider"] == "apyi"
    assert route["model"] == "gemini-3-pro-image-preview-4k"
    assert {option["provider"] for option in route["providers"]} == {
        "apyi",
        "tuzi",
        "haoee",
        "krapi",
    }
    expected_models = [
        "gemini-3-pro-image-preview-4k",
        "gemini-3-pro-image-preview-2k",
        "gemini-3.1-flash-image-preview-4k",
        "gemini-3.1-flash-image-preview-2k",
    ]
    apyi_provider = next(
        option for option in route["providers"] if option["provider"] == "apyi"
    )
    tuzi_provider = next(
        option for option in route["providers"] if option["provider"] == "tuzi"
    )
    haoee_provider = next(
        option for option in route["providers"] if option["provider"] == "haoee"
    )
    krapi_provider = next(
        option for option in route["providers"] if option["provider"] == "krapi"
    )
    assert apyi_provider["models"] == expected_models
    assert tuzi_provider["models"] == expected_models
    assert haoee_provider["models"] == expected_models
    assert krapi_provider["models"] == ["T香蕉pro", "T香蕉2", "T香蕉2-4K", "T香蕉3-4K"]

    combined_t2_route = next(
        item
        for item in data["routes"]
        if item["routeKey"] == EXTRACT_PATTERN_COMBINED_T2_ROUTE_KEY
    )
    assert combined_t2_route["provider"] == "haoee"
    assert combined_t2_route["model"] == "gemini-3-pro-image-preview-2k"
    assert {option["provider"] for option in combined_t2_route["providers"]} == {
        "apyi",
        "tuzi",
        "haoee",
        "krapi",
    }
    combined_t2_krapi = next(
        option
        for option in combined_t2_route["providers"]
        if option["provider"] == "krapi"
    )
    assert combined_t2_krapi["models"] == ["T香蕉2", "T香蕉2-4K", "T香蕉pro", "T香蕉3-4K"]


def test_kr_banana3_is_opt_in_and_limited_to_four_routes(db_session):
    service = AIModelRouteService()
    targets = {
        COMBINED_RH_ROUTE: ("extract_pattern", {"pattern_type": "combined"}),
        EXTRACT_PATTERN_COMBINED_GENERAL2_ROUTE_KEY: ("extract_pattern", {"pattern_type": "combined"}),
        EXTRACT_PATTERN_COMBINED_T2_ROUTE_KEY: ("extract_pattern", {"pattern_type": "combined_t2"}),
        "prompt_edit.model1.4k": ("prompt_edit", {"model": "pro_4k"}),
    }
    visible = {
        route["routeKey"]
        for route in service.get_admin_routes(db_session)["routes"]
        for option in route["providers"]
        if option["provider"] == "krapi" and "T香蕉3-4K" in option["models"]
    }
    assert visible == set(targets)
    selection = {"provider": "krapi", "model": "T香蕉3-4K"}
    before = {key: service.get_effective_route(db_session, key) for key in targets}
    assert selection not in before.values()
    service.update_routes(db_session, [{"routeKey": key, **selection} for key in targets])
    snapshots = {
        key: service.apply_route_snapshot(db_session, kind, options, overwrite=True)
        for key, (kind, options) in targets.items()
    }
    service.update_routes(db_session, [{"routeKey": key, **old} for key, old in before.items()])
    for key, options in snapshots.items():
        assert service.resolve_runtime_from_options(options, key) == {
            **selection, "api_model": "T香蕉3", "resolution": "4K",
        }
        assert service.get_effective_route(db_session, key) == before[key]
    with pytest.raises(AIModelRouteConfigError):
        service.update_routes(db_session, [{"routeKey": "denoise.4k", **selection}])


def test_combined_rh_only_allows_kr_banana3_and_keeps_old_tasks_on_rh(db_session, monkeypatch):
    service = AIModelRouteService()
    key = COMBINED_RH_ROUTE
    old = {"pattern_type": "combined", AI_MODEL_ROUTES_OPTION_KEY: {
        EXTRACT_PATTERN_COMBINED_GENERAL2_ROUTE_KEY: {"provider": "krapi", "model": "T香蕉pro"},
    }}
    selection = {"routeKey": key, "provider": "krapi", "model": "T香蕉3-4K"}
    for invalid in [{"model": "T香蕉2-4K"}, {"model": "T香蕉pro"}, {"provider": "tuzi"}]:
        with pytest.raises(AIModelRouteConfigError):
            service.update_routes(db_session, [{**selection, **invalid}])
    monkeypatch.setattr(settings, "krapi_api_key", "")
    with pytest.raises(AIModelRouteConfigError, match="凭据"):
        service.update_routes(db_session, [selection])
    monkeypatch.setattr(settings, "krapi_api_key", "offline-configured")
    service.update_routes(db_session, [selection])
    resumed = service.apply_route_snapshot(db_session, "extract_pattern", old, overwrite=False)
    assert resumed[AI_MODEL_ROUTES_OPTION_KEY][key] == {"provider": "runninghub", "model": "current"}
    new = service.apply_route_snapshot(db_session, "extract_pattern", old, overwrite=True)
    assert new[AI_MODEL_ROUTES_OPTION_KEY][key]["provider"] == "krapi"
    assert new[AI_MODEL_ROUTES_OPTION_KEY][EXTRACT_PATTERN_COMBINED_GENERAL2_ROUTE_KEY]["provider"] == "apyi"
    for mode in ("general", "combined_t2", "denim"):
        other = service.apply_route_snapshot(db_session, "extract_pattern", {"pattern_type": mode}, overwrite=True)
        assert key not in other.get(AI_MODEL_ROUTES_OPTION_KEY, {})


def test_banana_key_alone_does_not_enable_other_tuzi_routes(db_session, monkeypatch):
    monkeypatch.setattr(settings, "tuzi_api_key", "")
    monkeypatch.setattr(settings, "tuzi_banana_api_key", "dedicated-test-only")
    result = AIModelRouteService().get_admin_routes(db_session)
    assert "dedicated-test-only" not in str(result)
    assert "香蕉 3 专用凭据" in str(result)
    enabled = {
        route["routeKey"]
        for route in result["routes"]
        for option in route["providers"]
        if option["provider"] == "tuzi" and option["configured"]
    }
    assert enabled == {"prompt_edit.tuzi_banana", "prompt_edit.tuzi_banana_8k", "upscale.tuzi_8k"}


def test_ai_model_route_service_updates_and_snapshots_tuzi(db_session):
    service = AIModelRouteService()

    service.update_routes(
        db_session,
        [
            {
                "routeKey": EXTRACT_PATTERN_COMBINED_GENERAL2_ROUTE_KEY,
                "provider": "tuzi",
                "model": "gemini-3-pro-image-preview-4k",
            }
        ],
    )

    options = service.apply_route_snapshot(
        db_session,
        "extract_pattern",
        {"pattern_type": "combined"},
        overwrite=True,
    )

    assert options[AI_MODEL_ROUTES_OPTION_KEY] == {
        COMBINED_RH_ROUTE: {"provider": "runninghub", "model": "current"},
        COMBINED_DETAIL_ROUTE: {"provider": "seedream", "model": "seedream"},
        EXTRACT_PATTERN_COMBINED_GENERAL2_ROUTE_KEY: {
            "provider": "tuzi",
            "model": "gemini-3-pro-image-preview-4k",
        },
    }


def test_ai_model_route_service_resolves_tuzi_nano_banana_2_runtime(db_session):
    service = AIModelRouteService()

    service.update_routes(
        db_session,
        [
            {
                "routeKey": EXTRACT_PATTERN_COMBINED_GENERAL2_ROUTE_KEY,
                "provider": "tuzi",
                "model": "gemini-3.1-flash-image-preview-2k",
            }
        ],
    )

    options = service.apply_route_snapshot(
        db_session,
        "extract_pattern",
        {"pattern_type": "combined"},
        overwrite=True,
    )

    runtime = AIModelRouteService.resolve_runtime_from_options(
        options,
        EXTRACT_PATTERN_COMBINED_GENERAL2_ROUTE_KEY,
    )

    assert runtime == {
        "provider": "tuzi",
        "model": "gemini-3.1-flash-image-preview-2k",
        "api_model": "gemini-3.1-flash-image-preview",
        "resolution": "2K",
    }


def test_ai_model_route_service_resolves_apyi_pro_2k_runtime(db_session):
    service = AIModelRouteService()

    service.update_routes(
        db_session,
        [
            {
                "routeKey": EXTRACT_PATTERN_COMBINED_GENERAL2_ROUTE_KEY,
                "provider": "apyi",
                "model": "gemini-3-pro-image-preview-2k",
            }
        ],
    )

    options = service.apply_route_snapshot(
        db_session,
        "extract_pattern",
        {"pattern_type": "combined"},
        overwrite=True,
    )

    runtime = AIModelRouteService.resolve_runtime_from_options(
        options,
        EXTRACT_PATTERN_COMBINED_GENERAL2_ROUTE_KEY,
    )

    assert runtime == {
        "provider": "apyi",
        "model": "gemini-3-pro-image-preview-2k",
        "api_model": "gemini-3-pro-image-preview",
        "resolution": "2K",
    }


def test_ai_model_route_service_resolves_haoee_pro_4k_runtime(db_session):
    service = AIModelRouteService()

    service.update_routes(
        db_session,
        [
            {
                "routeKey": EXTRACT_PATTERN_COMBINED_GENERAL2_ROUTE_KEY,
                "provider": "haoee",
                "model": "gemini-3-pro-image-preview-4k",
            }
        ],
    )

    options = service.apply_route_snapshot(
        db_session,
        "extract_pattern",
        {"pattern_type": "combined"},
        overwrite=True,
    )

    runtime = AIModelRouteService.resolve_runtime_from_options(
        options,
        EXTRACT_PATTERN_COMBINED_GENERAL2_ROUTE_KEY,
    )

    assert runtime == {
        "provider": "haoee",
        "model": "gemini-3-pro-image-preview-4k",
        "api_model": "gemini-3-pro-image-preview-lite",
        "resolution": "4K",
    }


def test_ai_model_route_service_resolves_krapi_banana_pro_runtime(db_session):
    service = AIModelRouteService()

    service.update_routes(
        db_session,
        [
            {
                "routeKey": EXTRACT_PATTERN_COMBINED_GENERAL2_ROUTE_KEY,
                "provider": "krapi",
                "model": "T香蕉pro",
            }
        ],
    )

    options = service.apply_route_snapshot(
        db_session,
        "extract_pattern",
        {"pattern_type": "combined"},
        overwrite=True,
    )

    runtime = AIModelRouteService.resolve_runtime_from_options(
        options,
        EXTRACT_PATTERN_COMBINED_GENERAL2_ROUTE_KEY,
    )

    assert runtime == {
        "provider": "krapi",
        "model": "T香蕉pro",
        "api_model": "T香蕉pro",
        "resolution": "4K",
    }


def test_ai_model_route_service_resolves_combined_t2_krapi_runtime(db_session):
    service = AIModelRouteService()

    service.update_routes(
        db_session,
        [
            {
                "routeKey": EXTRACT_PATTERN_COMBINED_T2_ROUTE_KEY,
                "provider": "krapi",
                "model": "T香蕉2",
            }
        ],
    )

    options = service.apply_route_snapshot(
        db_session,
        "extract_pattern",
        {"pattern_type": "combined_t2", "num_images": 1},
        overwrite=True,
    )

    assert options[AI_MODEL_ROUTES_OPTION_KEY] == {
        EXTRACT_PATTERN_COMBINED_T2_ROUTE_KEY: {
            "provider": "krapi",
            "model": "T香蕉2",
        }
    }

    runtime = AIModelRouteService.resolve_runtime_from_options(
        options,
        EXTRACT_PATTERN_COMBINED_T2_ROUTE_KEY,
    )

    assert runtime == {
        "provider": "krapi",
        "model": "T香蕉2",
        "api_model": "T香蕉2",
        "resolution": "2K",
    }


def test_ai_model_route_service_resolves_combined_t2_krapi_banana2_4k_runtime(
    db_session,
):
    service = AIModelRouteService()

    service.update_routes(
        db_session,
        [
            {
                "routeKey": EXTRACT_PATTERN_COMBINED_T2_ROUTE_KEY,
                "provider": "krapi",
                "model": "T香蕉2-4K",
            }
        ],
    )

    options = service.apply_route_snapshot(
        db_session,
        "extract_pattern",
        {"pattern_type": "combined_t2", "num_images": 1},
        overwrite=True,
    )

    runtime = AIModelRouteService.resolve_runtime_from_options(
        options,
        EXTRACT_PATTERN_COMBINED_T2_ROUTE_KEY,
    )

    assert runtime == {
        "provider": "krapi",
        "model": "T香蕉2-4K",
        "api_model": "T香蕉2",
        "resolution": "4K",
    }


def test_ai_model_route_service_resolves_general_krapi_banana2_4k_runtime(db_session):
    service = AIModelRouteService()

    service.update_routes(
        db_session,
        [
            {
                "routeKey": EXTRACT_PATTERN_COMBINED_GENERAL2_ROUTE_KEY,
                "provider": "krapi",
                "model": "T香蕉2-4K",
            }
        ],
    )

    options = service.apply_route_snapshot(
        db_session,
        "extract_pattern",
        {"pattern_type": "combined"},
        overwrite=True,
    )

    runtime = AIModelRouteService.resolve_runtime_from_options(
        options,
        EXTRACT_PATTERN_COMBINED_GENERAL2_ROUTE_KEY,
    )

    assert runtime == {
        "provider": "krapi",
        "model": "T香蕉2-4K",
        "api_model": "T香蕉2",
        "resolution": "4K",
    }


def test_ai_model_route_service_keeps_combined_routes_independent(db_session):
    service = AIModelRouteService()

    service.update_routes(
        db_session,
        [
            {
                "routeKey": EXTRACT_PATTERN_COMBINED_GENERAL2_ROUTE_KEY,
                "provider": "krapi",
                "model": "T香蕉pro",
            },
            {
                "routeKey": EXTRACT_PATTERN_COMBINED_T2_ROUTE_KEY,
                "provider": "haoee",
                "model": "gemini-3-pro-image-preview-2k",
            },
        ],
    )

    combined_options = service.apply_route_snapshot(
        db_session,
        "extract_pattern",
        {"pattern_type": "combined"},
        overwrite=True,
    )
    combined_t2_options = service.apply_route_snapshot(
        db_session,
        "extract_pattern",
        {"pattern_type": "combined_t2"},
        overwrite=True,
    )

    assert combined_options[AI_MODEL_ROUTES_OPTION_KEY] == {
        COMBINED_RH_ROUTE: {"provider": "runninghub", "model": "current"},
        COMBINED_DETAIL_ROUTE: {"provider": "seedream", "model": "seedream"},
        EXTRACT_PATTERN_COMBINED_GENERAL2_ROUTE_KEY: {
            "provider": "krapi",
            "model": "T香蕉pro",
        },
    }
    assert combined_t2_options[AI_MODEL_ROUTES_OPTION_KEY] == {
        EXTRACT_PATTERN_COMBINED_T2_ROUTE_KEY: {
            "provider": "haoee",
            "model": "gemini-3-pro-image-preview-2k",
        }
    }


def test_ai_model_route_service_rejects_unsupported_provider(db_session):
    service = AIModelRouteService()

    with pytest.raises(AIModelRouteConfigError):
        service.update_routes(
            db_session,
            [
                {
                    "routeKey": EXTRACT_PATTERN_COMBINED_GENERAL2_ROUTE_KEY,
                    "provider": "unknown",
                    "model": "gemini-3-pro-image-preview-4k",
                }
            ],
        )
