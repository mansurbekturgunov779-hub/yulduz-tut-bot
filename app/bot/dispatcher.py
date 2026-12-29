from __future__ import annotations

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode

from app.bot.handlers_admin import create_admin_router
from app.bot.handlers_user import create_user_router
from app.config import Settings
from app.services import GameService


def create_bot_and_dispatcher(service: GameService, settings: Settings) -> tuple[Bot, Dispatcher]:
    bot = Bot(
        token=settings.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = Dispatcher()
    dp.include_router(create_admin_router(service, settings))
    dp.include_router(create_user_router(service, settings))
    return bot, dp
