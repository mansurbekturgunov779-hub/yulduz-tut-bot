from __future__ import annotations

import asyncio
import logging

import uvicorn

from app.api.server import create_app
from app.bot.dispatcher import create_bot_and_dispatcher
from app.config import load_settings
from app.db import Database
from app.services import GameService

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
)
logger = logging.getLogger("yulduz_tut")


async def main() -> None:
    settings = load_settings()
    db = Database(settings.resolved_db_path)
    await db.connect()
    service = GameService(db, settings)

    bot = None
    dp = None
    if settings.has_real_bot_token:
        bot, dp = create_bot_and_dispatcher(service, settings)
        logger.info("Telegram Bot initialized (@%s)", settings.bot_username)
    else:
        logger.warning("BOT_TOKEN is not set (or still placeholder). Running API + Mini App only.")
        if not settings.dev_mode:
            logger.warning("Tip: set DEV_MODE=true and ALLOW_DEV_ADS=true in .env for local browser testing.")

    app = create_app(service, bot=bot)
    uv_config = uvicorn.Config(app, host=settings.host, port=settings.port, log_level="info")
    server = uvicorn.Server(uv_config)

    tasks: list[asyncio.Task[None]] = [asyncio.create_task(server.serve(), name="fastapi")]
    if bot is not None and dp is not None:
        tasks.append(
            asyncio.create_task(
                dp.start_polling(bot, handle_signals=False),
                name="aiogram_polling",
            )
        )

    try:
        done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in pending:
            task.cancel()
        for task in done:
            exc = task.exception()
            if exc:
                raise exc
    finally:
        if dp is not None:
            await dp.storage.close()
        if bot is not None:
            await bot.session.close()
        await db.close()
        logger.info("Shutdown complete.")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
