# Rental Project

Backend для аренды жилья в Германии. Django REST Framework, SimpleJWT, drf-spectacular (OpenAPI / Swagger), Django Admin, MySQL и Docker Compose.

## Схема данных

| Django-приложение | Таблица | Данные |
| --- | --- | --- |
| `apps/users` | `users_user` | Уникальный email для входа, имя, хеш пароля и служебные поля Django Auth. |
| `apps/listings` | `listings_listing`, `listings_listingview`, `listings_searchevent` | Объявления (владелец, адрес, тип жилья, комнаты, цена за ночь в EUR, активность), а также просмотры карточек и поисковые запросы. |
| `apps/bookings` | `bookings_booking` | Объявление, арендатор, даты заезда и выезда, зафиксированная итоговая стоимость (`total_price`), статус и даты создания и изменения. |
| `apps/reviews` | `reviews_review` | Бронирование, оценка 1–5, комментарий и дата создания. Автор и объявление определяются через бронь. |

У пользователя может быть несколько объявлений и бронирований. У объявления
может быть несколько бронирований, а у бронирования — не больше одного отзыва.
Группы `renter` и `landlord` хранятся в `auth_group`, а членство — в
`users_user_groups`. Начальная миграция создаёт обе группы. Пользователь может
состоять в обеих группах. При создании через `create_user()` он получает группу
`renter`.
Даты хранятся как календарные дни. Дата выезда исключается из интервала
`[start_date, end_date)`, поэтому выезд и следующий заезд могут быть в один день.
На момент бронирования в `total_price` фиксируется сумма `nightly_price * количество_ночей`,
поэтому последующее изменение цены объявления не переписывает историю броней.
Схема проверяет порядок дат, положительную цену и `total_price`, количество комнат и диапазон
оценок. Индексы покрывают сортировку активных объявлений по цене и дате создания,
поиск броней объявления по датам и выборку броней арендатора по дате выезда.

История бронирований и отзывов защищена внешними ключами (`PROTECT`). Объявление без броней
можно удалить. Для объявления с историей предусмотрено скрытие через `is_active`.

## Компоненты

1. Поднять отдельные сервисы `db` и `django` через Docker Compose. Данные MySQL
   сохраняются в томе `mysql_data`. Порт базы доступен только внутри сети Compose.
2. Статика Django Admin собирается при сборке образа и отдаётся через `WhiteNoise`.
3. Применить миграции к чистой базе и проверить связность, ограничения схемы и OpenAPI-спецификацию.

## Запуск

Скопируйте шаблон командой `cp .env.example .env` и заполните в `.env`
`DJANGO_SECRET_KEY`, `MYSQL_PASSWORD` и `MYSQL_ROOT_PASSWORD` локальными значениями.
Затем запустите из корня проекта:

```sh
docker compose up --build -d
docker compose logs -f django
```

Django ждёт готовности MySQL, применяет миграции и запускает Gunicorn
на `127.0.0.1:8000`. Создать суперпользователя для Django Admin и проверить окружение:

```sh
docker compose exec django python manage.py createsuperuser
docker compose exec django python manage.py check --database default
docker compose exec django python manage.py showmigrations
docker compose exec django python manage.py makemigrations --check --dry-run
docker compose exec django python manage.py spectacular --validate --fail-on-warn
```

После изменения кода пересоберите образ командой `docker compose up --build -d`.
При запуске Django напрямую для локальной разработки можно указать
`DJANGO_USE_SQLITE=true`. Docker Compose использует MySQL.

## HTTP API, OpenAPI и Django Admin

- Swagger UI: `/api/docs/`
- ReDoc: `/api/redoc/`
- OpenAPI Schema: `/api/schema/`
- Django Admin: `/admin/` (использует стандартные Django-сессии и CSRF; для HTTPS за reverse proxy задайте `DJANGO_HTTPS=true`)

Базовый путь API — `/api/`. Тела запросов — JSON. Списки используют страницы
`page` и `page_size` (по умолчанию 20, максимум 100).
Аутентификация в API — **JWT (`Authorization: Bearer <access>`)**: `POST /api/users/login/`
возвращает `access` (30 мин) и `refresh` (1 день), `POST /api/users/token/refresh/`
выдаёт новую пару токенов с ротацией и занесением старого `refresh` в blacklist,
а `POST /api/users/logout/` отзывает переданный `refresh` токен.

| Маршрут после /api/ | Действие |
| --- | --- |
| POST users/register/ | Имя, email и пароль в полях name, email, password |
| POST users/login/ | Вход по email/password, возвращает `access` и `refresh` |
| POST users/token/refresh/ | Ротация `refresh` и выдача новой пары токенов |
| POST users/logout/ | Отзыв собственного `refresh` токена в blacklist (`{"refresh": "..."}`) |
| GET users/me/ | Профиль текущего пользователя и его роли (`groups`) |
| POST users/landlord/ | Самостоятельно подключить возможность сдавать жильё |
| GET, POST listings/ | Публичный каталог (`average_rating`, `reviews_count`, `views_count`) и создание объявления арендодателем |
| GET, PUT, PATCH, DELETE listings/{id}/ | Просмотр, редактирование или удаление владельцем. Для скрытия PATCH с `is_active=false` |
| GET listings/mine/ | Все свои объявления, включая скрытые |
| GET listings/popular/ | 20 наиболее частых поисковых запросов |
| GET, POST bookings/ | Свои брони и заявки на свои объекты. При создании передать `listing`, `start_date`, `end_date` |
| GET bookings/{id}/ | Одна бронь для участника (включая зафиксированную `total_price`) |
| PATCH bookings/{id}/status/ | Поле `status`. Владелец принимает или отклоняет `pending`, отмечает заезд `confirmed` во время проживания. Арендатор отменяет `pending` или `confirmed` не позднее чем за два дня до заезда |
| GET bookings/analytics/ | Финансовая и операционная аналитика арендодателя (`financials`, `bookings`, `listings`) |
| GET, POST reviews/ | Отзывы. Фильтр `booking__listing` по ID объявления. Для создания передать `booking`, `rating` и `comment` |

Пример поиска: `GET /api/listings/?city=Berlin&min_rooms=2&max_price=120&search=park&ordering=-rating`.
Поддерживаются также `district`, `housing_type`, `min_price`, `max_rooms`. Сортировка по
`nightly_price`, `created_at`, `views`, `reviews` и `rating`, префикс минус задаёт убывание
(объявления без оценок идут в конце списка).
Детальный просмотр активного публичного объявления записывает событие просмотра.
Фильтр `period=active` или `period=completed` ограничивает список бронирований.

## Проверка и защита

GitHub Actions запускает Compose с пустой MySQL, проверяет миграции, валидацию OpenAPI-схемы,
доступность Swagger UI и Django Admin, полный набор тестов (включая одновременное бронирование)
и сохранность данных после перезапуска.
Локально для тестов нужен доступ пользователя БД к отдельной базе `test_rental`.
Затем выполните `docker compose exec django python manage.py test`.

На защите покажите Swagger UI (`/api/docs/`), Django Admin (`/admin/`), регистрацию и JWT-вход,
подключение группы `landlord`, создание объявления, поиск/сортировку, бронь с расчётом `total_price`,
подтверждение, отзыв и аналитику арендодателя (`GET /api/bookings/analytics/`).
Объясните, как блокировка строки объявления предотвращает пересечения и почему отзыв привязан к проживанию.
Тесты `tests/test_rental.py` и `tests/test_api.py` проверяют весь сценарий, права, фильтрацию,
аналитику и конкурентное бронирование на MySQL.

## Развёртывание на EC2

На Linux-хосте с Docker и Compose клонируйте проект, настройте .env, укажите
публичное доменное имя в DJANGO_ALLOWED_HOSTS, DJANGO_DEBUG=false и DJANGO_HTTPS=true.
Запустите `docker compose up --build -d`. Порт Gunicorn привязан к loopback.
Настройте HTTPS reverse proxy на хосте до 127.0.0.1:8000, сохраняя заголовок Host
и перезаписывая X-Forwarded-Proto. Например, для Caddy достаточно блока:

```caddy
rentals.example.com {
    reverse_proxy 127.0.0.1:8000
}
```

Подставьте свой домен и направьте DNS на EC2. Разрешите входящие 80/443 для
HTTPS, SSH ограничьте своим адресом. Проверьте GET /api/listings/ через HTTPS.

### Новый сервер в Стокгольме через Terraform

Конфигурация в `infra/` создаёт один EC2 t3.small, зашифрованный корневой диск
20 GiB gp3, Elastic IP и security group. Нужны AWS-доступ, публичная подсеть
в eu-north-1, существующая пара ключей EC2 и IPv4 администратора для SSH.
Задайте subnet_id, key_name, admin_ipv4 в infra/terraform.tfvars.
Выполните в infra:

```sh
terraform init
terraform plan -out=rental.tfplan
terraform apply rental.tfplan
terraform output -raw catalog_url
```

Имя nip.io формируется из выделенного Elastic IP автоматически. Cloud-init установит Docker,
Compose и Caddy, сгенерирует секреты на сервере и поднимет текущую версию
ветки main. После завершения cloud-init проверьте HTTPS по catalog_url.
Для диагностики подключитесь как ubuntu и выполните `cloud-init status --long`
и `sudo journalctl -u rental -u caddy`. Данные MySQL размещаются на корневом
EBS-диске. Terraform блокирует уничтожение EC2 через prevent_destroy.
На новых инстансах `sudo systemctl restart rental` обновляет main через git pull --ff-only и пересобирает контейнеры. На ранее созданном инстансе со старым unit выполните в /opt/rental-project: `sudo git fetch origin main && sudo git switch main && sudo git merge --ff-only origin/main && sudo systemctl restart rental`.

### Деплой кнопкой в GitHub Actions

В авторизованном AWS CloudShell один раз запустите
`bash deploy/bootstrap.sh SUBNET_ID KEY_NAME ADMIN_IPV4` из клона репозитория.
CloudFormation создаст стек rental-bootstrap, приватный версионируемый бакет
и роль rental-github-deploy для ветки main. Если GitHub OIDC уже подключён
к аккаунту, скрипт использует существующего провайдера. Параметры сети
хранятся в стеке AWS. Бакет сохраняется при удалении стека.

В Actions → Deploy rental to AWS → Run workflow выберите main и введите
номер AWS-аккаунта. Первый запуск выводит список изменений и сохраняет
план приватно в S3 на два дня. Проверьте ресурсы в сводке запуска. Для
применения повторно нажмите Run workflow и введите номер первого запуска
в approved_plan. Применяется тот же файл плана для того же коммита.
После проверки HTTPS в сводке появится URL каталога. Выберите один способ
управления инфраструктурой: при существующем локальном state сначала
мигрируйте его в S3, чтобы избежать дублирования ресурсов.
