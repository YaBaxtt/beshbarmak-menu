import logging

from aiogram import BaseMiddleware
from asgiref.sync import sync_to_async
from django.db import InterfaceError, OperationalError, close_old_connections

logger = logging.getLogger(__name__)

# thread_sensitive: the same thread, and so the same connection, the handlers use.
close_connections = sync_to_async(close_old_connections, thread_sensitive=True)


class DatabaseConnectionMiddleware(BaseMiddleware):
    """Does for each Telegram update what Django does around each web request."""

    async def __call__(self, handler, event, data):
        await close_connections()
        try:
            return await handler(event, data)
        except (OperationalError, InterfaceError):
            # Never replay a callback: a reservation may already have been accepted.
            logger.exception("Database unavailable during Telegram update")
            text = "Baza bilan aloqa uzildi. Holatni birozdan keyin tekshiring."
            if event.callback_query:
                await event.callback_query.answer(text, show_alert=True)
            elif event.message:
                await event.message.answer(text)
        finally:
            await close_connections()
