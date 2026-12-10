from rest_framework.views import exception_handler as drf_exception_handler


# Приводит ответы для ошибок DRF и SimpleJWT к единому JSON-формату.
def custom_exception_handler(exc, context):
    response = drf_exception_handler(exc, context)
    # Необработанные исключения (500) оставляет стандартному обработчику Django.
    if response is None:
        return None

    data = response.data
    status_code = response.status_code

    # Превращает списковые ValidationError из сервисов в словарь формата detail.
    if isinstance(data, list):
        detail = str(data[0]) if len(data) == 1 else "Validation error."
        payload = {"status_code": status_code, "detail": detail}
        if len(data) > 1:
            payload["errors"] = {"non_field_errors": [str(item) for item in data]}
    # Нормализует словари ошибок DRF: detail, non_field_errors и ошибки конкретных полей.
    elif isinstance(data, dict):
        # Убирает лишние поля SimpleJWT (code, messages), оставляя только status_code и detail.
        if "detail" in data:
            payload = {"status_code": status_code, "detail": str(data["detail"])}
        # Разворачивает одиночную общую ошибку формы напрямую в поле detail.
        elif (
            list(data.keys()) == ["non_field_errors"]
            and isinstance(data["non_field_errors"], list)
            and len(data["non_field_errors"]) == 1
        ):
            payload = {"status_code": status_code, "detail": str(data["non_field_errors"][0])}
        # Ошибки конкретных полей сериализатора складывает в словарь errors.
        else:
            payload = {
                "status_code": status_code,
                "detail": "Validation error.",
                "errors": data,
            }
    else:
        payload = {"status_code": status_code, "detail": str(data)}

    response.data = payload
    return response
