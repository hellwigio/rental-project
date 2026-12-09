from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch

from django.contrib.auth.models import Group
from django.core.cache import cache
from django.db import close_old_connections, connection, connections
from django.test import TransactionTestCase
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.test import APIClient, APITestCase

from apps.bookings.models import Booking
from apps.bookings.services import change_status, reserve
from apps.listings.models import Listing
from apps.users.models import User


class RentalFlow(APITestCase):
    def setUp(self):
        cache.clear()

    def tearDown(self):
        cache.clear()

    def account(self, email):
        client = APIClient()
        credentials = {"email": email, "password": "Strong-demo-password-210!"}
        result = client.post("/api/users/register/", dict(credentials, name="Demo"), format="json")
        self.assertEqual(result.status_code, 201, result.data)
        login = client.post("/api/users/login/", credentials, format="json")
        self.assertEqual(login.status_code, 200, login.data)
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {login.data['access']}")
        client._refresh_token = login.data["refresh"]
        return client

    def test_public_catalog_booking_and_review(self):
        owner = self.account("owner@example.com")
        guest = self.account("guest@example.com")
        payload = {
            "title": "Central studio",
            "description": "Near the station",
            "city": "Berlin",
            "nightly_price": "80.00",
            "rooms": 1,
            "housing_type": "studio",
        }
        self.assertEqual(owner.get("/api/users/me/").data["groups"], ["renter"])
        self.assertEqual(owner.post("/api/listings/", payload, format="json").status_code, 403)
        self.assertEqual(owner.post("/api/users/landlord/").status_code, 204)
        self.assertEqual(sorted(owner.get("/api/users/me/").data["groups"]), ["landlord", "renter"])

        listing = owner.post("/api/listings/", payload, format="json")
        self.assertEqual(listing.status_code, 201, listing.data)
        detail = f"/api/listings/{listing.data['id']}/"
        self.assertEqual(guest.patch(detail, {"title": "Other"}, format="json").status_code, 403)
        detail_response = self.client.get(detail)
        self.assertEqual(detail_response.status_code, 200)
        self.assertEqual(detail_response.data["views_count"], 1)

        query = self.client.get("/api/listings/", {"search": "station", "city": "Berlin", "max_price": 100})
        self.assertEqual(query.data["count"], 1)
        self.assertEqual(self.client.get("/api/listings/popular/").data[0]["keyword"], "station")

        start = date(2030, 6, 1)
        end = start + timedelta(days=3)
        dates = {"listing": listing.data["id"], "start_date": start, "end_date": end}
        with patch("django.utils.timezone.localdate", return_value=start):
            response = guest.post("/api/bookings/", dates, format="json")
            self.assertEqual(response.status_code, 201, response.data)
            self.assertEqual(response.data["total_price"], "240.00")
            booking = response.data["id"]
            transition = f"/api/bookings/{booking}/status/"
            self.assertEqual(guest.post("/api/bookings/", dates, format="json").status_code, 400)
            self.assertEqual(guest.patch(transition, {"status": "confirmed"}, format="json").status_code, 403)
            self.assertEqual(owner.patch(transition, {"status": "confirmed"}, format="json").status_code, 200)
            self.assertEqual(owner.patch(transition, {"status": "checked_in"}, format="json").status_code, 200)
            review = {"booking": booking, "rating": 5, "comment": "Excellent stay."}
            self.assertEqual(guest.post("/api/reviews/", review, format="json").status_code, 400)

        with patch("django.utils.timezone.localdate", return_value=end):
            self.assertEqual(owner.post("/api/reviews/", review, format="json").status_code, 403)
            self.assertEqual(guest.post("/api/reviews/", review, format="json").status_code, 201)
            self.assertEqual(guest.post("/api/reviews/", review, format="json").status_code, 400)
            self.assertEqual(guest.get("/api/bookings/?period=completed").data["count"], 1)
            self.assertEqual(self.client.get(detail).data["average_rating"], 5.0)
            analytics = owner.get("/api/bookings/analytics/")
            self.assertEqual(analytics.status_code, 200)
            self.assertEqual(analytics.data["financials"]["completed_earnings"], "240.00")
            self.assertEqual(analytics.data["bookings"]["completed"], 1)
            self.assertEqual(analytics.data["listings"]["average_rating"], 5.0)

        self.assertEqual(owner.delete(detail).status_code, 400)
        self.assertEqual(owner.patch(detail, {"is_active": False}, format="json").status_code, 200)
        self.assertEqual(self.client.get(detail).status_code, 404)
        self.assertEqual(
            guest.post("/api/users/logout/", {"refresh": guest._refresh_token}, format="json").status_code,
            204,
        )


@skipUnless(connection.vendor == "mysql", "Requires MySQL row locks")
class ConcurrentBooking(TransactionTestCase):
    def test_only_one_overlapping_pending_booking_can_be_confirmed(self):
        owner = User.objects.create_user("owner@example.com", name="Owner")
        landlord_group, _ = Group.objects.get_or_create(name="landlord")
        owner.groups.add(landlord_group)
        guests = [User.objects.create_user(f"guest{i}@example.com", name="Guest") for i in range(2)]
        listing = Listing.objects.create(
            landlord=owner,
            title="Flat",
            city="Berlin",
            rooms=1,
            housing_type="apartment",
            nightly_price=100,
        )
        start = date.today() + timedelta(days=7)
        bookings = [reserve(guest, listing, start, start + timedelta(days=2)) for guest in guests]
        barrier = Barrier(2, timeout=10)

        def confirm(booking):
            close_old_connections()
            try:
                barrier.wait()
                change_status(owner, booking, Booking.Status.CONFIRMED)
                return True
            except ValidationError:
                return False
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(confirm, bookings)), [False, True])
        self.assertEqual(Booking.objects.filter(status=Booking.Status.CONFIRMED).count(), 1)
        self.assertEqual(Booking.objects.filter(status=Booking.Status.REJECTED).count(), 1)


class CancellationTests(APITestCase):
    def setUp(self):
        self.start = date(2030, 7, 1)
        self.owner = User.objects.create_user("owner@example.com", name="Owner")
        landlord_group, _ = Group.objects.get_or_create(name="landlord")
        self.owner.groups.add(landlord_group)
        self.guest = User.objects.create_user("guest@example.com", name="Guest")
        self.stranger = User.objects.create_user("stranger@example.com", name="Stranger")
        self.listing = Listing.objects.create(
            landlord=self.owner,
            title="Flat",
            city="Berlin",
            rooms=1,
            housing_type="apartment",
            nightly_price=100,
        )
        self.dates = {"listing": self.listing.pk, "start_date": self.start, "end_date": self.start + timedelta(days=3)}
        self.booking = Booking.objects.create(
            renter=self.guest,
            listing=self.listing,
            start_date=self.start,
            end_date=self.dates["end_date"],
            total_price=300,
            status=Booking.Status.CONFIRMED,
        )
        self.url = f"/api/bookings/{self.booking.pk}/status/"

    def cancel(self, user, days_before):
        self.client.force_authenticate(user)
        with patch("django.utils.timezone.localdate", return_value=self.start - timedelta(days=days_before)):
            return self.client.patch(self.url, {"status": "cancelled"}, format="json")

    def test_guest_can_cancel_two_days_before_and_dates_become_available(self):
        self.assertEqual(self.cancel(self.guest, 2).status_code, 200)
        self.booking.refresh_from_db()
        self.assertEqual(self.booking.status, Booking.Status.CANCELLED)
        with patch("django.utils.timezone.localdate", return_value=self.start - timedelta(days=2)):
            self.assertEqual(self.client.post("/api/bookings/", self.dates, format="json").status_code, 201)

    def test_guest_cannot_cancel_one_day_before(self):
        self.assertEqual(self.cancel(self.guest, 1).status_code, 400)
        self.booking.refresh_from_db()
        self.assertEqual(self.booking.status, Booking.Status.CONFIRMED)

    def test_owner_can_cancel_confirmed_before_arrival_only(self):
        self.assertEqual(self.cancel(self.owner, 0).status_code, 400)
        self.booking.refresh_from_db()
        self.assertEqual(self.booking.status, Booking.Status.CONFIRMED)

        self.assertEqual(self.cancel(self.owner, 1).status_code, 200)
        self.booking.refresh_from_db()
        self.assertEqual(self.booking.status, Booking.Status.CANCELLED)

        pending = Booking.objects.create(
            renter=self.guest,
            listing=self.listing,
            start_date=self.start + timedelta(days=10),
            end_date=self.start + timedelta(days=12),
            total_price=200,
            status=Booking.Status.PENDING,
        )
        self.client.force_authenticate(self.owner)
        with patch("django.utils.timezone.localdate", return_value=self.start):
            self.assertEqual(
                self.client.patch(
                    f"/api/bookings/{pending.pk}/status/",
                    {"status": "cancelled"},
                    format="json",
                ).status_code,
                400,
            )

        self.client.force_authenticate(self.stranger)
        with patch("django.utils.timezone.localdate", return_value=self.start):
            self.assertEqual(
                self.client.patch(
                    f"/api/bookings/{pending.pk}/status/",
                    {"status": "cancelled"},
                    format="json",
                ).status_code,
                404,
            )
            with self.assertRaises(PermissionDenied):
                change_status(self.stranger, pending, Booking.Status.CANCELLED)
