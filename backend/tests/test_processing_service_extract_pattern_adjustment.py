from app.models.task import Task, TaskType
from app.services.credit_math import to_decimal
from app.services.processing_service import ProcessingService


def _build_task(*, pattern_type: str, num_images=None, credits_used="1.0") -> Task:
    options = {"pattern_type": pattern_type}
    if num_images is not None:
        options["num_images"] = num_images

    return Task(
        task_id="task_extract_pattern_test",
        user_id=1,
        type=TaskType.EXTRACT_PATTERN.value,
        status="processing",
        original_image_url="/files/originals/test.png",
        original_filename="test.png",
        original_file_size=123,
        credits_used=to_decimal(credits_used),
        options=options,
    )


def test_three_extract_pattern_results_do_not_apply_credit_adjustment():
    service = ProcessingService()
    task = _build_task(pattern_type="combined", credits_used="1.0")

    adjustment = service._apply_partial_result_credit_adjustment(task, 3)

    assert adjustment == {
        "expectedResultCount": 4.0,
        "actualResultCount": 3.0,
        "creditAdjustmentApplied": 0.0,
    }
    assert task.credits_used == to_decimal("1.0")
    assert task.extra_metadata == {
        "expectedResultCount": 4,
        "actualResultCount": 3,
        "creditAdjustmentApplied": 0.0,
    }


def test_two_extract_pattern_results_apply_half_credit_adjustment():
    service = ProcessingService()
    task = _build_task(pattern_type="combined", credits_used="1.0")

    adjustment = service._apply_partial_result_credit_adjustment(task, 2)

    assert adjustment == {
        "expectedResultCount": 4.0,
        "actualResultCount": 2.0,
        "creditAdjustmentApplied": 0.5,
    }
    assert task.credits_used == to_decimal("0.5")
    assert task.extra_metadata == {
        "expectedResultCount": 4,
        "actualResultCount": 2,
        "originalCreditsUsed": 1.0,
        "creditAdjustmentReason": "partial_extract_pattern_result",
        "creditAdjustmentApplied": 0.5,
    }


def test_two_combined_t2_results_apply_point_three_credit_adjustment():
    service = ProcessingService()
    task = _build_task(pattern_type="combined_t2", credits_used="1.0")

    adjustment = service._apply_partial_result_credit_adjustment(task, 2)

    assert adjustment == {
        "expectedResultCount": 4.0,
        "actualResultCount": 2.0,
        "creditAdjustmentApplied": 0.3,
    }
    assert task.credits_used == to_decimal("0.7")
    assert task.extra_metadata == {
        "expectedResultCount": 4,
        "actualResultCount": 2,
        "originalCreditsUsed": 1.0,
        "creditAdjustmentReason": "partial_extract_pattern_result",
        "creditAdjustmentApplied": 0.3,
    }


def test_full_extract_pattern_result_keeps_original_credit_charge():
    service = ProcessingService()
    task = _build_task(pattern_type="general_1", num_images=2, credits_used="1.5")

    adjustment = service._apply_partial_result_credit_adjustment(task, 2)

    assert adjustment == {
        "expectedResultCount": 2.0,
        "actualResultCount": 2.0,
        "creditAdjustmentApplied": 0.0,
    }
    assert task.credits_used == to_decimal("1.5")
    assert task.extra_metadata == {
        "expectedResultCount": 2,
        "actualResultCount": 2,
        "creditAdjustmentApplied": 0.0,
    }


def test_combined_extract_pattern_allows_skipping_single_result_materialization_failure():
    service = ProcessingService()
    task = _build_task(pattern_type="combined", credits_used="1.0")

    assert service._can_skip_result_materialization_failure(task, 3) is True


def test_combined_t2_extract_pattern_uses_four_expected_results():
    service = ProcessingService()
    task = _build_task(pattern_type="combined_t2", credits_used="1.0")

    adjustment = service._apply_partial_result_credit_adjustment(task, 4)

    assert adjustment == {
        "expectedResultCount": 4.0,
        "actualResultCount": 4.0,
        "creditAdjustmentApplied": 0.0,
    }
    assert service._can_skip_result_materialization_failure(task, 3) is True


def test_combined_t2_extract_pattern_uses_requested_expected_results():
    service = ProcessingService()
    task = _build_task(pattern_type="combined_t2", num_images=2, credits_used="1.0")

    adjustment = service._apply_partial_result_credit_adjustment(task, 2)

    assert adjustment == {
        "expectedResultCount": 2.0,
        "actualResultCount": 2.0,
        "creditAdjustmentApplied": 0.0,
    }


def test_non_combined_extract_pattern_does_not_skip_result_materialization_failure():
    service = ProcessingService()
    task = _build_task(pattern_type="general_1", num_images=4, credits_used="1.0")

    assert service._can_skip_result_materialization_failure(task, 3) is False


def test_denim_extract_pattern_describes_apyi_openai_downstream():
    service = ProcessingService()

    downstream = service._describe_downstream(
        TaskType.EXTRACT_PATTERN.value,
        {"pattern_type": "denim", "num_images": 2},
    )

    assert downstream == {
        "provider": "apyi_openai",
        "model": "gpt-image-2.5-all",
        "patternType": "denim",
        "numImages": 2,
    }


def test_denim_extract_pattern_defaults_to_two_expected_results():
    service = ProcessingService()

    assert (
        service._resolve_expected_result_count(
            TaskType.EXTRACT_PATTERN.value,
            {"pattern_type": "denim"},
        )
        == 2
    )


def test_combined_t2_extract_pattern_describes_haoee_downstream():
    service = ProcessingService()

    downstream = service._describe_downstream(
        TaskType.EXTRACT_PATTERN.value,
        {"pattern_type": "combined_t2"},
    )

    assert downstream == {
        "provider": "haoee_gemini+tuzi_gpt_image_2_vip",
        "patternType": "combined_t2",
    }


def test_combined_extract_pattern_describes_gpt2_and_seedream_downstream():
    service = ProcessingService()

    downstream = service._describe_downstream(
        TaskType.EXTRACT_PATTERN.value,
        {"pattern_type": "combined"},
    )

    assert downstream == {
        "provider": (
            "runninghub+apyi_gemini+tuzi_gpt_image_2_vip+"
            "seedream"
        ),
        "patternType": "combined",
    }


def test_combined_downstream_identifies_both_kr_requests():
    selected = {"provider": "krapi", "model": "T香蕉3-4K"}
    routes = {"extract_pattern.combined.general_2": selected, "extract_pattern.runninghub": selected}
    downstream = ProcessingService()._describe_downstream(
        TaskType.EXTRACT_PATTERN.value,
        {"pattern_type": "combined", "ai_model_routes": routes},
    )
    assert downstream["provider"] == "krapi_gemini+krapi_gemini+tuzi_gpt_image_2_vip+seedream"
    assert downstream["aiModelRoutes"] == routes


def test_denoise_describes_apyi_pro_4k_downstream():
    service = ProcessingService()

    downstream = service._describe_downstream(TaskType.DENOISE.value, {})

    assert downstream == {
        "provider": "apyi_gemini",
        "model": "gemini-3-pro-image-preview-4k",
        "resolution": "4K",
    }


def test_denoise_estimated_time_matches_apyi_4k_runtime():
    service = ProcessingService()

    assert service.estimated_times[TaskType.DENOISE.value] == 420
