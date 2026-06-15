# Social Nest — Agent Guide

## Stack

- Python 3.12 + FastAPI + Uvicorn
- Pydantic v2 + pydantic-settings
- Plain HTML/CSS/JS frontend (no framework)
- JSON file persistence (`data/store.json`)

## Code Style

- **Ruff** handles linting and formatting (`make lint`, `make format`).
- **Type hints** are required for public APIs. Use `from __future__ import annotations`.
- Use `X | None` instead of `Optional[X]`.
- Use Google-style docstrings.
- Avoid bare `except:` — always catch specific exceptions or `except Exception:` with logging.
- Never silently swallow exceptions with `pass`; use `contextlib.suppress` when appropriate.

## Security Rules

- **CORS**: never combine `allow_origins=["*"]` with `allow_credentials=True`.
- **File serving**: always sanitize user-provided filenames with `Path(filename).name` and verify `filepath.resolve().relative_to(base_dir)`.
- **HTML output**: escape all user-controlled strings with `html.escape` before injecting into HTML.
- **Cookies**: set `secure=True` when not in debug mode.
- **Secrets**: store API keys in `pydantic.SecretStr` and unwrap only at call sites.

## HTTP Clients

- Use the shared async client from `app.services.http_client.get_http_client()`.
- Do **not** create new `httpx.AsyncClient` instances per request.
- The shared client is closed automatically in `app.main.lifespan`.

## Store Layer

- `AppStore` is a singleton in-memory store with JSON persistence.
- It now has `asyncio.Lock` — use `await store.save_async()` in async contexts.
- In tests, always use the `isolated_store` fixture from `tests/conftest.py`.
- Never perform sync disk I/O inside async endpoints without `asyncio.to_thread` or an executor.

## Testing

- **pytest** with `pytest-asyncio` (auto mode).
- Use `fastapi.testclient.TestClient` for HTTP tests.
- The `isolated_store` fixture provides a clean store per test and patches all consumer modules.
- Cookie-based auth works in tests only when `settings.debug = True` (fixture handles this).

## Project Structure

```text
app/
  api/          FastAPI routers (thin — only routing/validation)
  services/     Business logic and external API clients
  models/       Pydantic models
  store/        JSON-backed state
  constants/    Prompts and presets
  utils/        Small reusable helpers
  exceptions.py Custom app exceptions
tests/
  conftest.py   Shared fixtures
```

## Adding New Features

1. Write or update Pydantic models in `app/models/`.
2. Add business logic in `app/services/`.
3. Expose via thin router in `app/api/`.
4. Add tests in `tests/` using `isolated_store`.
5. Run `make test lint typecheck` before committing.
