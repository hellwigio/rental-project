from django.contrib import admin

from .models import Review


@admin.register(Review)
class ReviewAdmin(admin.ModelAdmin):
    list_display = ("id", "booking", "listing", "renter", "rating", "created_at")
    list_filter = ("rating", "created_at")
    search_fields = ("comment", "booking__listing__title", "booking__renter__email")
    readonly_fields = ("created_at",)
    list_select_related = ("booking", "booking__listing", "booking__renter")

    @admin.display(description="Listing", ordering="booking__listing")
    def listing(self, obj):
        return obj.booking.listing

    @admin.display(description="Renter", ordering="booking__renter")
    def renter(self, obj):
        return obj.booking.renter
