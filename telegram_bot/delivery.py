"""Drain the transactional outbox in the existing polling process."""

import asyncio
import logging
from datetime import timedelta

from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter
from asgiref.sync import sync_to_async
from django.core.exceptions import ObjectDoesNotExist
from django.db import close_old_connections, transaction
from django.utils import timezone

from reservations.models import TelegramDelivery
from reservations.telegram.notifications import complaint_message, reservation_message, review_message
from reservations.telegram.outbox import recipients

logger = logging.getLogger(__name__)
BUILDERS = {
    "reservation": reservation_message,
    "complaint": complaint_message,
    "review": review_message,
}


@sync_to_async(thread_sensitive=True)
def claim():
    close_old_connections()
    try:
        with transaction.atomic():
            now = timezone.now()
            job = (TelegramDelivery.objects.select_for_update(skip_locked=True)
                   .filter(due__lte=now).order_by("due", "pk").first())
            if not job:
                return None
            # Release the lock before network I/O. A crashed worker loses its lease.
            job.due = now + timedelta(seconds=90)
            job.attempts += 1
            job.save(update_fields=["due", "attempts"])
        message = None
        if recipients().filter(pk=job.recipient_id, telegram_id=job.telegram_id).exists():
            try:
                message = BUILDERS[job.kind](job.object_id)
            except ObjectDoesNotExist:
                pass
        return job, message
    finally:
        close_old_connections()


@sync_to_async(thread_sensitive=True)
def finish(job, delay):
    close_old_connections()
    try:
        current = TelegramDelivery.objects.filter(pk=job.pk, attempts=job.attempts)
        if delay is None:
            current.delete()
        else:
            current.update(due=timezone.now() + timedelta(seconds=delay))
    finally:
        close_old_connections()


async def deliver_one(bot):
    claimed = await claim()
    if not claimed:
        return False
    job, message = claimed
    delay = None
    if message:
        text, keyboard = message
        try:
            await bot.send_message(job.telegram_id, text, parse_mode="HTML",
                                   reply_markup=keyboard, request_timeout=15)
        except (TelegramForbiddenError, TelegramBadRequest) as exc:
            logger.error("Telegram delivery #%s rejected: %s", job.pk, type(exc).__name__)
        except Exception as exc:
            delay = min(5 * 2 ** min(job.attempts - 1, 8), 900)
            if isinstance(exc, TelegramRetryAfter):
                delay = max(delay, exc.retry_after)
            logger.warning("Delivery #%s: %s, retry in %ss", job.pk, type(exc).__name__, delay)
    await finish(job, delay)
    return True


async def run_delivery(bot):
    while True:
        try:
            if not await deliver_one(bot):
                await asyncio.sleep(3)
        except Exception:
            logger.exception("Telegram outbox unavailable, retrying in 10 seconds")
            await asyncio.sleep(10)
