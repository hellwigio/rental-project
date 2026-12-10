from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import HttpResponseNotAllowed
from django.shortcuts import redirect
from django.urls import path, reverse
from django.utils import timezone

from apps.bookings.models import Booking

from .demo_data import DEMO_PASSWORD, seed_demo_data
from .models import Listing, ListingView, SearchEvent


@admin.register(Listing)
class ListingAdmin(admin.ModelAdmin):
    change_list_template = "admin/listings/listing/change_list.html"
    list_display = (
        "id",
        "title",
        "landlord",
        "city",
        "district",
        "housing_type",
        "rooms",
        "nightly_price",
        "is_active",
        "created_at",
    )
    list_filter = ("is_active", "housing_type", "city", "created_at")
    search_fields = ("title", "description", "city", "district", "landlord__email")
    list_select_related = ("landlord",)
    readonly_fields = ("created_at", "updated_at")
    actions = ("mark_active", "mark_inactive")

    # Регистрирует кастомный URL /admin/listings/listing/seed-demo/ для кнопок демо-данных.
    def get_urls(self):
        custom_urls = [
            path(
                "seed-demo/",
                self.admin_site.admin_view(self.seed_demo_view),
                name="listings_listing_seed_demo",
            ),
        ]
        return custom_urls + super().get_urls()

    # Обрабатывает POST-запрос кнопок Seed и Reset demo data только от суперюзера.
    def seed_demo_view(self, request):
        # Запрещает GET-запросы, чтобы нельзя было случайно сбросить базу переходом по ссылке.
        if request.method != "POST":
            return HttpResponseNotAllowed(["POST"])
        # Ограничивает наполнение и очистку демо-данных только суперпользователем.
        if not request.user.is_superuser:
            raise PermissionDenied
        reset = request.POST.get("reset") == "1"
        created = seed_demo_data(reset=reset)
        action = "Demo data reset and recreated" if reset else "Demo data seeded"
        self.message_user(
            request,
            (
                f"{action}: {created['users']} users, {created['listings']} listings, "
                f"{created['bookings']} bookings, {created['reviews']} reviews, "
                f"{created['views']} views, {created['searches']} searches "
                f"(demo password: {DEMO_PASSWORD})."
            ),
            level=messages.SUCCESS,
        )
        return redirect(reverse("admin:listings_listing_changelist"))

    # Массовое действие админки: публикует выбранные объявления.
    @admin.action(description="Publish selected listings")
    def mark_active(self, request, queryset):
        queryset.update(is_active=True)

    # Массово скрывает объявления под блокировкой и отклоняет их pending-заявки.
    @admin.action(description="Hide selected listings")
    def mark_inactive(self, request, queryset):
        with transaction.atomic():
            listing_ids = list(queryset.select_for_update().values_list("pk", flat=True))
            Listing.objects.filter(pk__in=listing_ids).update(is_active=False, updated_at=timezone.now())
            Booking.objects.filter(
                listing_id__in=listing_ids,
                status=Booking.Status.PENDING,
            ).update(status=Booking.Status.REJECTED, updated_at=timezone.now())


# Журнал поисковых запросов доступен в админке только для чтения.
@admin.register(SearchEvent)
class SearchEventAdmin(admin.ModelAdmin):
    list_display = ("id", "keyword", "user", "created_at")
    list_filter = ("created_at",)
    search_fields = ("keyword", "user__email")
    list_select_related = ("user",)
    readonly_fields = ("keyword", "user", "created_at")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


# Журнал просмотров объявлений доступен в админке только для чтения.
@admin.register(ListingView)
class ListingViewAdmin(admin.ModelAdmin):
    list_display = ("id", "listing", "user", "created_at")
    list_filter = ("created_at",)
    search_fields = ("listing__title", "user__email")
    list_select_related = ("listing", "user")
    readonly_fields = ("listing", "user", "created_at")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
