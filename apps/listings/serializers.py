from decimal import Decimal

from rest_framework import serializers

from .models import Listing


class ListingSerializer(serializers.ModelSerializer):
    is_active = serializers.BooleanField(default=True)
    nightly_price = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal("0.01"))
    rooms = serializers.IntegerField(min_value=1, max_value=32767)
    average_rating = serializers.SerializerMethodField()
    reviews_count = serializers.SerializerMethodField()
    views_count = serializers.SerializerMethodField()

    class Meta:
        model = Listing
        fields = [
            "id",
            "landlord",
            "title",
            "description",
            "city",
            "district",
            "nightly_price",
            "rooms",
            "housing_type",
            "is_active",
            "average_rating",
            "reviews_count",
            "views_count",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "landlord",
            "average_rating",
            "reviews_count",
            "views_count",
            "created_at",
            "updated_at",
        ]

    def get_average_rating(self, obj) -> float | None:
        value = getattr(obj, "average_rating", None)
        return round(float(value), 2) if value is not None else None

    def get_reviews_count(self, obj) -> int:
        return int(getattr(obj, "reviews_count", 0) or 0)

    def get_views_count(self, obj) -> int:
        return int(getattr(obj, "views_count", 0) or 0)


class PopularQuerySerializer(serializers.Serializer):
    keyword = serializers.CharField()
    count = serializers.IntegerField()
