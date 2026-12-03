from django.contrib import admin

from .models import Listing, ListingView, SearchEvent


@admin.register(Listing)
class ListingAdmin(admin.ModelAdmin):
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

    @admin.action(description="Publish selected listings")
    def mark_active(self, request, queryset):
        queryset.update(is_active=True)

    @admin.action(description="Hide selected listings")
    def mark_inactive(self, request, queryset):
        queryset.update(is_active=False)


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
