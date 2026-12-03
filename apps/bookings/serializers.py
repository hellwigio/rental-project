from rest_framework import serializers

from .models import Booking


class BookingSerializer(serializers.ModelSerializer):
    class Meta:
        model = Booking
        fields = [
            "id",
            "listing",
            "renter",
            "start_date",
            "end_date",
            "total_price",
            "status",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "renter", "total_price", "status", "created_at", "updated_at"]


class StatusChange(serializers.Serializer):
    status = serializers.ChoiceField(choices=Booking.Status.choices)


class FinancialsAnalyticsSerializer(serializers.Serializer):
    total_earnings = serializers.DecimalField(max_digits=12, decimal_places=2)
    completed_earnings = serializers.DecimalField(max_digits=12, decimal_places=2)
    currency = serializers.CharField()


class BookingCountersSerializer(serializers.Serializer):
    total = serializers.IntegerField()
    pending = serializers.IntegerField()
    confirmed = serializers.IntegerField()
    checked_in = serializers.IntegerField()
    completed = serializers.IntegerField()
    cancelled = serializers.IntegerField()
    rejected = serializers.IntegerField()


class ListingAnalyticsSerializer(serializers.Serializer):
    total = serializers.IntegerField()
    active = serializers.IntegerField()
    with_bookings = serializers.IntegerField()
    total_views = serializers.IntegerField()
    average_rating = serializers.FloatField(allow_null=True)


class LandlordAnalyticsSerializer(serializers.Serializer):
    financials = FinancialsAnalyticsSerializer()
    bookings = BookingCountersSerializer()
    listings = ListingAnalyticsSerializer()
