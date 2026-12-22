from aiogram import BaseMiddleware
from asgiref.sync import sync_to_async
from django.db import close_old_connections

# thread_sensitive: the same thread, and so the same connection, the handlers use.
close_connections = sync_to_async(close_old_connections, thread_sensitive=True)


class DatabaseConnectionMiddleware(BaseMiddleware):
    """Does for each Telegram update what Django does around each web request."""

    async def __call__(self, handler, event, data):
        await close_connections()
        try:
            return await handler(event, data)
        finally:
            await close_connections()
