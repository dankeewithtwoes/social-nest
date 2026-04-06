# Social Nest — Social Network Post Manager

MVP-платформа для управления публикациями в социальных сетях.

## Стек

- **Backend**: Python 3.12 + FastAPI + Uvicorn
- **Frontend**: HTML / CSS / JavaScript (без фреймворков)
- **Планировщик**: APScheduler (встроен в приложение)

## Быстрый старт

### 1. Клонировать репозиторий

```bash
git clone https://github.com/<your-username>/<repo-name>.git
cd <repo-name>
git checkout dev
```

### 2. Создать виртуальное окружение и установить зависимости

```bash
python -m venv venv

# Windows
venv\Scripts\activate

# macOS / Linux
source venv/bin/activate

pip install -r requirements.txt
```

### 3. Настроить переменные окружения

Скопируй `.env.example` в `.env` и заполни нужные значения:

```bash
cp .env.example .env
```

Открой `.env` и заполни ключи API:

```
OPENAI_API_KEY=sk-...
ANTHROPIC_API_KEY=sk-ant-...
CANVA_CLIENT_ID=...
CANVA_CLIENT_SECRET=...
VK_CLIENT_ID=...
VK_CLIENT_SECRET=...
# и т.д.
```

> Если работаешь в mock-режиме (без реальных API), ключи можно оставить пустыми.
> Mock включён по умолчанию: `AI_MOCK=true`, `CANVA_MOCK=true`.

### 4. Запустить сервер

```bash
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

После запуска открой в браузере: **http://localhost:8000**

API-документация доступна по адресу: **http://localhost:8000/docs**

---

## Структура проекта

```
sn/
├── app/
│   ├── main.py          # Точка входа FastAPI
│   ├── config.py        # Конфигурация через .env
│   ├── api/             # Эндпоинты (посты, аналитика, AI и т.д.)
│   ├── models/          # Pydantic-модели
│   ├── services/        # Бизнес-логика
│   ├── store/           # Хранилище данных (in-memory / файлы)
│   └── utils/           # Утилиты
├── frontend/
│   ├── index.html       # Главная страница
│   ├── styles.css       # Стили
│   └── i18n.js          # Интернационализация
├── requirements.txt     # Python-зависимости
├── .env.example         # Пример переменных окружения
└── README.md
```

## Работа с веткой `dev`

Вся командная работа ведётся в ветке `dev`. Порядок работы:

```bash
# Получить последние изменения
git pull origin dev

# Создать свою ветку для фичи
git checkout -b feature/my-feature

# ... сделать изменения ...

# Закоммитить и запушить
git add .
git commit -m "feat: описание изменений"
git push origin feature/my-feature

# Открыть Pull Request в ветку dev
```

## Полезные команды

| Команда | Описание |
|---|---|
| `uvicorn app.main:app --reload` | Запуск с авторестартом |
| `uvicorn app.main:app --port 8080` | Запуск на другом порту |
| `pip freeze > requirements.txt` | Обновить список зависимостей |
