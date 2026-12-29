from __future__ import annotations

import hashlib
import hmac
import json
import time
from types import SimpleNamespace
from urllib.parse import urlencode

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.api.server import create_app
from app.config import Settings
from app.db import Database
from app.security import AuthError, verify_telegram_init_data
from app.services import GameService, ServiceError

BOT_TOKEN = "123456:TEST_TOKEN_SECRET_VALUE"


def make_init_data(user: dict, bot_token: str = BOT_TOKEN, auth_date: int | None = None, start_param: str = "") -> str:
    pairs = {
        "auth_date": str(auth_date if auth_date is not None else int(time.time())),
        "user": json.dumps(user, separators=(",", ":")),
    }
    if start_param:
        pairs["start_param"] = start_param
    check = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
    secret = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    pairs["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return urlencode(pairs)


@pytest_asyncio.fixture
async def env(tmp_path):
    settings = Settings(
        bot_token=BOT_TOKEN,
        bot_username="yulduz_tut_test_bot",
        webapp_url="https://example.com/webapp/",
        admin_ids=frozenset({999}),
        adsgram_secret="ads_secret_123",
        db_path=str(tmp_path / "test.db"),
        dev_mode=False,
        allow_dev_ads=False,
    )
    db = Database(settings.resolved_db_path)
    await db.connect()
    service = GameService(db, settings)
    try:
        yield service, db, settings
    finally:
        await db.close()


def test_init_data_verification():
    raw = make_init_data({"id": 777, "first_name": "Ali", "username": "ali_uz"}, start_param="ref_111")
    u = verify_telegram_init_data(raw, BOT_TOKEN)
    assert u.id == 777
    assert u.first_name == "Ali"
    assert u.username == "ali_uz"
    assert u.start_param == "ref_111"

    with pytest.raises(AuthError):
        verify_telegram_init_data(raw + "x", BOT_TOKEN)

    expired = make_init_data({"id": 777, "first_name": "Ali"}, auth_date=int(time.time()) - 90000)
    with pytest.raises(AuthError):
        verify_telegram_init_data(expired, BOT_TOKEN, max_age_sec=86400)


@pytest.mark.asyncio
async def test_referral_daily_and_game_anticheat(env):
    service, db, _ = env
    ref_user, is_new_r, _ = await service.ensure_user(100, "Jasur", "jasur")
    assert is_new_r and ref_user["lives"] == 5

    player, is_new_p, ref_id = await service.ensure_user(200, "Madina", "madina", ref_param="ref_100")
    assert is_new_p and ref_id == 100

    ref_after = await db.fetchone("SELECT lives, referral_count FROM users WHERE id = 100")
    assert ref_after["lives"] == 6
    assert ref_after["referral_count"] == 1

    # Daily bonus only once
    res_daily = await service.claim_daily_bonus(200)
    assert res_daily["pointsAdded"] == 5
    with pytest.raises(ServiceError):
        await service.claim_daily_bonus(200)

    # Start game & anti-cheat checks
    start = await service.start_game(200, "catcher")
    sid = start["sessionId"]

    # Too fast
    with pytest.raises(ServiceError):
        await service.finish_game(200, sid, raw_score=10, stars_caught=4, diamonds_caught=0, bombs_hit=0, max_combo=1)

    # Move started_at back 12s to simulate real play
    await db.execute("UPDATE game_sessions SET started_at = ? WHERE id = ?", (time.time() - 12.0, sid))
    await db.commit()

    # Implausible score for caught items
    with pytest.raises(ServiceError):
        await service.finish_game(200, sid, raw_score=500, stars_caught=2, diamonds_caught=0, bombs_hit=0, max_combo=1)

    # Valid finish (10 stars * 3 = 30, 2 diamonds * 8 = 16 -> 46)
    fin = await service.finish_game(200, sid, raw_score=46, stars_caught=10, diamonds_caught=2, bombs_hit=0, max_combo=2)
    assert fin["totalScore"] == 46
    assert fin["refBonus"] == 2  # 5% of 46

    ref_bonus_row = await db.fetchone("SELECT balance, referral_bonus FROM users WHERE id = 100")
    assert ref_bonus_row["balance"] == 2
    assert ref_bonus_row["referral_bonus"] == 2

    # Replay must fail
    with pytest.raises(ServiceError):
        await service.finish_game(200, sid, raw_score=46, stars_caught=10, diamonds_caught=2, bombs_hit=0, max_combo=2)


@pytest.mark.asyncio
async def test_payments_ads_withdrawals_and_channels(env):
    service, db, _ = env
    await service.ensure_user(300, "Bekzod", "bekzod")

    # Adsgram callback + idempotency + claim
    ev = await service.record_adsgram_event(300, "ev_1", "points")
    assert ev["ok"] and not ev["duplicate"]
    ev_dup = await service.record_adsgram_event(300, "ev_1", "points")
    assert ev_dup["duplicate"]
    ad_res = await service.claim_ad_reward(300, "points", event_id="ev_1")
    assert ad_res["pointsAdded"] == 10

    # Without unused event and allow_dev_ads=False, claim fails
    with pytest.raises(ServiceError):
        await service.claim_ad_reward(300, "points")

    # Telegram Stars payment idempotency
    pay_st = await service.create_payment(300, "stars", "st_5000", "stars")
    p1 = await service.mark_stars_payment_paid(pay_st["payload"], "tg_chg_1", pay_st["amountTgStars"])
    p2 = await service.mark_stars_payment_paid(pay_st["payload"], "tg_chg_1", pay_st["amountTgStars"])
    assert p1["status"] == "paid" and p2["status"] == "paid"
    st_after = await service.get_state(300)
    assert st_after["user"]["balance"] == 10 + 5600  # 5000 + 600 bonus

    # Manual VIP approval
    pay_vip = await service.create_payment(300, "vip", "vip_7d", "click", note="check 123")
    await service.resolve_manual_payment(pay_vip["id"], approve=True, admin_id=999)
    st_vip = await service.get_state(300)
    assert st_vip["user"]["isVip"] is True

    # Withdrawal + rejection refund
    wd = await service.create_withdrawal(300, "card_10k", "8600123456789012")
    bal_after_wd = wd["state"]["user"]["balance"]
    assert bal_after_wd == 5610 - 3500
    await service.resolve_withdrawal(wd["withdrawal"]["id"], approve=False, admin_id=999)
    st_refund = await service.get_state(300)
    assert st_refund["user"]["balance"] == 5610

    # Channel verification with fake bot
    class FakeBot:
        def __init__(self, status: str) -> None:
            self._status = status

        async def get_chat_member(self, chat_id: str, user_id: int):
            return SimpleNamespace(status=self._status)

    with pytest.raises(ServiceError):
        await service.verify_and_claim_channel(300, "ch_main", FakeBot("left"))

    ch_ok = await service.verify_and_claim_channel(300, "ch_main", FakeBot("member"))
    assert ch_ok["pointsAdded"] == 20
    with pytest.raises(ServiceError):
        await service.verify_and_claim_channel(300, "ch_main", FakeBot("member"))


@pytest.mark.asyncio
async def test_api_endpoints_and_auth(env):
    service, _, _ = env
    app = create_app(service, bot=None)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        assert (await client.get("/api/health")).status_code == 200
        assert (await client.get("/api/config")).status_code == 200
        # Missing initData rejected when DEV_MODE=false
        assert (await client.get("/api/state")).status_code == 401

        hdr = {"X-Telegram-Init-Data": make_init_data({"id": 500, "first_name": "Dilshod"})}
        st = await client.get("/api/state", headers=hdr)
        assert st.status_code == 200
        assert st.json()["user"]["profileId"] == "YT-500"

        # Adsgram callback secret check
        bad = await client.get("/api/ads/adsgram-callback?userid=500&eventid=e1&purpose=life&secret=wrong")
        assert bad.status_code == 403
        good = await client.get("/api/ads/adsgram-callback?userid=500&eventid=e1&purpose=life&secret=ads_secret_123")
        assert good.status_code == 200

        # Static webapp served
        page = await client.get("/webapp/")
        assert page.status_code == 200
        assert "Yulduz Tut" in page.text
