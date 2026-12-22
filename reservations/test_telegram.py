from datetime import timedelta
from unittest import skipUnless
from unittest.mock import AsyncMock, Mock

from aiogram.exceptions import TelegramRetryAfter
from aiogram.methods import SendMessage
from asgiref.sync import async_to_sync
from django.contrib.auth import get_user_model
from django.db import OperationalError, connection, transaction
from django.test import SimpleTestCase, TransactionTestCase
from django.utils import timezone

from telegram_bot.db import DatabaseConnectionMiddleware
from telegram_bot.delivery import claim, deliver_one
from telegram_bot.handlers import authorized_profile

from menu.models import Review

from .models import Complaint, DiningSpace, Reservation, StaffProfile, TelegramDelivery
from .telegram.outbox import enqueue


class DeliveryTests(TransactionTestCase):
    def create_pending(self):
        with transaction.atomic():
            item = Reservation.objects.create(
                customer_name="Test", phone="123", guests_count=2, space=self.space,
                date=timezone.localdate() + timedelta(days=2), time="18:00",
            )
            enqueue("reservation", item.pk)
        return item

    def setUp(self):
        for chat_id in (111, 222):
            user = get_user_model().objects.create_user(username=f"test_{chat_id}")
            StaffProfile.objects.create(user=user, telegram_id=chat_id)
        self.space = DiningSpace.objects.create(name="Test", capacity_max=6)
        self.bot = Mock(send_message=AsyncMock())
        self.send = async_to_sync(deliver_one)
        self.reservation = self.create_pending()

    def test_retry_only_failed_recipient(self):
        self.bot.send_message.side_effect = [TimeoutError(), None, None]
        self.assertTrue(self.send(self.bot))
        self.assertTrue(self.send(self.bot))
        self.assertFalse(self.send(self.bot))
        failed = TelegramDelivery.objects.get()
        self.assertEqual(failed.telegram_id, self.bot.send_message.await_args_list[0].args[0])
        self.assertEqual(failed.attempts, 1)
        TelegramDelivery.objects.update(due=timezone.now())
        self.assertTrue(self.send(self.bot))
        self.assertEqual(self.bot.send_message.await_args.args[0], failed.telegram_id)
        self.assertIn(self.reservation.public_number, self.bot.send_message.await_args.args[1])
        self.assertFalse(TelegramDelivery.objects.exists())

    def test_lease_recovered_after_interruption_and_rate_limit(self):
        job, _ = async_to_sync(claim)()
        TelegramDelivery.objects.exclude(pk=job.pk).delete()
        self.assertFalse(self.send(self.bot))
        TelegramDelivery.objects.update(due=timezone.now())
        before = timezone.now()
        self.bot.send_message.side_effect = TelegramRetryAfter(
            method=SendMessage(chat_id=job.telegram_id, text="test"), message="wait", retry_after=120,
        )
        self.assertTrue(self.send(self.bot))
        job.refresh_from_db()
        self.assertGreaterEqual(job.due, before + timedelta(seconds=120))

    def test_recheck_access_and_skip_processed_reservations(self):
        StaffProfile.objects.update(is_active=False)
        self.send(self.bot)
        StaffProfile.objects.update(is_active=True)
        self.reservation.status = self.reservation.Status.ACCEPTED
        self.reservation.save()
        self.send(self.bot)
        self.bot.send_message.assert_not_awaited()
        self.assertFalse(TelegramDelivery.objects.exists())

    def test_review_and_complaint(self):
        TelegramDelivery.objects.all().delete()
        StaffProfile.objects.filter(telegram_id=111).update(telegram_notifications_enabled=False)
        review = Review.objects.create(text="Test <review>", rating=5)
        complaint = Complaint.objects.create(reason=Complaint.Reason.COLD_FOOD, description="Cold")
        enqueue("review", review.pk)
        enqueue("complaint", complaint.pk)
        self.send(self.bot)
        self.send(self.bot)
        self.assertIn("&lt;review&gt;", self.bot.send_message.await_args_list[0].args[1])
        self.assertIn("Cold", self.bot.send_message.await_args.args[1])
        self.assertFalse(TelegramDelivery.objects.exists())

    def test_rollback_removes_jobs(self):
        with transaction.atomic():
            self.create_pending()
            self.assertEqual(TelegramDelivery.objects.count(), 4)
            transaction.set_rollback(True)
        self.assertEqual(TelegramDelivery.objects.count(), 2)


class MiddlewareTests(SimpleTestCase):
    async def test_outage_does_not_replay_mutations(self):
        event = Mock(callback_query=Mock(answer=AsyncMock()))
        handler = AsyncMock(side_effect=OperationalError("connection is closed"))
        with self.assertLogs("telegram_bot.db", "ERROR"):
            await DatabaseConnectionMiddleware()(handler, event, {})
        handler.assert_awaited_once()
        event.callback_query.answer.assert_awaited_once()


@skipUnless(connection.vendor == "postgresql", "PostgreSQL health checks")
class PostgresRecoveryTests(TransactionTestCase):
    def test_closed_driver_connection_reopens_before_authorization(self):
        user = get_user_model().objects.create_user(username="test_manager")
        profile = StaffProfile.objects.create(user=user, telegram_id=123)
        old = connection.connection
        old.close()

        async def handler(event, data):
            return await authorized_profile(123)

        result = async_to_sync(DatabaseConnectionMiddleware().__call__)(handler, None, {})
        self.assertEqual(result.pk, profile.pk)
        self.assertIsNot(connection.connection, old)
