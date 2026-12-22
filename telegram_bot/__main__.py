import asyncio
import os

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django
django.setup()

from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage
from django.conf import settings

from .db import DatabaseConnectionMiddleware
from .delivery import run_delivery
from .handlers import router


async def main():
    if not settings.BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN не задан")
    bot = Bot(settings.BOT_TOKEN)
    dispatcher = Dispatcher(storage=MemoryStorage())
    dispatcher.update.outer_middleware(DatabaseConnectionMiddleware())
    dispatcher.include_router(router)
    async with bot:
        worker = asyncio.create_task(run_delivery(bot))
        try:
            await dispatcher.start_polling(bot, close_bot_session=False)
        finally:
            worker.cancel()
            await asyncio.gather(worker, return_exceptions=True)


if __name__ == "__main__":
    asyncio.run(main())
