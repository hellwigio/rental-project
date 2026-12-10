from django.db import transaction
from django.db.models import Avg, Count, F, FloatField, IntegerField, OuterRef, Q, Subquery, Value
from django.db.models.deletion import ProtectedError
from django.db.models.functions import Coalesce, Round
from django.utils import timezone
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import filters, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.bookings.models import Booking
from apps.reviews.models import Review

from . import repositories
from .filters import ListingFilter
from .models import Listing, ListingView, SearchEvent
from .permissions import IsListingOwnerOrReadOnly
from .serializers import ListingSerializer, PopularQuerySerializer


# Добавляет к queryset метрики (просмотры, отзывы, рейтинг) через Subquery без N+1.
def with_metrics(queryset):
    views_subquery = (
        ListingView.objects.filter(listing_id=OuterRef("pk"))
        .order_by()
        .values("listing_id")
        .annotate(total=Count("pk"))
        .values("total")[:1]
    )
    reviews_subquery = (
        Review.objects.filter(booking__listing_id=OuterRef("pk"))
        .order_by()
        .values("booking__listing_id")
        .annotate(total=Count("pk"))
        .values("total")[:1]
    )
    rating_subquery = (
        Review.objects.filter(booking__listing_id=OuterRef("pk"))
        .order_by()
        .values("booking__listing_id")
        .annotate(avg=Round(Avg("rating"), 2))
        .values("avg")[:1]
    )
    return queryset.annotate(
        views_count=Coalesce(Subquery(views_subquery, output_field=IntegerField()), Value(0)),
        reviews_count=Coalesce(Subquery(reviews_subquery, output_field=IntegerField()), Value(0)),
        average_rating=Subquery(rating_subquery, output_field=FloatField()),
    )


class CatalogOrdering(filters.OrderingFilter):
    field_map = {
        "nightly_price": "nightly_price",
        "created_at": "created_at",
        "views": "views_count",
        "reviews": "reviews_count",
        "rating": "average_rating",
    }

    # Сортирует каталог по полям и метрикам; объявления без рейтинга ставит в конец.
    def filter_queryset(self, request, queryset, view):
        ordering = self.get_ordering(request, queryset, view)
        if not ordering:
            return queryset
        expressions = []
        for term in ordering:
            descending = term.startswith("-")
            raw_name = term.lstrip("-")
            field_name = self.field_map.get(raw_name, raw_name)
            if field_name == "average_rating":
                expr = F(field_name).desc(nulls_last=True) if descending else F(field_name).asc(nulls_last=True)
                expressions.append(expr)
            else:
                expressions.append(f"-{field_name}" if descending else field_name)
        return queryset.order_by(*expressions)


@extend_schema_view(
    list=extend_schema(tags=["Listings"]),
    create=extend_schema(tags=["Listings"]),
    retrieve=extend_schema(tags=["Listings"]),
    update=extend_schema(tags=["Listings"]),
    partial_update=extend_schema(tags=["Listings"]),
    destroy=extend_schema(tags=["Listings"]),
)
class Listings(viewsets.ModelViewSet):
    queryset = Listing.objects.none()
    serializer_class = ListingSerializer
    permission_classes = [IsListingOwnerOrReadOnly]
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, CatalogOrdering]
    filterset_class = ListingFilter
    search_fields = ["title", "description"]
    ordering_fields = ["nightly_price", "created_at", "views", "reviews", "rating"]
    ordering = ["-created_at", "-pk"]

    # Фильтрует видимость: публично только активные объявления, владельцу видны скрытые.
    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Listing.objects.none()
        if self.action == "list":
            return with_metrics(Listing.objects.filter(is_active=True))
        if self.action == "mine":
            return with_metrics(Listing.objects.filter(landlord=self.request.user)).order_by("-pk")
        if self.request.user.is_authenticated:
            return with_metrics(Listing.objects.filter(Q(is_active=True) | Q(landlord=self.request.user)))
        return with_metrics(Listing.objects.filter(is_active=True))

    # Применяет фильтры, поиск и сортировку только для списка каталога (list).
    def filter_queryset(self, queryset):
        return super().filter_queryset(queryset) if self.action == "list" else queryset

    # Отдает каталог объявлений и сохраняет поисковый запрос в SearchEvent для аналитики.
    def list(self, request, *args, **kwargs):
        keyword = request.query_params.get("search", "").strip().casefold()
        if len(keyword) > 200:
            raise ValidationError({"search": "Maximum 200 characters."})
        response = super().list(request, *args, **kwargs)
        if keyword:
            SearchEvent.objects.create(keyword=keyword, user=request.user if request.user.is_authenticated else None)
        return response

    # Возвращает карточку объявления и записывает просмотр в ListingView.
    def retrieve(self, request, *args, **kwargs):
        listing = self.get_object()
        if listing.is_active:
            ListingView.objects.create(listing=listing, user=request.user if request.user.is_authenticated else None)
            listing.views_count = (listing.views_count or 0) + 1
        return Response(self.get_serializer(listing).data)

    # Привязывает создаваемое объявление к текущему авторизованному владельцу.
    def perform_create(self, serializer):
        serializer.save(landlord=self.request.user)

    # Обновляет объявление; при скрытии (is_active=False) автоматически отклоняет pending-заявки.
    @transaction.atomic
    def perform_update(self, serializer):
        locked = Listing.objects.select_for_update().get(pk=serializer.instance.pk)
        was_active = locked.is_active
        listing = serializer.save()
        if was_active and not listing.is_active:
            Booking.objects.filter(
                listing=listing,
                status=Booking.Status.PENDING,
            ).update(status=Booking.Status.REJECTED, updated_at=timezone.now())

    # Возвращает все объявления текущего владельца, включая скрытые черновики.
    @extend_schema(responses=ListingSerializer(many=True), tags=["Listings"])
    @action(detail=False, methods=["get"], permission_classes=[IsAuthenticated])
    def mine(self, request):
        page = self.paginate_queryset(self.get_queryset())
        return self.get_paginated_response(self.get_serializer(page, many=True).data)

    # Удаляет объявление или возвращает ошибку при наличии броней.
    def perform_destroy(self, instance):
        try:
            instance.delete()
        except ProtectedError as exc:
            raise ValidationError("This listing has bookings. Set is_active to false.") from exc

    # Возвращает топ-20 популярных поисковых запросов по убыванию частоты.
    @extend_schema(responses=PopularQuerySerializer(many=True), tags=["Listings"])
    @action(detail=False, methods=["get"])
    def popular(self, request):
        return Response(list(repositories.popular_queries()))
