from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import Group
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.bookings.models import Booking
from apps.listings.models import Listing, ListingView, SearchEvent
from apps.reviews.models import Review
from apps.users.models import User

DEMO_DOMAIN = "demo.rental-project.de"
DEMO_PASSWORD = "DemoPass2026!"

DEMO_USERS = [
    {"email": f"anna.host@{DEMO_DOMAIN}", "name": "Anna Weber", "landlord": True},
    {"email": f"max.host@{DEMO_DOMAIN}", "name": "Max Lindner", "landlord": True},
    {"email": f"lisa.guest@{DEMO_DOMAIN}", "name": "Lisa Bauer", "landlord": False},
    {"email": f"tom.guest@{DEMO_DOMAIN}", "name": "Tom Kruger", "landlord": False},
]

DEMO_LISTINGS = [
    (
        0,
        "Bright Mitte Loft near Park",
        "Spacious sunlit apartment overlooking Monbijou Park with fast fiber Wi-Fi.",
        "Berlin",
        "Mitte",
        "135.00",
        2,
        Listing.HousingType.APARTMENT,
        True,
    ),
    (
        0,
        "Quiet Prenzlauer Berg Studio",
        "Minimalist studio steps away from tram lines and neighborhood cafes.",
        "Berlin",
        "Prenzlauer Berg",
        "82.00",
        1,
        Listing.HousingType.STUDIO,
        True,
    ),
    (
        0,
        "Cozy Kreuzberg Private Room",
        "Warm private room in a quiet Altbau flat near the Landwehr Canal.",
        "Berlin",
        "Kreuzberg",
        "54.00",
        1,
        Listing.HousingType.ROOM,
        True,
    ),
    (
        0,
        "Alster Waterfront House",
        "Family townhouse with sunny terrace and private garden near the Alster.",
        "Hamburg",
        "Winterhude",
        "245.00",
        4,
        Listing.HousingType.HOUSE,
        True,
    ),
    (
        0,
        "St. Pauli Courtyard Apartment",
        "Modern two-room flat tucked inside a quiet green courtyard.",
        "Hamburg",
        "St. Pauli",
        "115.00",
        2,
        Listing.HousingType.APARTMENT,
        True,
    ),
    (
        0,
        "Elbphilharmonie Design Loft",
        "Architectural converted warehouse space with harbor-facing balcony.",
        "Hamburg",
        "HafenCity",
        "175.00",
        3,
        Listing.HousingType.OTHER,
        True,
    ),
    (
        0,
        "Renovating Charlottenburg Flat",
        "Temporarily hidden while kitchen modernization is finalized.",
        "Berlin",
        "Charlottenburg",
        "98.00",
        2,
        Listing.HousingType.APARTMENT,
        False,
    ),
    (
        1,
        "Schwabing Garden Apartment",
        "Peaceful ground-floor flat right next to the English Garden.",
        "Munich",
        "Schwabing",
        "148.00",
        3,
        Listing.HousingType.APARTMENT,
        True,
    ),
    (
        1,
        "Glockenbach Sunny Studio",
        "Compact city studio with balcony, ideal for solo stays and remote work.",
        "Munich",
        "Glockenbachviertel",
        "92.00",
        1,
        Listing.HousingType.STUDIO,
        True,
    ),
    (
        1,
        "Bogenhausen Villa Suite",
        "Spacious suburban house with patio, workspace, and private parking.",
        "Munich",
        "Bogenhausen",
        "260.00",
        5,
        Listing.HousingType.HOUSE,
        True,
    ),
    (
        1,
        "Sachsenhausen River View Flat",
        "Light-filled apartment within walking distance of Museumsufer.",
        "Frankfurt",
        "Sachsenhausen",
        "110.00",
        2,
        Listing.HousingType.APARTMENT,
        True,
    ),
    (
        1,
        "Westend Budget Room",
        "Clean single room close to central business district and U-Bahn.",
        "Frankfurt",
        "Westend",
        "48.00",
        1,
        Listing.HousingType.ROOM,
        True,
    ),
    (
        1,
        "Belgisches Viertel Rooftop",
        "Converted artist atelier with quiet rooftop terrace and cathedral view.",
        "Cologne",
        "Belgisches Viertel",
        "128.00",
        2,
        Listing.HousingType.OTHER,
        True,
    ),
    (
        1,
        "Old Town Penthouse Draft",
        "Hidden draft listing awaiting final interior photographs.",
        "Cologne",
        "Altstadt",
        "190.00",
        3,
        Listing.HousingType.APARTMENT,
        False,
    ),
]


def _clear_demo_data():
    demo_users = User.objects.filter(email__endswith=f"@{DEMO_DOMAIN}")
    demo_listings = Listing.objects.filter(landlord__in=demo_users)
    demo_bookings = Booking.objects.filter(Q(listing__in=demo_listings) | Q(renter__in=demo_users))
    Review.objects.filter(booking__in=demo_bookings).delete()
    demo_bookings.delete()
    ListingView.objects.filter(Q(listing__in=demo_listings) | Q(user__in=demo_users)).delete()
    SearchEvent.objects.filter(user__in=demo_users).delete()
    demo_listings.delete()
    demo_users.delete()


def _create_booking_if_missing(listing, renter, start_date, end_date, status):
    nights = (end_date - start_date).days
    booking = Booking.objects.create(
        listing=listing,
        renter=renter,
        start_date=start_date,
        end_date=end_date,
        total_price=listing.nightly_price * nights,
        status=status,
    )
    return booking


@transaction.atomic
def seed_demo_data(reset: bool = False) -> dict[str, int]:
    if reset:
        _clear_demo_data()

    Group.objects.get_or_create(name="renter")
    landlord_group, _ = Group.objects.get_or_create(name="landlord")

    created = {"users": 0, "listings": 0, "bookings": 0, "reviews": 0, "views": 0, "searches": 0}
    users = []
    for spec in DEMO_USERS:
        user = User.objects.filter(email=spec["email"]).first()
        if user is None:
            user = User.objects.create_user(
                email=spec["email"],
                name=spec["name"],
                password=DEMO_PASSWORD,
            )
            created["users"] += 1
        if spec["landlord"]:
            user.groups.add(landlord_group)
        users.append(user)

    anna, max_host, lisa, tom = users

    listings = []
    for host_idx, title, desc, city, district, price, rooms, h_type, is_active in DEMO_LISTINGS:
        host = users[host_idx]
        listing, was_created = Listing.objects.get_or_create(
            landlord=host,
            title=title,
            defaults={
                "description": desc,
                "city": city,
                "district": district,
                "nightly_price": Decimal(price),
                "rooms": rooms,
                "housing_type": h_type,
                "is_active": is_active,
            },
        )
        if was_created:
            created["listings"] += 1
        listings.append(listing)

    Status = Booking.Status
    today = timezone.localdate()

    completed_specs = [
        (0, lisa, 28, 24, 5, "Super central and spotless apartment near the park."),
        (0, tom, 22, 19, 4, "Great natural light and fast Wi-Fi for remote work."),
        (1, lisa, 20, 17, 5, "Lovely quiet studio with everything we needed."),
        (7, tom, 18, 14, 5, "Steps from the English Garden, very comfortable stay."),
        (8, lisa, 15, 12, 4, "Vibrant neighborhood and smooth key handover."),
        (10, tom, 12, 10, 3, "Nice river walk nearby, top-floor stairs are steep."),
    ]
    for idx, guest, start_ago, end_ago, rating, comment in completed_specs:
        listing = listings[idx]
        start = today - timedelta(days=start_ago)
        end = today - timedelta(days=end_ago)
        booking = Booking.objects.filter(
            listing=listing,
            renter=guest,
            status=Status.CHECKED_IN,
            end_date__lte=today,
        ).first()
        if booking is None:
            booking = _create_booking_if_missing(listing, guest, start, end, Status.CHECKED_IN)
            created["bookings"] += 1
        _, rev_created = Review.objects.get_or_create(
            booking=booking,
            defaults={"rating": rating, "comment": comment},
        )
        if rev_created:
            created["reviews"] += 1

    # Freshly completed stays within the 30-day review window without reviews for live demo
    unreviewed_completed_specs = [
        (4, lisa, 5, 2),
        (12, tom, 4, 1),
    ]
    for idx, guest, start_ago, end_ago in unreviewed_completed_specs:
        listing = listings[idx]
        if not Booking.objects.filter(
            listing=listing,
            renter=guest,
            status=Status.CHECKED_IN,
            end_date__lte=today,
        ).exists():
            _create_booking_if_missing(
                listing,
                guest,
                today - timedelta(days=start_ago),
                today - timedelta(days=end_ago),
                Status.CHECKED_IN,
            )
            created["bookings"] += 1

    # Active ongoing check-in
    if not Booking.objects.filter(
        listing=listings[3],
        renter=lisa,
        status=Status.CHECKED_IN,
        end_date__gt=today,
    ).exists():
        _create_booking_if_missing(
            listings[3],
            lisa,
            today - timedelta(days=1),
            today + timedelta(days=3),
            Status.CHECKED_IN,
        )
        created["bookings"] += 1

    future_specs = [
        (0, lisa, 10, 13, Status.CONFIRMED),
        (9, tom, 14, 18, Status.CONFIRMED),
        (4, tom, 20, 22, Status.PENDING),
        (12, lisa, 22, 25, Status.PENDING),
        (2, lisa, 30, 32, Status.CANCELLED),
        (11, tom, 35, 37, Status.REJECTED),
    ]
    for idx, guest, start_off, end_off, status in future_specs:
        listing = listings[idx]
        if not Booking.objects.filter(listing=listing, renter=guest, status=status).exists():
            _create_booking_if_missing(
                listing,
                guest,
                today + timedelta(days=start_off),
                today + timedelta(days=end_off),
                status,
            )
            created["bookings"] += 1

    demo_user_ids = [u.pk for u in users]
    if not ListingView.objects.filter(user_id__in=demo_user_ids).exists():
        view_plan = [
            (0, 8),
            (7, 5),
            (1, 4),
            (3, 3),
            (8, 2),
            (5, 2),
            (10, 1),
            (12, 1),
        ]
        views = [
            ListingView(listing=listings[idx], user=lisa if i % 2 == 0 else tom)
            for idx, count in view_plan
            for i in range(count)
        ]
        ListingView.objects.bulk_create(views)
        created["views"] = len(views)

    if not SearchEvent.objects.filter(user_id__in=demo_user_ids).exists():
        search_plan = [
            ("berlin", 5),
            ("mitte", 4),
            ("park", 3),
            ("balcony", 3),
            ("studio", 2),
            ("quiet", 2),
            ("family", 1),
            ("munich", 1),
        ]
        searches = [
            SearchEvent(keyword=kw, user=lisa if i % 2 == 0 else tom)
            for kw, count in search_plan
            for i in range(count)
        ]
        SearchEvent.objects.bulk_create(searches)
        created["searches"] = len(searches)

    return created
