from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Avg, Count, DecimalField, Q, Sum, Value
from django.db.models.functions import Coalesce, Round
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.listings.models import Listing, ListingView
from apps.reviews.models import Review

from .models import Booking

Status = Booking.Status
MAX_STAY_NIGHTS = 30
MAX_ADVANCE_DAYS = 365
CANCELLATION_NOTICE_DAYS = 2
OCCUPYING_STATUSES = (Status.CONFIRMED, Status.CHECKED_IN)


@transaction.atomic
def reserve(renter, listing, start_date, end_date):
    listing = get_object_or_404(Listing.objects.select_for_update(), pk=listing.pk, is_active=True)
    if not renter.groups.filter(name="renter").exists() or listing.landlord_id == renter.pk:
        raise PermissionDenied("Only a renter can book another owner's listing.")
    today = timezone.localdate()
    if start_date < today or start_date >= end_date:
        raise ValidationError("Choose a future or current arrival and a later departure.")
    nights = (end_date - start_date).days
    if nights > MAX_STAY_NIGHTS:
        raise ValidationError(f"Maximum stay is {MAX_STAY_NIGHTS} nights.")
    if end_date > today + timedelta(days=MAX_ADVANCE_DAYS):
        raise ValidationError(f"Bookings cannot extend more than {MAX_ADVANCE_DAYS} days ahead.")
    if listing.bookings.filter(
        status__in=OCCUPYING_STATUSES,
        start_date__lt=end_date,
        end_date__gt=start_date,
    ).exists():
        raise ValidationError("Dates already occupied.")
    if listing.bookings.filter(
        renter=renter,
        status=Status.PENDING,
        start_date__lt=end_date,
        end_date__gt=start_date,
    ).exists():
        raise ValidationError("You already have a pending request for overlapping dates.")
    total_price = listing.nightly_price * nights
    return Booking.objects.create(
        listing=listing,
        renter=renter,
        start_date=start_date,
        end_date=end_date,
        total_price=total_price,
    )


@transaction.atomic
def change_status(user, booking, target):
    listing = Listing.objects.select_for_update().get(pk=booking.listing_id)
    booking = Booking.objects.select_for_update().get(pk=booking.pk)
    today = timezone.localdate()
    if target == Status.CANCELLED:
        if user.pk == booking.renter_id:
            if booking.status not in (Status.PENDING, Status.CONFIRMED) or today > booking.start_date - timedelta(
                days=CANCELLATION_NOTICE_DAYS
            ):
                raise ValidationError("Cancellation unavailable.")
        elif user.pk == listing.landlord_id and user.groups.filter(name="landlord").exists():
            if booking.status != Status.CONFIRMED or today >= booking.start_date:
                raise ValidationError("Cancellation unavailable.")
        else:
            raise PermissionDenied()
    else:
        if user.pk != listing.landlord_id or not user.groups.filter(name="landlord").exists():
            raise PermissionDenied()
        if target == Status.CHECKED_IN:
            if booking.status != Status.CONFIRMED or not booking.start_date <= today < booking.end_date:
                raise ValidationError("Check-in unavailable.")
        elif target == Status.CONFIRMED:
            if booking.status != Status.PENDING or not listing.is_active or today > booking.start_date:
                raise ValidationError("Invalid status transition.")
            if (
                listing.bookings.filter(
                    status__in=OCCUPYING_STATUSES,
                    start_date__lt=booking.end_date,
                    end_date__gt=booking.start_date,
                )
                .exclude(pk=booking.pk)
                .exists()
            ):
                raise ValidationError("Dates already occupied.")
            listing.bookings.filter(
                status=Status.PENDING,
                start_date__lt=booking.end_date,
                end_date__gt=booking.start_date,
            ).exclude(pk=booking.pk).update(status=Status.REJECTED, updated_at=timezone.now())
        elif target == Status.REJECTED:
            if booking.status != Status.PENDING:
                raise ValidationError("Invalid status transition.")
        else:
            raise ValidationError("Invalid status transition.")
    booking.status = target
    booking.save(update_fields=["status", "updated_at"])
    return booking


def landlord_analytics(user):
    today = timezone.localdate()
    zero_decimal = Value(Decimal("0.00"), output_field=DecimalField(max_digits=12, decimal_places=2))
    booking_stats = Booking.objects.filter(listing__landlord=user).aggregate(
        total_earnings=Coalesce(
            Sum("total_price", filter=Q(status__in=[Status.CONFIRMED, Status.CHECKED_IN])),
            zero_decimal,
        ),
        completed_earnings=Coalesce(
            Sum("total_price", filter=Q(status=Status.CHECKED_IN, end_date__lte=today)),
            zero_decimal,
        ),
        total=Count("pk"),
        pending=Count("pk", filter=Q(status=Status.PENDING)),
        confirmed=Count("pk", filter=Q(status=Status.CONFIRMED)),
        checked_in=Count("pk", filter=Q(status=Status.CHECKED_IN, end_date__gt=today)),
        completed=Count("pk", filter=Q(status=Status.CHECKED_IN, end_date__lte=today)),
        cancelled=Count("pk", filter=Q(status=Status.CANCELLED)),
        rejected=Count("pk", filter=Q(status=Status.REJECTED)),
        with_bookings=Count("listing", distinct=True),
    )
    listing_stats = Listing.objects.filter(landlord=user).aggregate(
        total=Count("pk"),
        active=Count("pk", filter=Q(is_active=True)),
    )
    total_views = ListingView.objects.filter(listing__landlord=user).count()
    avg_rating = Review.objects.filter(booking__listing__landlord=user).aggregate(avg=Round(Avg("rating"), 2))["avg"]

    return {
        "financials": {
            "total_earnings": booking_stats["total_earnings"],
            "completed_earnings": booking_stats["completed_earnings"],
            "currency": "EUR",
        },
        "bookings": {
            "total": booking_stats["total"],
            "pending": booking_stats["pending"],
            "confirmed": booking_stats["confirmed"],
            "checked_in": booking_stats["checked_in"],
            "completed": booking_stats["completed"],
            "cancelled": booking_stats["cancelled"],
            "rejected": booking_stats["rejected"],
        },
        "listings": {
            "total": listing_stats["total"],
            "active": listing_stats["active"],
            "with_bookings": booking_stats["with_bookings"],
            "total_views": total_views,
            "average_rating": round(float(avg_rating), 2) if avg_rating is not None else None,
        },
    }
