from django.db.models import Q
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from apps.listings.permissions import IsLandlord

from . import services
from .models import Booking
from .serializers import BookingSerializer, LandlordAnalyticsSerializer, StatusChange


@extend_schema_view(
    list=extend_schema(
        parameters=[
            OpenApiParameter(
                name="period",
                type=str,
                enum=["active", "completed"],
                description="Filter bookings by stay period.",
            )
        ],
        tags=["Bookings"],
    ),
    create=extend_schema(tags=["Bookings"]),
    retrieve=extend_schema(tags=["Bookings"]),
)
class Bookings(mixins.CreateModelMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    queryset = Booking.objects.none()
    serializer_class = BookingSerializer

    # Показывает только брони текущего пользователя (как арендатора или владельца) и фильтрует по period.
    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Booking.objects.none()
        user = self.request.user
        qs = Booking.objects.filter(Q(renter=user) | Q(listing__landlord=user)).order_by("-start_date", "-pk")
        period = self.request.query_params.get("period") if self.action == "list" else None
        if period == "completed":
            return qs.filter(end_date__lte=timezone.localdate(), status=Booking.Status.CHECKED_IN)
        if period == "active":
            return qs.filter(end_date__gt=timezone.localdate()).exclude(
                status__in=[Booking.Status.CANCELLED, Booking.Status.REJECTED]
            )
        if period:
            raise ValidationError({"period": "Choose active or completed."})
        return qs

    # Создает бронь через сервис reserve(), проверяя даты, лимиты и пересечения.
    def perform_create(self, serializer):
        serializer.instance = services.reserve(self.request.user, **serializer.validated_data)

    # Меняет статус брони (confirmed, rejected, cancelled, checked_in) через сервис change_status().
    @extend_schema(request=StatusChange, responses=BookingSerializer, tags=["Bookings"])
    @action(detail=True, methods=["patch"], url_path="status")
    def transition(self, request, pk=None):
        change = StatusChange(data=request.data)
        change.is_valid(raise_exception=True)
        booking = services.change_status(request.user, self.get_object(), change.validated_data["status"])
        return Response(self.get_serializer(booking).data)

    # Возвращает сводную аналитику арендодателя по выручке, броням, просмотрам и рейтингу.
    @extend_schema(responses=LandlordAnalyticsSerializer, tags=["Bookings"])
    @action(detail=False, methods=["get"], permission_classes=[IsLandlord])
    def analytics(self, request):
        data = services.landlord_analytics(request.user)
        return Response(LandlordAnalyticsSerializer(data).data)
