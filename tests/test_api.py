from datetime import date, timedelta
from decimal import Decimal
from io import StringIO
from unittest.mock import patch

from django.contrib.auth.models import Group
from django.core.cache import cache
from django.core.management import call_command
from rest_framework.test import APIClient, APITestCase

from apps.bookings.models import Booking
from apps.listings.models import Listing, ListingView, SearchEvent
from apps.reviews.models import Review
from apps.users.models import User


def create_user(email, name="User", password="Strong-demo-password-210!", landlord=False):
    user = User.objects.create_user(email=email, password=password, name=name)
    if landlord:
        group, _ = Group.objects.get_or_create(name="landlord")
        user.groups.add(group)
    return user


class AuthAndProfileTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.password = "Strong-demo-password-210!"

    def tearDown(self):
        cache.clear()

    def test_register_validations_and_email_normalization(self):
        payload = {"name": "Alice", "email": "Alice@Example.COM", "password": self.password}
        res = self.client.post("/api/users/register/", payload, format="json")
        self.assertEqual(res.status_code, 201)
        self.assertEqual(res.data["email"], "alice@example.com")

        dup = self.client.post("/api/users/register/", payload, format="json")
        self.assertEqual(dup.status_code, 400)

        weak = self.client.post(
            "/api/users/register/",
            {"name": "Bob", "email": "bob@example.com", "password": "123"},
            format="json",
        )
        self.assertEqual(weak.status_code, 400)

    def test_login_sets_last_login_and_me_shows_roles(self):
        user = create_user("member@example.com", name="Member", password=self.password)
        self.assertIsNone(user.last_login)

        bad = self.client.post(
            "/api/users/login/",
            {"email": "member@example.com", "password": "wrong-password"},
            format="json",
        )
        self.assertEqual(bad.status_code, 401)

        self.assertEqual(self.client.get("/api/users/me/").status_code, 401)

        login = self.client.post(
            "/api/users/login/",
            {"email": "member@example.com", "password": self.password},
            format="json",
        )
        self.assertEqual(login.status_code, 200)
        self.assertIn("access", login.data)
        self.assertIn("refresh", login.data)

        user.refresh_from_db()
        self.assertIsNotNone(user.last_login)

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {login.data['access']}")
        me = self.client.get("/api/users/me/")
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.data["email"], "member@example.com")
        self.assertEqual(me.data["groups"], ["renter"])

        self.assertEqual(self.client.post("/api/users/landlord/").status_code, 204)
        self.assertEqual(self.client.post("/api/users/landlord/").status_code, 204)
        me_after = self.client.get("/api/users/me/")
        self.assertEqual(sorted(me_after.data["groups"]), ["landlord", "renter"])

    def test_refresh_rotation_and_logout_blacklisting(self):
        create_user("jwt@example.com", password=self.password)
        create_user("other@example.com", password=self.password)

        login_main = self.client.post(
            "/api/users/login/",
            {"email": "jwt@example.com", "password": self.password},
            format="json",
        )
        login_other = self.client.post(
            "/api/users/login/",
            {"email": "other@example.com", "password": self.password},
            format="json",
        )
        old_refresh = login_main.data["refresh"]

        refreshed = self.client.post("/api/users/token/refresh/", {"refresh": old_refresh}, format="json")
        self.assertEqual(refreshed.status_code, 200)
        new_refresh = refreshed.data["refresh"]
        self.assertNotEqual(new_refresh, old_refresh)

        reuse_old = self.client.post("/api/users/token/refresh/", {"refresh": old_refresh}, format="json")
        self.assertEqual(reuse_old.status_code, 401)

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {refreshed.data['access']}")
        foreign_logout = self.client.post(
            "/api/users/logout/",
            {"refresh": login_other.data["refresh"]},
            format="json",
        )
        self.assertEqual(foreign_logout.status_code, 403)

        bad_logout = self.client.post("/api/users/logout/", {"refresh": "not-a-token"}, format="json")
        self.assertEqual(bad_logout.status_code, 400)

        ok_logout = self.client.post("/api/users/logout/", {"refresh": new_refresh}, format="json")
        self.assertEqual(ok_logout.status_code, 204)

        reuse_logged_out = self.client.post("/api/users/token/refresh/", {"refresh": new_refresh}, format="json")
        self.assertEqual(reuse_logged_out.status_code, 401)

    def test_profile_update_and_password_change(self):
        user = create_user("profile@example.com", name="Old Name", password=self.password)
        login = self.client.post(
            "/api/users/login/",
            {"email": "profile@example.com", "password": self.password},
            format="json",
        )
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {login.data['access']}")

        updated = self.client.patch(
            "/api/users/me/",
            {"name": "New Name", "email": "hack@example.com"},
            format="json",
        )
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.data["name"], "New Name")
        self.assertEqual(updated.data["email"], "profile@example.com")

        self.assertEqual(self.client.patch("/api/users/me/", {"name": "   "}, format="json").status_code, 400)

        self.assertEqual(
            self.client.post(
                "/api/users/me/password/",
                {"old_password": "wrong-password", "new_password": "Even-Stronger-Password-999!"},
                format="json",
            ).status_code,
            400,
        )
        self.assertEqual(
            self.client.post(
                "/api/users/me/password/",
                {"old_password": self.password, "new_password": "123"},
                format="json",
            ).status_code,
            400,
        )
        changed = self.client.post(
            "/api/users/me/password/",
            {"old_password": self.password, "new_password": "Even-Stronger-Password-999!"},
            format="json",
        )
        self.assertEqual(changed.status_code, 204)

        self.assertEqual(
            self.client.post(
                "/api/users/token/refresh/",
                {"refresh": login.data["refresh"]},
                format="json",
            ).status_code,
            401,
        )
        self.assertEqual(
            self.client.post(
                "/api/users/login/",
                {"email": user.email, "password": self.password},
                format="json",
            ).status_code,
            401,
        )
        self.assertEqual(
            self.client.post(
                "/api/users/login/",
                {"email": user.email, "password": "Even-Stronger-Password-999!"},
                format="json",
            ).status_code,
            200,
        )

    def test_throttling_on_register_and_login(self):
        for i in range(5):
            res = self.client.post(
                "/api/users/register/",
                {"name": "Spam", "email": f"spam{i}@example.com", "password": self.password},
                format="json",
            )
            self.assertEqual(res.status_code, 201)
        throttled_register = self.client.post(
            "/api/users/register/",
            {"name": "Spam", "email": "spam5@example.com", "password": self.password},
            format="json",
        )
        self.assertEqual(throttled_register.status_code, 429)

        for _ in range(10):
            res = self.client.post(
                "/api/users/login/",
                {"email": "spam0@example.com", "password": "wrong-password"},
                format="json",
            )
            self.assertEqual(res.status_code, 401)
        throttled_login = self.client.post(
            "/api/users/login/",
            {"email": "spam0@example.com", "password": "wrong-password"},
            format="json",
        )
        self.assertEqual(throttled_login.status_code, 429)


class ListingCatalogTests(APITestCase):
    def setUp(self):
        self.landlord1 = create_user("l1@example.com", name="L1", landlord=True)
        self.landlord2 = create_user("l2@example.com", name="L2", landlord=True)
        self.renter = create_user("renter@example.com", name="Renter")

        self.berlin = Listing.objects.create(
            landlord=self.landlord1,
            title="Sunny Loft",
            description="Bright loft in Mitte",
            city="Berlin",
            district="Mitte",
            nightly_price=Decimal("120.00"),
            rooms=2,
            housing_type=Listing.HousingType.APARTMENT,
        )
        self.munich = Listing.objects.create(
            landlord=self.landlord1,
            title="Quiet Room",
            description="Cozy garden view",
            city="Munich",
            district="Schwabing",
            nightly_price=Decimal("60.00"),
            rooms=1,
            housing_type=Listing.HousingType.ROOM,
        )
        self.hamburg = Listing.objects.create(
            landlord=self.landlord2,
            title="Harbor House",
            description="Family house",
            city="Hamburg",
            district="Altona",
            nightly_price=Decimal("200.00"),
            rooms=4,
            housing_type=Listing.HousingType.HOUSE,
        )
        self.hidden = Listing.objects.create(
            landlord=self.landlord1,
            title="Hidden Studio",
            description="Not published",
            city="Berlin",
            district="Kreuzberg",
            nightly_price=Decimal("90.00"),
            rooms=1,
            housing_type=Listing.HousingType.STUDIO,
            is_active=False,
        )

    def test_permissions_and_visibility(self):
        self.assertEqual(self.client.get("/api/listings/").status_code, 200)
        self.assertEqual(self.client.get("/api/listings/popular/").status_code, 200)
        self.assertEqual(self.client.post("/api/listings/", {}, format="json").status_code, 401)
        self.assertEqual(self.client.get("/api/listings/mine/").status_code, 401)

        self.client.force_authenticate(self.renter)
        self.assertEqual(
            self.client.post(
                "/api/listings/",
                {
                    "title": "X",
                    "description": "Y",
                    "city": "Berlin",
                    "nightly_price": "50.00",
                    "rooms": 1,
                    "housing_type": "room",
                },
                format="json",
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.patch(f"/api/listings/{self.berlin.pk}/", {"title": "Hack"}, format="json").status_code,
            403,
        )
        self.assertEqual(self.client.delete(f"/api/listings/{self.berlin.pk}/").status_code, 403)
        self.assertEqual(self.client.get(f"/api/listings/{self.hidden.pk}/").status_code, 404)
        self.assertEqual(
            self.client.patch(f"/api/listings/{self.hidden.pk}/", {"is_active": True}, format="json").status_code,
            404,
        )

        self.client.force_authenticate(self.landlord2)
        self.assertEqual(
            self.client.patch(f"/api/listings/{self.berlin.pk}/", {"title": "Hack"}, format="json").status_code,
            403,
        )

        self.client.force_authenticate(self.landlord1)
        mine = self.client.get("/api/listings/mine/")
        self.assertEqual(mine.status_code, 200)
        self.assertEqual(
            [item["id"] for item in mine.data["results"]],
            [self.hidden.pk, self.munich.pk, self.berlin.pk],
        )

        hidden_detail = self.client.get(f"/api/listings/{self.hidden.pk}/")
        self.assertEqual(hidden_detail.status_code, 200)
        self.assertEqual(ListingView.objects.filter(listing=self.hidden).count(), 0)

        reactivate = self.client.patch(f"/api/listings/{self.hidden.pk}/", {"is_active": True}, format="json")
        self.assertEqual(reactivate.status_code, 200)
        self.assertTrue(reactivate.data["is_active"])

        self.assertEqual(self.client.delete(f"/api/listings/{self.munich.pk}/").status_code, 204)
        self.assertFalse(Listing.objects.filter(pk=self.munich.pk).exists())

    def test_filters_pagination_and_popular_queries(self):
        res = self.client.get(
            "/api/listings/",
            {
                "city": "berlin",
                "district": "mitte",
                "housing_type": "apartment",
                "min_price": 100,
                "max_price": 150,
                "min_rooms": 2,
                "max_rooms": 3,
                "search": "Loft",
            },
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["count"], 1)
        self.assertEqual(res.data["results"][0]["id"], self.berlin.pk)

        self.client.get("/api/listings/", {"search": "  Garden  "})
        self.client.get("/api/listings/", {"search": "garden"})
        popular = self.client.get("/api/listings/popular/")
        self.assertEqual(popular.status_code, 200)
        self.assertEqual(popular.data[0], {"keyword": "garden", "count": 2})
        self.assertEqual(popular.data[1], {"keyword": "loft", "count": 1})

        too_long = self.client.get("/api/listings/", {"search": "x" * 201})
        self.assertEqual(too_long.status_code, 400)

        paged = self.client.get("/api/listings/", {"page": 2, "page_size": 2})
        self.assertEqual(paged.status_code, 200)
        self.assertEqual(paged.data["count"], 3)
        self.assertEqual(len(paged.data["results"]), 1)

        capped = self.client.get("/api/listings/", {"page_size": 500})
        self.assertEqual(capped.status_code, 200)
        self.assertEqual(len(capped.data["results"]), 3)

    def test_metrics_and_ordering_with_views_and_reviews(self):
        for _ in range(3):
            ListingView.objects.create(listing=self.berlin, user=self.renter)
        ListingView.objects.create(listing=self.munich, user=self.renter)

        b1 = Booking.objects.create(
            listing=self.berlin,
            renter=self.renter,
            start_date=date(2030, 1, 1),
            end_date=date(2030, 1, 3),
            total_price=Decimal("240.00"),
            status=Booking.Status.CHECKED_IN,
        )
        b2 = Booking.objects.create(
            listing=self.berlin,
            renter=self.renter,
            start_date=date(2030, 2, 1),
            end_date=date(2030, 2, 3),
            total_price=Decimal("240.00"),
            status=Booking.Status.CHECKED_IN,
        )
        b3 = Booking.objects.create(
            listing=self.munich,
            renter=self.renter,
            start_date=date(2030, 3, 1),
            end_date=date(2030, 3, 3),
            total_price=Decimal("120.00"),
            status=Booking.Status.CHECKED_IN,
        )
        Review.objects.create(booking=b1, rating=4, comment="Good")
        Review.objects.create(booking=b2, rating=5, comment="Great")
        Review.objects.create(booking=b3, rating=3, comment="Okay")

        # Multiple views must not distort average_rating or reviews_count
        berlin_detail = self.client.get(f"/api/listings/{self.berlin.pk}/")
        self.assertEqual(berlin_detail.data["views_count"], 4)
        self.assertEqual(berlin_detail.data["reviews_count"], 2)
        self.assertEqual(berlin_detail.data["average_rating"], 4.5)

        by_price_asc = self.client.get("/api/listings/", {"ordering": "nightly_price"})
        self.assertEqual(
            [item["id"] for item in by_price_asc.data["results"]],
            [self.munich.pk, self.berlin.pk, self.hamburg.pk],
        )

        by_views_desc = self.client.get("/api/listings/", {"ordering": "-views"})
        self.assertEqual(
            [item["id"] for item in by_views_desc.data["results"]],
            [self.berlin.pk, self.munich.pk, self.hamburg.pk],
        )

        by_reviews_desc = self.client.get("/api/listings/", {"ordering": "-reviews"})
        self.assertEqual(
            [item["id"] for item in by_reviews_desc.data["results"]],
            [self.berlin.pk, self.munich.pk, self.hamburg.pk],
        )

        by_rating_desc = self.client.get("/api/listings/", {"ordering": "-rating"})
        self.assertEqual(
            [item["id"] for item in by_rating_desc.data["results"]],
            [self.berlin.pk, self.munich.pk, self.hamburg.pk],
        )

        by_rating_asc = self.client.get("/api/listings/", {"ordering": "rating"})
        self.assertEqual(
            [item["id"] for item in by_rating_asc.data["results"]],
            [self.munich.pk, self.berlin.pk, self.hamburg.pk],
        )

    def test_description_max_length_and_hiding_auto_rejects_pending(self):
        self.client.force_authenticate(self.landlord1)
        too_long = self.client.post(
            "/api/listings/",
            {
                "title": "Long",
                "description": "x" * 5001,
                "city": "Berlin",
                "nightly_price": "100.00",
                "rooms": 1,
                "housing_type": "studio",
            },
            format="json",
        )
        self.assertEqual(too_long.status_code, 400)

        pending = Booking.objects.create(
            listing=self.berlin,
            renter=self.renter,
            start_date=date(2030, 5, 1),
            end_date=date(2030, 5, 4),
            total_price=Decimal("360.00"),
            status=Booking.Status.PENDING,
        )
        confirmed = Booking.objects.create(
            listing=self.berlin,
            renter=self.renter,
            start_date=date(2030, 6, 1),
            end_date=date(2030, 6, 4),
            total_price=Decimal("360.00"),
            status=Booking.Status.CONFIRMED,
        )
        hidden_res = self.client.patch(f"/api/listings/{self.berlin.pk}/", {"is_active": False}, format="json")
        self.assertEqual(hidden_res.status_code, 200)
        pending.refresh_from_db()
        confirmed.refresh_from_db()
        self.assertEqual(pending.status, Booking.Status.REJECTED)
        self.assertEqual(confirmed.status, Booking.Status.CONFIRMED)

        hidden_pending = Booking.objects.create(
            listing=self.hidden,
            renter=self.renter,
            start_date=date(2030, 7, 1),
            end_date=date(2030, 7, 3),
            total_price=Decimal("180.00"),
            status=Booking.Status.PENDING,
        )
        self.assertEqual(
            self.client.patch(
                f"/api/bookings/{hidden_pending.pk}/status/",
                {"status": "confirmed"},
                format="json",
            ).status_code,
            400,
        )

        # Admin bulk hide action also auto-rejects pending bookings
        pending_munich = Booking.objects.create(
            listing=self.munich,
            renter=self.renter,
            start_date=date(2030, 8, 1),
            end_date=date(2030, 8, 3),
            total_price=Decimal("120.00"),
            status=Booking.Status.PENDING,
        )
        superuser = User.objects.create_superuser(
            "ladmin@example.com",
            name="Admin",
            password="Strong-demo-password-210!",
        )
        admin_client = APIClient()
        admin_client.force_login(superuser)
        admin_client.post(
            "/admin/listings/listing/",
            {"action": "mark_inactive", "_selected_action": [str(self.munich.pk)]},
        )
        self.munich.refresh_from_db()
        pending_munich.refresh_from_db()
        self.assertFalse(self.munich.is_active)
        self.assertEqual(pending_munich.status, Booking.Status.REJECTED)


class BookingAndAnalyticsTests(APITestCase):
    def setUp(self):
        self.landlord1 = create_user("host1@example.com", name="Host1", landlord=True)
        self.landlord2 = create_user("host2@example.com", name="Host2", landlord=True)
        self.renter = create_user("guest@example.com", name="Guest")
        self.listing1 = Listing.objects.create(
            landlord=self.landlord1,
            title="Host1 Flat",
            description="Desc",
            city="Berlin",
            nightly_price=Decimal("100.00"),
            rooms=2,
            housing_type=Listing.HousingType.APARTMENT,
        )
        self.listing1_idle = Listing.objects.create(
            landlord=self.landlord1,
            title="Host1 Hidden",
            description="Hidden",
            city="Berlin",
            nightly_price=Decimal("150.00"),
            rooms=1,
            housing_type=Listing.HousingType.STUDIO,
            is_active=False,
        )
        self.listing2 = Listing.objects.create(
            landlord=self.landlord2,
            title="Host2 Flat",
            description="Desc",
            city="Hamburg",
            nightly_price=Decimal("200.00"),
            rooms=3,
            housing_type=Listing.HousingType.HOUSE,
        )

    def test_booking_pricing_immutability_and_boundary_dates(self):
        today = date(2030, 5, 10)
        with patch("django.utils.timezone.localdate", return_value=today):
            self.client.force_authenticate(self.landlord1)
            self.assertEqual(
                self.client.post(
                    "/api/bookings/",
                    {"listing": self.listing1.pk, "start_date": "2030-05-10", "end_date": "2030-05-12"},
                    format="json",
                ).status_code,
                403,
            )

            self.client.force_authenticate(self.renter)
            self.assertEqual(
                self.client.post(
                    "/api/bookings/",
                    {"listing": self.listing1.pk, "start_date": "2030-05-09", "end_date": "2030-05-11"},
                    format="json",
                ).status_code,
                400,
            )
            self.assertEqual(
                self.client.post(
                    "/api/bookings/",
                    {"listing": self.listing1.pk, "start_date": "2030-05-12", "end_date": "2030-05-12"},
                    format="json",
                ).status_code,
                400,
            )
            self.assertEqual(
                self.client.post(
                    "/api/bookings/",
                    {"listing": self.listing1_idle.pk, "start_date": "2030-05-10", "end_date": "2030-05-12"},
                    format="json",
                ).status_code,
                404,
            )

            first = self.client.post(
                "/api/bookings/",
                {"listing": self.listing1.pk, "start_date": "2030-05-10", "end_date": "2030-05-13"},
                format="json",
            )
            self.assertEqual(first.status_code, 201)
            self.assertEqual(first.data["total_price"], "300.00")

            # Price change must not mutate existing booking total_price
            self.listing1.nightly_price = Decimal("250.00")
            self.listing1.save()
            self.assertEqual(self.client.get(f"/api/bookings/{first.data['id']}/").data["total_price"], "300.00")

            # Checkout day == next checkin day is allowed
            adjacent = self.client.post(
                "/api/bookings/",
                {"listing": self.listing1.pk, "start_date": "2030-05-13", "end_date": "2030-05-15"},
                format="json",
            )
            self.assertEqual(adjacent.status_code, 201)
            self.assertEqual(adjacent.data["total_price"], "500.00")

            # Rejecting adjacent booking frees those dates
            self.client.force_authenticate(self.landlord1)
            self.assertEqual(
                self.client.patch(
                    f"/api/bookings/{adjacent.data['id']}/status/",
                    {"status": "rejected"},
                    format="json",
                ).status_code,
                200,
            )
            self.client.force_authenticate(self.renter)
            rebooked = self.client.post(
                "/api/bookings/",
                {"listing": self.listing1.pk, "start_date": "2030-05-13", "end_date": "2030-05-15"},
                format="json",
            )
            self.assertEqual(rebooked.status_code, 201)

    def test_check_in_window_periods_and_analytics_isolation(self):
        today = date(2030, 8, 10)
        b_completed = Booking.objects.create(
            listing=self.listing1,
            renter=self.renter,
            start_date=date(2030, 8, 1),
            end_date=date(2030, 8, 5),
            total_price=Decimal("400.00"),
            status=Booking.Status.CHECKED_IN,
        )
        Review.objects.create(booking=b_completed, rating=4, comment="Nice")

        b_checked_in = Booking.objects.create(
            listing=self.listing1,
            renter=self.renter,
            start_date=date(2030, 8, 10),
            end_date=date(2030, 8, 12),
            total_price=Decimal("200.00"),
            status=Booking.Status.CONFIRMED,
        )
        Booking.objects.create(
            listing=self.listing1,
            renter=self.renter,
            start_date=date(2030, 8, 20),
            end_date=date(2030, 8, 22),
            total_price=Decimal("200.00"),
            status=Booking.Status.PENDING,
        )
        Booking.objects.create(
            listing=self.listing1,
            renter=self.renter,
            start_date=date(2030, 8, 25),
            end_date=date(2030, 8, 27),
            total_price=Decimal("200.00"),
            status=Booking.Status.CANCELLED,
        )
        Booking.objects.create(
            listing=self.listing1,
            renter=self.renter,
            start_date=date(2030, 8, 28),
            end_date=date(2030, 8, 30),
            total_price=Decimal("200.00"),
            status=Booking.Status.REJECTED,
        )
        # Other landlord's booking & view must not leak into host1 analytics
        Booking.objects.create(
            listing=self.listing2,
            renter=self.renter,
            start_date=date(2030, 8, 10),
            end_date=date(2030, 8, 13),
            total_price=Decimal("600.00"),
            status=Booking.Status.CONFIRMED,
        )
        ListingView.objects.create(listing=self.listing1, user=self.renter)
        ListingView.objects.create(listing=self.listing1, user=self.renter)
        ListingView.objects.create(listing=self.listing2, user=self.renter)

        self.client.force_authenticate(self.landlord1)
        with patch("django.utils.timezone.localdate", return_value=date(2030, 8, 9)):
            self.assertEqual(
                self.client.patch(
                    f"/api/bookings/{b_checked_in.pk}/status/",
                    {"status": "checked_in"},
                    format="json",
                ).status_code,
                400,
            )
        with patch("django.utils.timezone.localdate", return_value=date(2030, 8, 12)):
            self.assertEqual(
                self.client.patch(
                    f"/api/bookings/{b_checked_in.pk}/status/",
                    {"status": "checked_in"},
                    format="json",
                ).status_code,
                400,
            )
        with patch("django.utils.timezone.localdate", return_value=today):
            self.assertEqual(
                self.client.patch(
                    f"/api/bookings/{b_checked_in.pk}/status/",
                    {"status": "checked_in"},
                    format="json",
                ).status_code,
                200,
            )
            active = self.client.get("/api/bookings/?period=active")
            self.assertEqual(active.data["count"], 2)
            completed = self.client.get("/api/bookings/?period=completed")
            self.assertEqual(completed.data["count"], 1)
            self.assertEqual(self.client.get("/api/bookings/?period=invalid").status_code, 400)

            analytics = self.client.get("/api/bookings/analytics/")
            self.assertEqual(analytics.status_code, 200)
            self.assertEqual(
                analytics.data,
                {
                    "financials": {
                        "total_earnings": "600.00",
                        "completed_earnings": "400.00",
                        "currency": "EUR",
                    },
                    "bookings": {
                        "total": 5,
                        "pending": 1,
                        "confirmed": 0,
                        "checked_in": 1,
                        "completed": 1,
                        "cancelled": 1,
                        "rejected": 1,
                    },
                    "listings": {
                        "total": 2,
                        "active": 1,
                        "with_bookings": 1,
                        "total_views": 2,
                        "average_rating": 4.0,
                    },
                },
            )

        self.client.force_authenticate(self.renter)
        self.assertEqual(self.client.get("/api/bookings/analytics/").status_code, 403)

    def test_pending_bookings_allow_multiple_guests_and_auto_reject_on_confirm(self):
        renter2 = create_user("guest2@example.com", name="Guest2")
        today = date(2030, 5, 1)
        payload = {"listing": self.listing1.pk, "start_date": "2030-05-10", "end_date": "2030-05-13"}
        with patch("django.utils.timezone.localdate", return_value=today):
            self.client.force_authenticate(self.renter)
            first = self.client.post("/api/bookings/", payload, format="json")
            self.assertEqual(first.status_code, 201)

            # Same guest cannot stack overlapping pending requests
            dup = self.client.post("/api/bookings/", payload, format="json")
            self.assertEqual(dup.status_code, 400)

            # Second guest can still apply for overlapping dates
            self.client.force_authenticate(renter2)
            second = self.client.post(
                "/api/bookings/",
                {"listing": self.listing1.pk, "start_date": "2030-05-11", "end_date": "2030-05-14"},
                format="json",
            )
            self.assertEqual(second.status_code, 201)

            # Confirming first auto-rejects competing pending booking
            self.client.force_authenticate(self.landlord1)
            confirmed = self.client.patch(
                f"/api/bookings/{first.data['id']}/status/",
                {"status": "confirmed"},
                format="json",
            )
            self.assertEqual(confirmed.status_code, 200)
            self.assertEqual(Booking.objects.get(pk=second.data["id"]).status, Booking.Status.REJECTED)

    def test_stay_duration_advance_limits_and_confirmation_after_arrival(self):
        today = date(2030, 5, 1)
        self.client.force_authenticate(self.renter)
        with patch("django.utils.timezone.localdate", return_value=today):
            # 31 nights rejected, 30 nights accepted
            self.assertEqual(
                self.client.post(
                    "/api/bookings/",
                    {"listing": self.listing1.pk, "start_date": today, "end_date": today + timedelta(days=31)},
                    format="json",
                ).status_code,
                400,
            )
            ok_30 = self.client.post(
                "/api/bookings/",
                {"listing": self.listing1.pk, "start_date": today, "end_date": today + timedelta(days=30)},
                format="json",
            )
            self.assertEqual(ok_30.status_code, 201)

            # Extending > 365 days ahead rejected, boundary 365 accepted
            self.assertEqual(
                self.client.post(
                    "/api/bookings/",
                    {
                        "listing": self.listing1.pk,
                        "start_date": today + timedelta(days=360),
                        "end_date": today + timedelta(days=366),
                    },
                    format="json",
                ).status_code,
                400,
            )
            ok_365 = self.client.post(
                "/api/bookings/",
                {
                    "listing": self.listing1.pk,
                    "start_date": today + timedelta(days=360),
                    "end_date": today + timedelta(days=365),
                },
                format="json",
            )
            self.assertEqual(ok_365.status_code, 201)

        # Cannot confirm pending booking after start_date, but can reject it
        self.client.force_authenticate(self.landlord1)
        with patch("django.utils.timezone.localdate", return_value=today + timedelta(days=1)):
            self.assertEqual(
                self.client.patch(
                    f"/api/bookings/{ok_30.data['id']}/status/",
                    {"status": "confirmed"},
                    format="json",
                ).status_code,
                400,
            )
            self.assertEqual(
                self.client.patch(
                    f"/api/bookings/{ok_30.data['id']}/status/",
                    {"status": "rejected"},
                    format="json",
                ).status_code,
                200,
            )


class ReviewTests(APITestCase):
    def test_review_filtering_hiding_and_rating_bounds(self):
        host = create_user("rhost@example.com", landlord=True)
        guest = create_user("rguest@example.com")
        listing1 = Listing.objects.create(
            landlord=host,
            title="L1",
            description="D1",
            city="Berlin",
            nightly_price=Decimal("80.00"),
            rooms=1,
            housing_type=Listing.HousingType.STUDIO,
        )
        listing2 = Listing.objects.create(
            landlord=host,
            title="L2",
            description="D2",
            city="Berlin",
            nightly_price=Decimal("90.00"),
            rooms=1,
            housing_type=Listing.HousingType.STUDIO,
        )
        b1 = Booking.objects.create(
            listing=listing1,
            renter=guest,
            start_date=date(2030, 1, 1),
            end_date=date(2030, 1, 3),
            total_price=Decimal("160.00"),
            status=Booking.Status.CHECKED_IN,
        )
        b2 = Booking.objects.create(
            listing=listing2,
            renter=guest,
            start_date=date(2030, 2, 1),
            end_date=date(2030, 2, 3),
            total_price=Decimal("180.00"),
            status=Booking.Status.CHECKED_IN,
        )
        Review.objects.create(booking=b1, rating=5, comment="One")

        self.client.force_authenticate(guest)
        with patch("django.utils.timezone.localdate", return_value=date(2030, 2, 4)):
            self.assertEqual(
                self.client.post("/api/reviews/", {"booking": b2.pk, "rating": 0}, format="json").status_code,
                400,
            )
            self.assertEqual(
                self.client.post("/api/reviews/", {"booking": b2.pk, "rating": 6}, format="json").status_code,
                400,
            )
            self.assertEqual(
                self.client.post("/api/reviews/", {"booking": b2.pk, "rating": 4}, format="json").status_code,
                201,
            )

        filtered = self.client.get("/api/reviews/", {"booking__listing": listing1.pk})
        self.assertEqual(filtered.status_code, 200)
        self.assertEqual(filtered.data["count"], 1)

        listing1.is_active = False
        listing1.save(update_fields=["is_active"])
        after_hide = self.client.get("/api/reviews/")
        self.assertEqual(after_hide.data["count"], 1)

    def test_review_comment_max_length_and_30_day_window(self):
        host = create_user("rhost2@example.com", landlord=True)
        guest = create_user("rguest2@example.com")
        listing = Listing.objects.create(
            landlord=host,
            title="Window Flat",
            description="Desc",
            city="Berlin",
            nightly_price=Decimal("80.00"),
            rooms=1,
            housing_type=Listing.HousingType.STUDIO,
        )
        end = date(2030, 3, 5)
        b_ok = Booking.objects.create(
            listing=listing,
            renter=guest,
            start_date=date(2030, 3, 1),
            end_date=end,
            total_price=Decimal("320.00"),
            status=Booking.Status.CHECKED_IN,
        )
        b_expired = Booking.objects.create(
            listing=listing,
            renter=guest,
            start_date=date(2030, 1, 1),
            end_date=date(2030, 1, 5),
            total_price=Decimal("320.00"),
            status=Booking.Status.CHECKED_IN,
        )

        self.client.force_authenticate(guest)
        with patch("django.utils.timezone.localdate", return_value=end + timedelta(days=30)):
            too_long = self.client.post(
                "/api/reviews/",
                {"booking": b_ok.pk, "rating": 5, "comment": "x" * 2001},
                format="json",
            )
            self.assertEqual(too_long.status_code, 400)
            self.assertEqual(
                self.client.post(
                    "/api/reviews/",
                    {"booking": b_ok.pk, "rating": 5, "comment": "On day 30"},
                    format="json",
                ).status_code,
                201,
            )

        with patch("django.utils.timezone.localdate", return_value=date(2030, 1, 5) + timedelta(days=31)):
            self.assertEqual(
                self.client.post(
                    "/api/reviews/",
                    {"booking": b_expired.pk, "rating": 4, "comment": "Too late"},
                    format="json",
                ).status_code,
                400,
            )


class DocsAndAdminTests(APITestCase):
    def test_openapi_endpoints_and_schema_validation(self):
        self.assertEqual(self.client.get("/api/schema/").status_code, 200)
        self.assertEqual(self.client.get("/api/docs/").status_code, 200)
        redoc_res = self.client.get("/api/redoc/")
        self.assertEqual(redoc_res.status_code, 200)
        self.assertIn(b"redoc@2/bundles/redoc.standalone.js", redoc_res.content)
        output = StringIO()
        call_command("spectacular", "--validate", "--fail-on-warn", stdout=output)
        self.assertIn("Rental Project API", output.getvalue())

    def test_admin_pages_and_actions(self):
        anon_res = self.client.get("/admin/")
        self.assertEqual(anon_res.status_code, 302)
        self.assertIn("/admin/login/", anon_res["Location"])
        self.assertEqual(self.client.get("/admin/login/").status_code, 200)

        superuser = User.objects.create_superuser(
            "admin@example.com",
            name="Admin",
            password="Strong-demo-password-210!",
        )
        listing = Listing.objects.create(
            landlord=superuser,
            title="Admin Flat",
            description="Desc",
            city="Berlin",
            nightly_price=Decimal("100.00"),
            rooms=1,
            housing_type=Listing.HousingType.APARTMENT,
        )
        booking = Booking.objects.create(
            listing=listing,
            renter=create_user("adminguest@example.com"),
            start_date=date(2030, 1, 1),
            end_date=date(2030, 1, 3),
            total_price=Decimal("200.00"),
            status=Booking.Status.CHECKED_IN,
        )
        Review.objects.create(booking=booking, rating=5, comment="Nice")

        client = APIClient()
        client.force_login(superuser)
        for url in (
            "/admin/",
            "/admin/users/user/",
            "/admin/listings/listing/",
            "/admin/listings/searchevent/",
            "/admin/listings/listingview/",
            "/admin/bookings/booking/",
            "/admin/reviews/review/",
        ):
            res = client.get(url)
            self.assertEqual(res.status_code, 200, url)

        client.post(
            "/admin/listings/listing/",
            {"action": "mark_inactive", "_selected_action": [str(listing.pk)]},
        )
        listing.refresh_from_db()
        self.assertFalse(listing.is_active)

        client.post(
            "/admin/listings/listing/",
            {"action": "mark_active", "_selected_action": [str(listing.pk)]},
        )
        listing.refresh_from_db()
        self.assertTrue(listing.is_active)


class SeedDemoTests(APITestCase):
    def test_seed_demo_command_is_idempotent_and_reset_preserves_real_users(self):
        real_admin = User.objects.create_superuser(
            "real-admin@example.com",
            name="Real Admin",
            password="Strong-demo-password-210!",
        )

        call_command("seed_demo", stdout=StringIO())
        self.assertEqual(User.objects.filter(email__endswith="@demo.rental-project.de").count(), 4)
        self.assertEqual(Listing.objects.count(), 14)
        self.assertEqual(Listing.objects.filter(is_active=True).count(), 12)
        self.assertEqual(Listing.objects.filter(is_active=False).count(), 2)
        self.assertEqual(Booking.objects.count(), 15)
        self.assertEqual(Review.objects.count(), 6)
        self.assertGreater(ListingView.objects.count(), 0)
        self.assertGreater(SearchEvent.objects.count(), 0)

        catalog = self.client.get("/api/listings/")
        self.assertEqual(catalog.status_code, 200)
        self.assertEqual(catalog.data["count"], 12)

        popular = self.client.get("/api/listings/popular/")
        self.assertEqual(popular.status_code, 200)
        self.assertEqual(popular.data[0]["keyword"], "berlin")

        anna = User.objects.get(email="anna.host@demo.rental-project.de")
        self.client.force_authenticate(anna)
        analytics = self.client.get("/api/bookings/analytics/")
        self.assertEqual(analytics.status_code, 200)
        self.assertEqual(analytics.data["bookings"]["total"], 8)
        self.assertEqual(analytics.data["bookings"]["completed"], 4)
        self.assertGreater(Decimal(analytics.data["financials"]["total_earnings"]), Decimal("0.00"))
        self.client.force_authenticate(None)

        lisa = User.objects.get(email="lisa.guest@demo.rental-project.de")
        self.client.force_authenticate(lisa)
        completed_list = self.client.get("/api/bookings/?period=completed")
        self.assertEqual(completed_list.status_code, 200)
        latest_completed_id = completed_list.data["results"][0]["id"]
        review_resp = self.client.post(
            "/api/reviews/",
            {"booking": latest_completed_id, "rating": 5, "comment": "Great stay!"},
            format="json",
        )
        self.assertEqual(review_resp.status_code, 201)
        self.client.force_authenticate(None)

        # Second invocation must not create duplicates
        call_command("seed_demo", stdout=StringIO())
        self.assertEqual(User.objects.filter(email__endswith="@demo.rental-project.de").count(), 4)
        self.assertEqual(Listing.objects.count(), 14)
        self.assertEqual(Booking.objects.count(), 15)
        self.assertEqual(Review.objects.count(), 7)

        # Reset recreates demo records without touching real users
        call_command("seed_demo", "--reset", stdout=StringIO())
        self.assertTrue(User.objects.filter(pk=real_admin.pk).exists())
        self.assertEqual(Listing.objects.count(), 14)
        self.assertEqual(Booking.objects.count(), 15)
        self.assertEqual(Review.objects.count(), 6)

    def test_admin_seed_demo_endpoint_permissions_and_flow(self):
        staff = User.objects.create_user(
            "staff@example.com",
            name="Staff",
            password="Strong-demo-password-210!",
            is_staff=True,
        )
        superuser = User.objects.create_superuser(
            "super@example.com",
            name="Super",
            password="Strong-demo-password-210!",
        )

        staff_client = APIClient()
        staff_client.force_login(staff)
        self.assertEqual(staff_client.post("/admin/listings/listing/seed-demo/").status_code, 403)

        admin_client = APIClient()
        admin_client.force_login(superuser)
        self.assertEqual(admin_client.get("/admin/listings/listing/seed-demo/").status_code, 405)

        changelist = admin_client.get("/admin/listings/listing/")
        self.assertEqual(changelist.status_code, 200)
        self.assertIn(b"seed-demo/", changelist.content)

        seeded = admin_client.post("/admin/listings/listing/seed-demo/")
        self.assertEqual(seeded.status_code, 302)
        self.assertEqual(Listing.objects.count(), 14)
        self.assertEqual(Booking.objects.count(), 15)

        reset = admin_client.post("/admin/listings/listing/seed-demo/", {"reset": "1"})
        self.assertEqual(reset.status_code, 302)
        self.assertTrue(User.objects.filter(pk=superuser.pk).exists())
        self.assertEqual(Listing.objects.count(), 14)
        self.assertEqual(Booking.objects.count(), 15)


class ErrorFormatTests(APITestCase):
    def test_unified_error_response_format(self):
        unauth = self.client.get("/api/users/me/")
        self.assertEqual(unauth.status_code, 401)
        self.assertEqual(set(unauth.data.keys()), {"status_code", "detail"})
        self.assertEqual(unauth.data["status_code"], 401)
        self.assertIsInstance(unauth.data["detail"], str)

        invalid_token = self.client.get("/api/users/me/", HTTP_AUTHORIZATION="Bearer not-a-valid-token")
        self.assertEqual(invalid_token.status_code, 401)
        self.assertEqual(set(invalid_token.data.keys()), {"status_code", "detail"})
        self.assertEqual(invalid_token.data["status_code"], 401)
        self.assertIsInstance(invalid_token.data["detail"], str)

        host = create_user("errhost@example.com", landlord=True)
        guest = create_user("errguest@example.com")
        listing = Listing.objects.create(
            landlord=host,
            title="Error Format Flat",
            description="Desc",
            city="Berlin",
            nightly_price=Decimal("90.00"),
            rooms=1,
            housing_type=Listing.HousingType.STUDIO,
        )

        self.client.force_authenticate(guest)
        forbidden = self.client.post("/api/listings/", {}, format="json")
        self.assertEqual(forbidden.status_code, 403)
        self.assertEqual(set(forbidden.data.keys()), {"status_code", "detail"})
        self.assertEqual(forbidden.data["status_code"], 403)

        booking_err = self.client.post(
            "/api/bookings/",
            {
                "listing": listing.pk,
                "start_date": "2020-01-01",
                "end_date": "2020-01-03",
            },
            format="json",
        )
        self.assertEqual(booking_err.status_code, 400)
        self.assertEqual(set(booking_err.data.keys()), {"status_code", "detail"})
        self.assertEqual(booking_err.data["status_code"], 400)
        self.assertIn("future or current arrival", booking_err.data["detail"])
        self.client.force_authenticate(None)

        field_err = self.client.post(
            "/api/users/register/",
            {"name": "", "email": "not-an-email", "password": "123"},
            format="json",
        )
        self.assertEqual(field_err.status_code, 400)
        self.assertEqual(set(field_err.data.keys()), {"status_code", "detail", "errors"})
        self.assertEqual(field_err.data["status_code"], 400)
        self.assertEqual(field_err.data["detail"], "Validation error.")
        self.assertIsInstance(field_err.data["errors"], dict)
        self.assertIn("name", field_err.data["errors"])
        self.assertIn("email", field_err.data["errors"])
