from rest_framework.permissions import SAFE_METHODS, BasePermission


# Доступ только авторизованным пользователям из группы landlord.
class IsLandlord(BasePermission):
    message = "Landlord membership required."

    # Проверяет аутентификацию и принадлежность к группе landlord.
    def has_permission(self, request, view):
        return bool(
            request.user and request.user.is_authenticated and request.user.groups.filter(name="landlord").exists()
        )


# Разрешает чтение всем, создание арендодателям, изменение и удаление - только владельцу.
class IsListingOwnerOrReadOnly(BasePermission):
    message = "Landlord membership and listing ownership required."

    def has_permission(self, request, view):
        # Безопасные методы (GET, HEAD, OPTIONS) открыты без авторизации.
        if request.method in SAFE_METHODS:
            return True
        # Любые изменяющие запросы требуют авторизации.
        if not request.user or not request.user.is_authenticated:
            return False
        # Создавать новые объявления может только пользователь из группы landlord.
        if getattr(view, "action", None) == "create":
            return request.user.groups.filter(name="landlord").exists()
        return True

    def has_object_permission(self, request, view, obj):
        # Просмотр конкретного объекта открыт для безопасных методов.
        if request.method in SAFE_METHODS:
            return True
        # Редактировать и удалять объявление может только владелец.
        return obj.landlord_id == request.user.pk
