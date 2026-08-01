# KYIV ESTATE Admin

Закрита адміністративна панель для операцій KYIV ESTATE. Вона окремо показує квартири, будинки та комерційні об'єкти, читає дані з Google Sheets, дозволяє змінювати статуси без ручного редагування таблиці та запускає публікацію через наявний Block 3.

## Підключення

1. Створіть Google Cloud service account, увімкніть Google Sheets API і поширте операційну таблицю на email service account з правом **Editor**.
2. Скопіюйте `.env.example` у `.env`, додайте облікові дані й URL задеплоєного Block 3.
3. Встановіть залежності та запустіть: `python -m pip install -r requirements.txt && python app.py`.
4. Для Railway додайте всі значення з `.env` у Variables. Не зберігайте ключ service account чи пароль у Git.

## Важливо для Block 3

Адмінка використовує `GET /health`, `POST /api/extract` та `POST /api/publish` існуючого сервісу. Поточний Block 3 не має серверної авторизації для цих маршрутів. Перед публічним доступом до адмінки додайте у Block 3 перевірку заголовка `X-Kyiv-Estate-Admin` за `BLOCK3_API_TOKEN`, або закрийте Block 3 на рівні мережі.

## Аркуші

Назви вкладок задаються змінними `SHEETS_TABS_APARTMENTS`, `SHEETS_TABS_HOUSES` і `SHEETS_TABS_COMMERCIAL`. Значення розділяються комою. Кожен аркуш має містити заголовок `status`; панель оновлює лише це поле.
