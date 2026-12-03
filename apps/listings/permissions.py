from rest_framework.permissions import SAFE_METHODS, BasePermission


class IsLandlord(BasePermission):
    message = "Landlord membership required."

    def has_permission(self, request, view):
        return bool(
            request.user
            and request.user.is_authenticated
            and request.user.groups.filter(name="landlord").exists()
        )


class IsListingOwnerOrReadOnly(BasePermission):
    message = "Landlord membership and listing ownership required."

    def has_permission(self, request, view):
        if request.method in SAFE_METHODS:
            return True
        if not request.user or not request.user.is_authenticated:
            return False
        if getattr(view, "action", None) == "create":
            return request.user.groups.filter(name="landlord").exists()
        return True

    def has_object_permission(self, request, view, obj):
        if request.method in SAFE_METHODS:
            return True
        return obj.landlord_id == request.user.pk
