import logging

from reservations.models import StaffProfile, TelegramDelivery


logger = logging.getLogger(__name__)


def recipients():
    return StaffProfile.objects.filter(
        is_active=True, user__is_active=True, telegram_notifications_enabled=True,
        telegram_id__isnull=False, role__in=(StaffProfile.Role.OWNER, StaffProfile.Role.MANAGER),
    )


def enqueue(kind, object_id):
    """Called in the same transaction as the submission, even on a tokenless Web."""
    deliveries = [
        TelegramDelivery(kind=kind, object_id=object_id, recipient_id=pk, telegram_id=chat_id)
        for pk, chat_id in recipients().values_list("pk", "telegram_id")
    ]
    if not deliveries:
        logger.warning("No active Telegram recipients for %s #%s", kind, object_id)
    TelegramDelivery.objects.bulk_create(deliveries)
