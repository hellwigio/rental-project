from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.bookings.models import Booking

from .models import Review

REVIEW_WINDOW_DAYS = 30


# Публикует отзыв арендатора на завершенную бронь внутри транзакции.
@transaction.atomic
def leave_review(user, booking, **fields):
    # Блокирует бронь, чтобы исключить гонку при параллельной отправке двух отзывов.
    booking = Booking.objects.select_for_update().get(pk=booking.pk)
    # Оставить отзыв может только арендатор, который жил по этой брони.
    if booking.renter_id != user.pk:
        raise PermissionDenied()
    today = timezone.localdate()
    # Отзыв разрешен только после завершения проживания (checked_in и дата выезда прошла).
    if booking.status != Booking.Status.CHECKED_IN or booking.end_date > today:
        raise ValidationError("A completed stay is required.")
    # Проверяет 30-дневное окно после выезда, пока можно оставить отзыв.
    if today > booking.end_date + timedelta(days=REVIEW_WINDOW_DAYS):
        raise ValidationError("Review window has expired.")
    # Гарантирует не более одного отзыва на одну бронь (дополнительно к OneToOneField).
    if Review.objects.filter(booking=booking).exists():
        raise ValidationError("This stay already has a review.")
    return Review.objects.create(booking=booking, **fields)
