# Заглушки (Stubs) — что нужно заменить в продакшне

## 🔴 КРИТИЧНО — без этого основная функциональность не работает

### 1. Публикация в соцсети (`app/services/post_service.py`)
**Функция:** `simulate_publish()` / `publish_now()`
**Сейчас:** 2-секундная задержка, 90% успех, генерация случайных аналитических данных
**Заменить на:** реальные API-вызовы каждой платформы:

| Платформа  | SDK / API                           | Документация                                  |
|------------|-------------------------------------|-----------------------------------------------|
| Twitter/X  | X API v2 + OAuth 2.0 PKCE (`app/services/twitter_service.py`) | developer.x.com/en/docs/twitter-api | **✅ Реализовано** |
| Instagram  | Facebook Graph API                  | developers.facebook.com/docs/instagram-api    |
| LinkedIn   | `linkedin-api` или прямой REST      | learn.microsoft.com/en-us/linkedin/marketing  |
| Telegram   | `python-telegram-bot`               | core.telegram.org/bots/api                    |
| Facebook   | Facebook Graph API                  | developers.facebook.com/docs/pages/publishing |
| ВКонтакте  | `vk-api` или прямой REST            | dev.vk.com/ru/method/wall.post                |

```python
# Где менять: app/services/post_service.py
# Функция: simulate_publish(post)
# Нужно вызывать соответствующий publisher для каждой платформы в post.platforms
```

---

### 2. OAuth авторизация соцсетей (`app/api/accounts.py`)
**Функция:** `connect_account()` — эндпоинт `/api/v1/accounts/connect`
**Сейчас:** просто сохраняет введённый username без реальной авторизации
**Заменить на:** OAuth 2.0 flow для каждой платформы

```python
# Нужные переменные окружения (уже в app/config.py):
TWITTER_CLIENT_ID     = ""   # ← вставить
INSTAGRAM_CLIENT_ID   = ""   # ← вставить
LINKEDIN_CLIENT_ID    = ""   # ← вставить
TELEGRAM_BOT_TOKEN    = ""   # ← вставить
FACEBOOK_APP_ID       = ""   # ← вставить
VK_APP_ID             = ""   # ← вставить
VK_APP_SECRET         = ""   # ← вставить
```

---

### 3. AI генерация (`app/services/ai_service.py`)
**Функция:** `_call_real_api()` и все generate_* функции
**Сейчас:** `AI_MOCK=true` — возвращает хардкоженные тексты
**Заменить на:**

```bash
# Вариант A — OpenAI
AI_MOCK=false
OPENAI_API_KEY=sk-...

# Вариант B — Claude (Anthropic)
AI_MOCK=false
ANTHROPIC_API_KEY=sk-ant-...
AI_MODEL=claude-sonnet-4-6
```

Функция `_call_real_api()` в `app/services/ai_service.py` уже подготовлена — нужно добавить HTTP-вызов к API.

---

## 🟡 ВАЖНО — влияет на качество данных

### 4. Аналитика (`app/services/analytics_service.py`)
**Весь файл — заглушка.** Генерирует случайные числа.
**Заменить на:** реальные запросы к Insights API каждой платформы:

```
Twitter Analytics API  → GET /2/tweets/:id
Instagram Insights API → GET /{media-id}/insights
LinkedIn Analytics API → GET /organizationalEntityShareStatistics
Facebook Insights API  → GET /{post-id}/insights
```

Структуры данных (`PostAnalytics`, `AnalyticsSummary`) уже готовы — нужно только заполнять их реальными данными.

---

### 5. Canva интеграция (`app/services/canva_service.py`) — **РЕАЛИЗОВАНО**
**Статус:** Полная интеграция с Canva Connect API (OAuth 2.0 + PKCE)

```bash
# Для активации реальной интеграции:
CANVA_CLIENT_ID=...
CANVA_CLIENT_SECRET=...
CANVA_REDIRECT_URI=http://localhost:8000/canva-callback
CANVA_MOCK=false
```

**Что реализовано:**
- OAuth 2.0 flow с PKCE: `GET /api/v1/canva/auth-url` → redirect → callback `/canva-callback`
- `GET /api/v1/canva/status` — статус подключения
- `POST /api/v1/canva/exchange-code` — обмен кода на токены
- `POST /api/v1/canva/disconnect` — отключение аккаунта
- `GET /api/v1/canva/designs` — список дизайнов (реальный API или mock)
- `POST /api/v1/canva/designs` — создание дизайна
- `GET /api/v1/canva/designs/{id}` — получение дизайна
- `DELETE /api/v1/canva/designs/{id}` — удаление дизайна
- `POST /api/v1/canva/export` — экспорт в PNG/JPG/PDF с polling
- `POST /api/v1/canva/import` — привязка дизайна к посту
- Автоматический refresh token при истечении
- Frontend: подключение/отключение, синхронизация, экспорт, удаление

---

### 6. Push-уведомления (`app/services/notification_service.py`)
**Сейчас:** уведомления хранятся только в памяти, не отправляются на устройство
**Заменить на:** Firebase Cloud Messaging (FCM) или Expo Notifications

```python
# Для мобильного приложения (React Native + Expo):
# pip install firebase-admin
import firebase_admin
# Вызывать при publish_success, publish_error, scheduled_reminder
```

---

## 🟢 НЕКРИТИЧНО — улучшения для продакшна

### 7. База данных (`app/store/store.py`)
**Сейчас:** данные в памяти + JSON файл (`data/store.json`)
**Заменить на:** PostgreSQL с SQLAlchemy или SQLite для малых нагрузок

```bash
pip install sqlalchemy asyncpg alembic
DATABASE_URL=postgresql+asyncpg://user:pass@localhost/socialpost
```

### 8. Планировщик (`app/services/scheduler_service.py`)
**Сейчас:** простой asyncio цикл каждые 30 секунд в том же процессе
**Заменить на:** Celery + Redis или APScheduler с базой данных

```bash
pip install celery redis
REDIS_URL=redis://localhost:6379/0
```

### 9. Медиафайлы (`app/api/posts.py`, `MediaItem`)
**Сейчас:** поле `media` принимает URL строки, загрузки нет
**Заменить на:** загрузка файлов через `multipart/form-data` + хранение в S3/Cloudflare R2

### 10. Аутентификация пользователей
**Сейчас:** нет — любой может обратиться к API
**Заменить на:** JWT-авторизация (FastAPI Users или кастомная)

```bash
pip install fastapi-users[sqlalchemy]
```

---

## 📋 Переменные окружения — чеклист

Создай файл `.env` в корне проекта:

```env
# AI (выбери одно)
AI_MOCK=false
OPENAI_API_KEY=sk-...
# ANTHROPIC_API_KEY=sk-ant-...
# AI_MODEL=claude-sonnet-4-6

# Canva
CANVA_MOCK=false
CANVA_CLIENT_ID=
CANVA_CLIENT_SECRET=

# Social OAuth
TWITTER_CLIENT_ID=
TWITTER_CLIENT_SECRET=
INSTAGRAM_CLIENT_ID=
INSTAGRAM_CLIENT_SECRET=
LINKEDIN_CLIENT_ID=
LINKEDIN_CLIENT_SECRET=
TELEGRAM_BOT_TOKEN=
FACEBOOK_APP_ID=
FACEBOOK_APP_SECRET=
VK_APP_ID=
VK_APP_SECRET=

# Database (когда перейдёшь с JSON)
# DATABASE_URL=postgresql+asyncpg://user:pass@localhost/socialpost

# Scheduler
SCHEDULER_INTERVAL_SEC=30
```

---

## ✅ Что УЖЕ работает по-настоящему

- ✅ Создание/редактирование/удаление постов (хранится в `data/store.json`)
- ✅ Планирование постов (проверяется каждые 30 сек)
- ✅ Библиотека шаблонов (21 системный + пользовательские)
- ✅ Заполнение плейсхолдеров в шаблонах
- ✅ Сохранение аккаунтов (username, статус подключения)
- ✅ Настройки приложения
- ✅ Счётчики символов по лимитам платформ
- ✅ REST API с документацией (`/docs`)
