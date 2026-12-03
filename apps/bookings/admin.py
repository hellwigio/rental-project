from django.contrib import admin

from .models import Booking


@admin.register(Booking)
class BookingAdmin(admin.ModelAdmin):
    list_display = ("id", "listing", "renter", "start_date", "end_date", "total_price", "status", "created_at")
    list_filter = ("status", "start_date", "end_date", "created_at")
    search_fields = ("listing__title", "listing__city", "renter__email", "renter__name")
    readonly_fields = ("total_price", "created_at", "updated_at")
    list_select_related = ("listing", "renter")
