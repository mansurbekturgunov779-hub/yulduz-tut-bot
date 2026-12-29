from __future__ import annotations

import logging
from typing import Any

from aiogram.types import LabeledPrice
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from pydantic import BaseModel, Field

from app.bot.handlers_admin import notify_admins_payment, notify_admins_withdrawal
from app.security import AuthError, VerifiedUser, verify_telegram_init_data
from app.services import GameService, ServiceError

logger = logging.getLogger(__name__)


class SoundPayload(BaseModel):
    soundOn: bool


class GameStartPayload(BaseModel):
    mode: str = Field(pattern="^(catcher|reflex)$")


class GameFinishPayload(BaseModel):
    sessionId: str = Field(min_length=8, max_length=64)
    score: int = Field(ge=0, le=100000)
    starsCaught: int = Field(ge=0, le=500)
    diamondsCaught: int = Field(ge=0, le=500)
    bombsHit: int = Field(ge=0, le=500)
    maxCombo: int = Field(ge=1, le=10)
    mistakes: int = Field(default=0, ge=0, le=50)
    heartsCaught: int = Field(default=0, ge=0, le=10)


class AdClaimPayload(BaseModel):
    purpose: str = Field(pattern="^(life|points|double)$")
    sessionId: str | None = None
    eventId: str | None = None


class ChannelVerifyPayload(BaseModel):
    channelId: str = Field(min_length=1, max_length=64)


class WithdrawPayload(BaseModel):
    rewardId: str = Field(min_length=1, max_length=64)
    dest: str = Field(min_length=1, max_length=120)


class PaymentCreatePayload(BaseModel):
    kind: str = Field(pattern="^(vip|stars)$")
    itemId: str = Field(min_length=1, max_length=64)
    method: str = Field(pattern="^(click|card|stars)$")
    note: str = Field(default="", max_length=120)


def build_api_router() -> APIRouter:
    router = APIRouter(prefix="/api")

    def get_service(request: Request) -> GameService:
        return request.app.state.service

    def get_bot(request: Request) -> Any | None:
        return getattr(request.app.state, "bot", None)

    async def get_current_user(
        request: Request,
        x_telegram_init_data: str | None = Header(default=None),
        x_dev_user_id: str | None = Header(default=None),
        x_dev_user_name: str | None = Header(default=None),
    ) -> VerifiedUser:
        service: GameService = request.app.state.service
        settings = service.settings

        if x_telegram_init_data:
            try:
                vu = verify_telegram_init_data(
                    init_data=x_telegram_init_data,
                    bot_token=settings.bot_token,
                    max_age_sec=settings.init_data_max_age_sec,
                )
            except AuthError as exc:
                raise HTTPException(status_code=401, detail=str(exc)) from exc
            await service.ensure_user(vu.id, vu.first_name, vu.username, ref_param=vu.start_param)
            return vu

        if settings.dev_mode:
            dev_id = 100001
            if x_dev_user_id and x_dev_user_id.isdigit():
                dev_id = max(1, int(x_dev_user_id))
            dev_name = (x_dev_user_name or "Siz (dev)")[:48]
            await service.ensure_user(dev_id, dev_name, "dev_player")
            return VerifiedUser(id=dev_id, first_name=dev_name, username="dev_player", is_dev=True)

        raise HTTPException(status_code=401, detail="Telegram autentifikatsiya talab qilinadi.")

    def _raise_http(exc: ServiceError) -> None:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    @router.get("/health")
    async def health() -> dict[str, Any]:
        return {"ok": True}

    @router.get("/config")
    async def public_config(service: GameService = Depends(get_service)) -> dict[str, Any]:
        return await service.get_public_config()

    @router.get("/state")
    async def state(
        user: VerifiedUser = Depends(get_current_user),
        service: GameService = Depends(get_service),
    ) -> dict[str, Any]:
        try:
            return await service.get_state(user.id)
        except ServiceError as exc:
            _raise_http(exc)

    @router.post("/settings/sound")
    async def set_sound(
        body: SoundPayload,
        user: VerifiedUser = Depends(get_current_user),
        service: GameService = Depends(get_service),
    ) -> dict[str, Any]:
        return await service.set_sound(user.id, body.soundOn)

    @router.post("/daily-bonus")
    async def daily_bonus(
        user: VerifiedUser = Depends(get_current_user),
        service: GameService = Depends(get_service),
    ) -> dict[str, Any]:
        try:
            return await service.claim_daily_bonus(user.id)
        except ServiceError as exc:
            _raise_http(exc)

    @router.post("/game/start")
    async def game_start(
        body: GameStartPayload,
        user: VerifiedUser = Depends(get_current_user),
        service: GameService = Depends(get_service),
    ) -> dict[str, Any]:
        try:
            return await service.start_game(user.id, body.mode)
        except ServiceError as exc:
            _raise_http(exc)

    @router.post("/game/finish")
    async def game_finish(
        body: GameFinishPayload,
        user: VerifiedUser = Depends(get_current_user),
        service: GameService = Depends(get_service),
    ) -> dict[str, Any]:
        try:
            return await service.finish_game(
                user_id=user.id,
                session_id=body.sessionId,
                raw_score=body.score,
                stars_caught=body.starsCaught,
                diamonds_caught=body.diamondsCaught,
                bombs_hit=body.bombsHit,
                max_combo=body.maxCombo,
                mistakes=body.mistakes,
                hearts_caught=body.heartsCaught,
            )
        except ServiceError as exc:
            _raise_http(exc)

    @router.get("/ads/adsgram-callback")
    async def adsgram_callback(
        userid: int = Query(...),
        eventid: str = Query(...),
        purpose: str = Query(default="points"),
        secret: str = Query(default=""),
        service: GameService = Depends(get_service),
    ) -> dict[str, Any]:
        expected = service.settings.adsgram_secret
        if not expected or secret != expected:
            raise HTTPException(status_code=403, detail="Invalid Adsgram secret.")
        try:
            return await service.record_adsgram_event(user_id=userid, event_id=eventid, purpose=purpose)
        except ServiceError as exc:
            _raise_http(exc)

    @router.post("/ads/claim")
    async def ad_claim(
        body: AdClaimPayload,
        user: VerifiedUser = Depends(get_current_user),
        service: GameService = Depends(get_service),
    ) -> dict[str, Any]:
        try:
            return await service.claim_ad_reward(
                user_id=user.id,
                purpose=body.purpose,
                session_id=body.sessionId,
                event_id=body.eventId,
            )
        except ServiceError as exc:
            _raise_http(exc)

    @router.post("/channels/verify")
    async def channel_verify(
        request: Request,
        body: ChannelVerifyPayload,
        user: VerifiedUser = Depends(get_current_user),
        service: GameService = Depends(get_service),
    ) -> dict[str, Any]:
        try:
            return await service.verify_and_claim_channel(user.id, body.channelId, get_bot(request))
        except ServiceError as exc:
            _raise_http(exc)

    @router.post("/withdraw")
    async def withdraw(
        request: Request,
        body: WithdrawPayload,
        user: VerifiedUser = Depends(get_current_user),
        service: GameService = Depends(get_service),
    ) -> dict[str, Any]:
        try:
            res = await service.create_withdrawal(user.id, body.rewardId, body.dest)
        except ServiceError as exc:
            _raise_http(exc)
        await notify_admins_withdrawal(get_bot(request), service.settings, res["withdrawal"])
        return res

    @router.post("/payments/create")
    async def create_payment(
        request: Request,
        body: PaymentCreatePayload,
        user: VerifiedUser = Depends(get_current_user),
        service: GameService = Depends(get_service),
    ) -> dict[str, Any]:
        try:
            pay = await service.create_payment(user.id, body.kind, body.itemId, body.method, body.note)
        except ServiceError as exc:
            _raise_http(exc)

        bot = get_bot(request)
        if body.method == "stars":
            if bot is None or not service.settings.has_real_bot_token:
                raise HTTPException(
                    status_code=503,
                    detail="Telegram Stars to‘lovi uchun real BOT_TOKEN ulanmagan.",
                )
            try:
                invoice_link = await bot.create_invoice_link(
                    title=pay["title"],
                    description=f"Yulduz Tut — {pay['title']} (Profil: {pay['profileId']})",
                    payload=pay["payload"],
                    currency="XTR",
                    prices=[LabeledPrice(label=pay["title"], amount=pay["amountTgStars"])],
                )
            except Exception as exc:
                logger.exception("create_invoice_link failed")
                raise HTTPException(status_code=502, detail="Telegram Stars invoice yaratib bo‘lmadi.") from exc
            return {
                "payment": pay,
                "invoiceLink": invoice_link,
                "state": await service.get_state(user.id),
            }

        await notify_admins_payment(bot, service.settings, pay)
        return {
            "payment": pay,
            "instructions": {
                "card": service.settings.payment_card_number,
                "holder": service.settings.payment_card_holder,
                "note": service.settings.payment_note,
                "reference": f"#{pay['id']} / {pay['profileId']}",
            },
            "state": await service.get_state(user.id),
        }

    return router
