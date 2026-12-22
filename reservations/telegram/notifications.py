import html

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from menu.models import Review
from reservations.models import Complaint, Reservation


def reservation_text(reservation, occasion=None):
    occasion = occasion or reservation.get_occasion_label("uz")
    comment = reservation.customer_comment or "Izoh yo‘q"
    return (
        f"🆕 <b>Yangi bron {html.escape(reservation.public_number)}</b>\n\n"
        f"📅 {reservation.date:%d.%m.%Y}\n"
        f"🕐 {reservation.time:%H:%M}\n\n"
        f"👥 Mehmonlar: {reservation.guests_count}\n"
        f"🏠 {html.escape(reservation.space.localized_name('uz'))}\n\n"
        f"👤 {html.escape(reservation.customer_name)}\n"
        f"📞 {html.escape(reservation.phone)}\n\n"
        f"🎉 Tashrif sababi: {html.escape(occasion)}\n"
        f"💬 Izoh: {html.escape(comment)}"
    )


def reservation_message(pk):
    reservation = Reservation.objects.select_related("space").get(pk=pk)
    if reservation.status != Reservation.Status.PENDING:
        return None
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Tasdiqlash", callback_data=f"accept:{reservation.pk}"), InlineKeyboardButton(text="🕐 Boshqa vaqt", callback_data=f"propose:{reservation.pk}")],
        [InlineKeyboardButton(text="❌ Rad etish", callback_data=f"reject:{reservation.pk}"), InlineKeyboardButton(text="📋 Batafsil", callback_data=f"detail:{reservation.pk}")],
    ])
    return reservation_text(reservation), keyboard


def complaint_message(pk):
    complaint = Complaint.objects.select_related("space").get(pk=pk)
    if complaint.status != Complaint.Status.NEW:
        return None
    place = complaint.space.localized_name("uz") if complaint.space else "Ko‘rsatilmagan"
    if complaint.place_details:
        place = f"{place} · {complaint.place_details}"
    text = (
        f"⚠️ <b>Yangi shikoyat {html.escape(complaint.public_number or '')}</b>\n\n"
        f"📌 <b>Sabab:</b> {html.escape(complaint.localized_reason('uz'))}\n"
        f"🏠 <b>Joy:</b> {html.escape(place)}\n\n"
        f"📝 {html.escape(complaint.description)}\n\n"
        "🔒 Shikoyat anonim yuborilgan."
    )
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="👀 Ko‘rib chiqishga olish", callback_data=f"complaint_review:{complaint.pk}:new:1")],
        [InlineKeyboardButton(text="📋 Barcha shikoyatlar", callback_data="complaints:new:1")],
    ])
    return text, keyboard


def review_message(pk):
    review = Review.objects.get(pk=pk)
    if review.is_published or review.admin_note:
        return None
    guest = review.guest_name or "Anonim mehmon"
    text = (
        "⭐ <b>Yangi mehmon fikri</b>\n\n"
        f"👤 {html.escape(guest)}\n"
        f"⭐ {'★' * review.rating}{'☆' * (5 - review.rating)}\n"
        f"🌐 Til: {html.escape(review.get_language_display())}\n\n"
        f"💬 {html.escape(review.text)}\n\n"
        "Fikr saytda ko‘rinishi uchun uni tasdiqlang."
    )
    keyboard = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="✅ Saytda ko‘rsatish", callback_data=f"review_publish:{review.pk}"),
        InlineKeyboardButton(text="⛔ Yashirish", callback_data=f"review_hide:{review.pk}"),
    ]])
    return text, keyboard
