from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework.generics import ListCreateAPIView
from rest_framework.permissions import IsAuthenticatedOrReadOnly

from .models import Review
from .serializers import ReviewSerializer
from .services import leave_review


# Публичный список отзывов по активным объявлениям и публикация отзыва арендатором.
@extend_schema_view(
    get=extend_schema(tags=["Reviews"]),
    post=extend_schema(tags=["Reviews"]),
)
class Reviews(ListCreateAPIView):
    serializer_class = ReviewSerializer
    permission_classes = [IsAuthenticatedOrReadOnly]
    queryset = Review.objects.filter(booking__listing__is_active=True).order_by("-pk")
    filter_backends = [DjangoFilterBackend]
    filterset_fields = {"booking__listing": ["exact"]}

    # Создает отзыв через сервис leave_review(), проверяя завершенность брони и 30-дневное окно.
    def perform_create(self, serializer):
        serializer.instance = leave_review(self.request.user, **serializer.validated_data)
