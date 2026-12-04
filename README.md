# Rental Project

Backend-сервис для аренды жилья в Германии: каталог объявлений с фильтрацией и рейтингами, транзакционное бронирование с защитой от пересечений дат, отзывы о завершённых поездках и аналитика для арендодателей.

## Стек технологий

- **Backend**: Python 3.12, Django 5.2, Django REST Framework
- **Аутентификация**: `djangorestframework-simplejwt` (access 30 мин, ротация refresh-токенов и blacklist)
- **Документация API**: `drf-spectacular` (OpenAPI 3.0, Swagger UI, ReDoc)
- **База данных и фильтрация**: MySQL 8.4, `django-filter`
- **Статика и WSGI**: Gunicorn, WhiteNoise
- **Инфраструктура и CI/CD**: Docker Compose, GitHub Actions, Terraform, AWS (EC2, OIDC, SSM, S3) и Caddy (HTTPS на `nip.io`)

## Ключевые особенности

- **Service Layer и конкурентность**: логика бронирований и отзывов вынесена в сервисный слой ([apps/bookings/services.py](apps/bookings/services.py), [apps/reviews/services.py](apps/reviews/services.py)). Подтверждение бронирования (`pending → confirmed`) выполняется под блокировкой строки `Listing` (`select_for_update()`): `pending`-заявки не блокируют календарь другим гостям, а при подтверждении одной заявки конкурирующие пересекающиеся `pending` автоматически переводятся в `rejected`.
- **Фиксация стоимости и лимиты**: `total_price` (`nightly_price * количество_ночей`) рассчитывается и сохраняется в момент бронирования; длительность проживания ограничена 30 ночами, горизонт бронирования — 365 днями, а окно публикации отзыва — 30 днями после выезда.
- **Календарная модель без cron**: даты проверяются как полуоткрытый интервал `[start_date, end_date)` (выезд и следующий заезд в один день совместимы). Завершённость поездки (`completed`) определяется динамически по `status == checked_in` и `end_date <= today`.
- **Роли, профиль и throttling**: при регистрации пользователь получает группу `renter` и может подключить `landlord` (`POST /api/users/landlord/`), сохраняя возможность снимать жильё; доступны редактирование профиля (`PATCH /api/users/me/`), смена пароля с отзывом токенов (`POST /api/users/me/password/`) и rate limiting (`ScopedRateThrottle`) на регистрацию/логин/обновление токена.
- **Защита целостности данных**: связи `Booking` и `Review` защищены через `on_delete=PROTECT` и ограничения `CheckConstraint` в БД (`Listing.description` ≤ 5000, `Review.comment` ≤ 2000). При скрытии объявления (`is_active=false`) открытые `pending`-заявки автоматически отклоняются, а подтверждённые брони сохраняются.
- **Метрики каталога и трекинг**: `views_count`, `reviews_count` и `average_rating` считаются коррелированными подзапросами (`Subquery`) без N+1 и искажения агрегатов. Поисковые запросы и просмотры карточек сохраняются для топа `/api/listings/popular/`.

## Быстрый старт

Скопируйте шаблон переменных окружения и задайте локальные пароли и секретный ключ:

```sh
cp .env.example .env
```

Запустите контейнеры MySQL и Django (миграции применяются автоматически, приложение слушает `127.0.0.1:8000`):

```sh
make up           # docker compose up --build -d
```

Создайте суперпользователя для Django Admin и при необходимости наполните базу демо-данными:

```sh
make superuser    # python manage.py createsuperuser
make seed         # python manage.py seed_demo (или make seed-reset)
```

Все команды (`up`, `down`, `logs`, `ps`, `migrate`, `check`, `test`, `shell`) доступны через `make help`.

Команда `seed_demo` идемпотентна (повторный запуск не создаёт дубликатов, а `--reset` пересоздаёт только демо-данные, не затрагивая остальные учётные записи). Запустить сидер можно также кнопками **Seed demo data** / **Reset demo data** на странице **Listings** в `/admin/`.

Демо-аккаунты (пароль `DemoPass2026!`):
- арендодатели (`renter` + `landlord`): `anna.host@demo.rental-project.de`, `max.host@demo.rental-project.de`
- арендаторы (`renter`): `lisa.guest@demo.rental-project.de`, `tom.guest@demo.rental-project.de`

Для локального запуска без MySQL можно выставить `DJANGO_USE_SQLITE=true`.

## HTTP API, OpenAPI и Django Admin

- **Swagger UI**: `/api/docs/`
- **ReDoc**: `/api/redoc/`
- **OpenAPI Schema**: `/api/schema/`
- **Django Admin**: `/admin/` (использует Django-сессии и CSRF; при HTTPS за reverse proxy задайте `DJANGO_HTTPS=true`)

Базовый путь API — `/api/`. Формат запросов и ответов — JSON. Пагинация списков использует параметры `page` и `page_size` (по умолчанию 20, максимум 100).

Аутентификация в API — **JWT (`Authorization: Bearer <access>`)**: `POST /api/users/login/` возвращает `access` и `refresh`, `POST /api/users/token/refresh/` выполняет ротацию с добавлением старого `refresh` в blacklist, а `POST /api/users/logout/` отзывает переданный `refresh`.

| Маршрут после `/api/` | Действие |
| --- | --- |
| `POST users/register/` | Регистрация (`name`, `email`, `password`; limit `5/min`) |
| `POST users/login/` | Вход по `email`/`password`, выдача `access` и `refresh` (limit `10/min`) |
| `POST users/token/refresh/` | Ротация `refresh` и выдача новой пары токенов (limit `20/min`) |
| `POST users/logout/` | Отзыв собственного `refresh` в blacklist (`{"refresh": "..."}`) |
| `GET, PATCH users/me/` | Просмотр профиля (`groups`) и обновление `name` |
| `POST users/me/password/` | Смена пароля (`old_password`, `new_password`) с отзывом активных refresh-токенов |
| `POST users/landlord/` | Подключить роль арендодателя (`landlord`) |
| `GET, POST listings/` | Публичный каталог (`average_rating`, `reviews_count`, `views_count`) и создание объявления |
| `GET, PUT, PATCH, DELETE listings/{id}/` | Просмотр, редактирование или удаление владельцем; скрытие (`is_active=false`) автоматически отклоняет `pending`-заявки |
| `GET listings/mine/` | Все свои объявления, включая скрытые |
| `GET listings/popular/` | Топ-20 наиболее частых поисковых запросов |
| `GET, POST bookings/` | Список своих броней/заявок и создание `pending`-брони (до 30 ночей, не далее 365 дней) |
| `GET bookings/{id}/` | Детали брони для арендатора или владельца (включая `total_price`) |
| `PATCH bookings/{id}/status/` | Смена статуса: владелец (`confirmed` до дня заезда с автоотклонением конкурирующих `pending`, `rejected`, `checked_in`, `cancelled` для `confirmed` до дня заезда), арендатор (`cancelled` не позднее чем за 2 дня до заезда) |
| `GET bookings/analytics/` | Финансовая и операционная аналитика арендодателя (`financials`, `bookings`, `listings`) |
| `GET, POST reviews/` | Отзывы (фильтр `booking__listing`) и публикация отзыва в течение 30 дней после выезда (`booking`, `rating`, `comment`) |

Пример поиска: `GET /api/listings/?city=Berlin&min_rooms=2&max_price=120&search=park&ordering=-rating`.
Поддерживаются фильтры `city`, `district`, `housing_type`, `min_price`, `max_price`, `min_rooms`, `max_rooms`, `search`, сортировка по `nightly_price`, `created_at`, `views`, `reviews`, `rating` (префикс `-` задаёт убывание, объявления без оценок идут в конце списка) и фильтр броней `?period=active|completed`.

## Тестирование и CI

Запуск проверок и полного набора тестов (при настроенных правах пользователя БД на тестовую базу `test_rental`):

```sh
make check        # check, makemigrations --check, spectacular --validate
make test         # python manage.py test
```

В `tests/test_rental.py` и `tests/test_api.py` покрыты JWT-поток с ротацией/blacklist, смена профиля и пароля, throttling (`429`), права доступа, лимиты полей, фильтрация и сортировка каталога, регрессия метрик при просмотрах, жизненный цикл броней (неблокирующие `pending`, лимиты 30/365 дней, автоотклонение при подтверждении и скрытии, отмена владельцем), окно отзыва 30 дней, изоляция аналитики, идемпотентность `seed_demo`, админка, OpenAPI-схема и многопоточный тест гонки подтверждения брони на MySQL (`ConcurrentBooking`).

Workflow [.github/workflows/compose.yml](.github/workflows/compose.yml) на каждый push и PR поднимает чистый Compose-стек с MySQL 8.4, проверяет миграции, OpenAPI-схему, доступность `/api/docs/` и `/admin/login/`, прогоняет все тесты, проверяет сохранность данных после перезапуска контейнеров и валидирует Terraform.

## Деплой в AWS (GitHub Actions по тегам)

Инфраструктура в `infra/` (EC2 `t3.small` в `eu-north-1`, зашифрованный gp3-диск 20 GiB, Elastic IP, Caddy HTTPS с доменом `nip.io`) разворачивается и обновляется через [.github/workflows/deploy.yml](.github/workflows/deploy.yml) без заходов по SSH:

1. Один раз в AWS CloudShell запустите из клона репозитория:
   `bash deploy/bootstrap.sh SUBNET_ID KEY_NAME ADMIN_IPV4`.
   CloudFormation создаст S3-бакет для Terraform state, IAM-профиль `rental-ec2-ssm` для AWS SSM и OIDC-роль `rental-github-deploy` с доступом только из Git-тегов (`refs/tags/*`).
2. В GitHub (`Settings → Secrets and variables → Actions → Variables`) задайте переменную `AWS_ACCOUNT_ID` (12 цифр вашего AWS-аккаунта).
3. Создайте и отправьте релизный тег:
   ```sh
   git tag v1.0.0
   git push origin v1.0.0
   ```
4. В **Actions → Deploy rental to AWS → Run workflow** выберите **Use workflow from → Tags → `v1.0.0`** и запустите workflow.

Workflow прогонит все тесты и проверки, применит Terraform, через AWS SSM переключит `/opt/rental-project` на выбранный тег, пересоберёт контейнер, проверит живые HTTPS-эндпоинты и опубликует ссылки в сводке запуска. Откат на предыдущую версию выполняется тем же запуском на более раннем теге.

## Структура проекта

```text
apps/
  users/       # Кастомная модель User (email-логин), JWT-эндпоинты, профиль, роли renter/landlord
  listings/    # Объявления, фильтры, пагинация, трекинг просмотров/поиска, seed_demo
  bookings/    # Бронирования, сервисы транзакций/блокировок, аналитика арендодателя
  reviews/     # Отзывы (1:1 с завершённым бронированием)
config/        # Настройки Django/DRF/SimpleJWT/Spectacular, маршрутизация, WSGI
tests/         # Интеграционные, API и многопоточные тесты
infra/         # Terraform и шаблон cloud-init (Docker + Caddy)
deploy/        # CloudFormation bootstrap (S3 state, OIDC, EC2 SSM)
Makefile       # Короткие команды для Compose, проверок, тестов и сидера
```
