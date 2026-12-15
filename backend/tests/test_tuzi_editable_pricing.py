from decimal import Decimal
from io import BytesIO
from unittest.mock import AsyncMock

import httpx
import pytest
from app.core.database import get_db
from app.main import app
from app.models.task import Task
from app.models.user import User, UserStatus
from app.services.auth_service import AuthService
from app.services.batch_processing_service import BatchProcessingService
from app.services.membership_service import MembershipService
from app.services.processing_service import ProcessingService
from PIL import Image


def make_user(db, user_id, *, admin=False, balance=0):
    user = User(
        user_id=user_id,
        phone=f"qa-{user_id}",
        hashed_password="unused",
        status=UserStatus.ACTIVE,
        is_admin=admin,
        credits=balance,
    )
    db.add(user)
    db.commit()
    return user


@pytest.mark.asyncio
async def test_admin_edit_and_reset_banana_prices_without_changing_other_tiers(
    db_session, monkeypatch
):
    admin = make_user(db_session, "price-admin", admin=True)
    user = make_user(db_session, "price-user")
    auth = AuthService()
    admin_headers = {
        "Authorization": "Bearer "
        + auth.create_access_token({"sub": admin.user_id, "admin_session": True})
    }
    user_headers = {
        "Authorization": "Bearer " + auth.create_access_token({"sub": user.user_id})
    }
    monkeypatch.setitem(app.dependency_overrides, get_db, lambda: db_session)
    url = "/v1/admin/service-prices"

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:

        async def quote(key, quantity=1):
            r = await client.get(
                "/v1/membership/service-cost",
                headers=user_headers,
                params={"service_key": key, "quantity": quantity},
            )
            assert r.status_code == 200, r.text
            return Decimal(str(r.json()["total_cost"]))

        defaults = {
            "prompt_edit_tuzi_banana_8k": 2 * await quote("prompt_edit_pro_4k"),
            "upscale_tuzi_8k": 2 * await quote("upscale_runninghub_4k_ultra"),
        }
        edit_url = f"{url}/prompt_edit/variants/tuzi_banana_8k"
        upscale_url = f"{url}/upscale/variants/tuzi_8k"
        denied = await client.put(
            edit_url, headers=user_headers, json={"priceCredits": "2.37"}
        )
        assert denied.status_code == 403

        response = await client.get(url, headers=admin_headers)
        assert response.status_code == 200, response.text
        groups = response.json()["data"]["services"]
        for key, default in defaults.items():
            variant = next(
                v
                for p in groups
                for v in p["variants"]
                if f"{p['serviceKey']}_{v['variantKey']}" == key
            )
            assert variant["priceCredits"] is None
            assert Decimal(str(variant["effectivePriceCredits"])) == default
            assert variant["defaultPriceLabel"] == "对应 4K 积分的 2 倍"

        old_4k = await quote("prompt_edit_pro_4k")
        banana_4k_url = f"{url}/prompt_edit/variants/tuzi_banana_4k"
        banana_4k_key = "prompt_edit_tuzi_banana_4k"
        assert await quote(banana_4k_key) == old_4k
        old_2k = await quote("prompt_edit")
        changed = await client.put(
            banana_4k_url, headers=admin_headers, json={"priceCredits": "1.71"}
        )
        assert changed.status_code == 200, changed.text
        custom = changed.json()["data"]["variant"]
        assert custom["defaultPriceLabel"] == "香蕉Pro 4K 的生效积分"
        assert custom["effectivePriceCredits"] == 1.71
        assert await quote(banana_4k_key, 2) == Decimal("3.42")
        assert await quote("prompt_edit_tuzi_banana_8k") == Decimal("3.42")
        assert await quote("prompt_edit") == old_2k
        assert await quote("upscale_tuzi_8k") == defaults["upscale_tuzi_8k"]
        for endpoint, value in [(edit_url, "2.37"), (upscale_url, "0")]:
            changed = await client.put(
                endpoint,
                headers=admin_headers,
                json={"priceCredits": value, "inheritPrice": False},
            )
            assert changed.status_code == 200, changed.text
            assert Decimal(
                str(changed.json()["data"]["variant"]["effectivePriceCredits"])
            ) == Decimal(value)
        assert await quote("prompt_edit_pro_4k") == old_4k
        assert await quote("prompt_edit_tuzi_banana_8k", 3) == Decimal("7.11")
        assert await quote("upscale_tuzi_8k") == 0
        changed_prices = await client.get("/v1/membership/public/services")
        rows = changed_prices.json()
        for key, cost in [
            (banana_4k_key, Decimal("1.71")),
            ("prompt_edit_tuzi_banana_8k", Decimal("2.37")),
            ("upscale_tuzi_8k", Decimal(0)),
        ]:
            matches = [p for p in rows if p["service_key"] == key]
            assert len(matches) == 1
            assert Decimal(str(matches[0]["price_credits"])) == cost

        changed_4k = await client.put(
            f"{url}/prompt_edit/variants/pro_4k",
            headers=admin_headers,
            json={"priceCredits": "1.88"},
        )
        assert changed_4k.status_code == 200
        assert await quote(banana_4k_key) == Decimal("1.71")
        free = await client.put(
            banana_4k_url, headers=admin_headers, json={"priceCredits": "0"}
        )
        assert free.status_code == 200
        assert await quote(banana_4k_key) == 0
        assert await quote("prompt_edit_tuzi_banana_8k") == Decimal("2.37")
        for endpoint, expected in [
            (banana_4k_url, Decimal("1.88")),
            (edit_url, Decimal("3.76")),
            (upscale_url, defaults["upscale_tuzi_8k"]),
        ]:
            cleared = await client.put(
                endpoint,
                headers=admin_headers,
                json={"priceCredits": None, "inheritPrice": True},
            )
            assert cleared.status_code == 200, cleared.text
            result = cleared.json()["data"]["variant"]
            assert result["priceCredits"] is None
            assert Decimal(str(result["effectivePriceCredits"])) == expected
        assert await quote("prompt_edit_tuzi_banana_8k") == Decimal("3.76")
        assert await quote("upscale_tuzi_8k") == defaults["upscale_tuzi_8k"]


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["tuzi_banana_4k", "tuzi_banana_8k"])
async def test_custom_prices_are_snapshotted_on_new_tasks(db_session, monkeypatch, mode):
    user = make_user(db_session, "price-task-user", balance=30)
    prices = MembershipService()
    service = ProcessingService()
    batch_service = BatchProcessingService()
    monkeypatch.setattr(
        service.file_service,
        "save_upload_file",
        AsyncMock(return_value="/files/originals/input.png"),
    )
    monkeypatch.setattr(
        batch_service.file_service,
        "save_upload_file",
        AsyncMock(return_value="/files/originals/input.png"),
    )
    monkeypatch.setattr(service, "_process_task_async", AsyncMock())
    monkeypatch.setattr(batch_service, "_process_batch_async", AsyncMock())
    with BytesIO() as buf:
        Image.new("RGB", (64, 64)).save(buf, format="PNG")
        image = buf.getvalue()
    await prices.update_service_variant_price(
        db_session, "prompt_edit", mode, price_credits=Decimal("2.37")
    )
    await prices.update_service_variant_price(
        db_session, "upscale", "tuzi_8k", price_credits=Decimal("2.19")
    )
    task = await service.create_task(
        db_session,
        user,
        "prompt_edit",
        image,
        "x.png",
        {"model": mode, "instruction": "edit"},
    )
    batch = await batch_service.create_batch_task(
        db_session,
        user,
        "upscale",
        [(image, "x.png"), (image, "y.png")],
        {"engine": "tuzi_8k"},
    )
    assert task.credits_used == Decimal("2.37")
    assert user.credits == Decimal("27.63")
    assert batch.total_credits_used == Decimal("4.38")
    await prices.update_service_variant_price(
        db_session, "upscale", "tuzi_8k", price_credits=Decimal("3.01")
    )
    assert await prices.calculate_service_cost(
        db_session, "upscale_tuzi_8k"
    ) == Decimal("3.01")
    children = db_session.query(Task).filter_by(batch_id=batch.id).all()
    assert len(children) == 2
    assert all(child.credits_used == Decimal("2.19") for child in children)

    edits = await batch_service.create_batch_task(
        db_session, user, "prompt_edit",
        [(image, "a.png"), (image, "b.png")],
        {"model": mode, "instruction": "edit"},
    )
    await prices.update_service_variant_price(
        db_session, "prompt_edit", mode, price_credits=Decimal("1.45")
    )
    assert edits.total_credits_used == Decimal("4.74")
    assert task.credits_used == Decimal("2.37")
    children = db_session.query(Task).filter_by(batch_id=edits.id).all()
    assert len(children) == 2
    assert all(child.credits_used == Decimal("2.37") for child in children)
