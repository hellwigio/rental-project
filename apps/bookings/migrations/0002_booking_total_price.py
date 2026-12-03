from decimal import Decimal

from django.db import migrations, models


def backfill_total_price(apps, schema_editor):
    Booking = apps.get_model("bookings", "Booking")
    db_alias = schema_editor.connection.alias
    bookings = list(Booking.objects.using(db_alias).select_related("listing"))
    for booking in bookings:
        nights = (booking.end_date - booking.start_date).days
        booking.total_price = Decimal(nights) * booking.listing.nightly_price
    if bookings:
        Booking.objects.using(db_alias).bulk_update(bookings, ["total_price"])


class Migration(migrations.Migration):

    dependencies = [
        ("bookings", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="booking",
            name="total_price",
            field=models.DecimalField(decimal_places=2, max_digits=12, null=True),
        ),
        migrations.RunPython(backfill_total_price, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="booking",
            name="total_price",
            field=models.DecimalField(decimal_places=2, max_digits=12),
        ),
        migrations.AddConstraint(
            model_name="booking",
            constraint=models.CheckConstraint(
                condition=models.Q(("total_price__gt", 0)),
                name="booking_positive_total_price",
            ),
        ),
    ]
