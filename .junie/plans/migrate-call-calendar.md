---
sessionId: session-261219-233558-jmhs
---

# Цель и границы

### Результат первого шага
В `vamidojo/ai-for-developers-project-387` работает «Календарь звонков» из проекта `386`. Сохранены контракт, тесты, настройки навыков и ссылки на исходные решения; новые спецификации и тикеты направляются в `387`. В `README.md` есть проверенные способы открыть демо и запустить свою копию. После разрешённой публикации в `387` должны быть зелёными и CI приложения, и отдельная проверка Хекслета.

Новые агентные workflow для разбора задач, реализации, ревью и аудита относятся к следующим шагам. Не переносим историю Git, issues, PR, теги, релизы, секреты и настройки Render. До согласования плана — только чтение: файлы, коммиты и push не изменялись.

# Исходная база

### Снимок и проверки
На момент проверки основная ветка `386` — `main`, HEAD — [`246a85169c4ff1d8036010123e2738604d61c51c`](https://github.com/vamidojo/ai-for-developers-project-386/commit/246a85169c4ff1d8036010123e2738604d61c51c), `docs(deploy): merge Hexlet step 7 (#22)`. Переносить файлы из одного зафиксированного снимка, а не смешивать их с другими ветками или последующими коммитами.

| Проверка на исходном HEAD | Результат |
|---|---|
| [`ci`](https://github.com/vamidojo/ai-for-developers-project-386/actions/runs/49424403626) | Успех: `mise run check` с Playwright, сборка Docker и smoke |
| [`hexlet-check`](https://github.com/vamidojo/ai-for-developers-project-386/actions/runs/49424403673) | Успех |
| [`release-please`](https://github.com/vamidojo/ai-for-developers-project-386/actions/runs/49424403629) | Успех запуска; не означает публикацию нового релиза |
| [`e2e`](https://github.com/vamidojo/ai-for-developers-project-386/actions/runs/49424403583) | Сбой на `Check` (`mise run check`, код 1); установка зависимостей и Chromium прошла. Полный лог вернул HTTP 403, конкретный тест и причина не подтверждены |

[Демо исходного проекта](https://call-calendar-u4up.onrender.com) на момент проверки вернуло HTTP 200 на `/` и `/api/health` (`{"status":"ok"}`). Это демо `386`, а не подтверждение деплоя `387` или соответствия последнему коммиту.

# Карта переноса

### Файлы и решения
| Действие | Файлы |
|---|---|
| Перенести как единое приложение | `frontend/` (React/Vite, клиент `src/api/client.ts`, Vitest, ESLint/Prettier, `e2e/booking.spec.ts`, `playwright.config.ts`); `backend/` (FastAPI `backend.app:create_app`, слои `api` / `application` / `storage`, pytest/HTTPX/Schemathesis, Ruff и mypy в `pyproject.toml`); `api/` (`main.tsp`, `tspconfig.yaml`, `openapitools.json`, `generated/openapi.yaml`). Сохранить SDK в `frontend/src/api/generated/`, не редактировать его вручную. |
| Перенести инструменты и контейнер | `mise.toml`, `hk.pkl`, `.gitignore`, `backend/.python-version`, `backend/uv.lock`, `frontend/package-lock.json`, `api/package-lock.json`, `Dockerfile`, `.dockerignore`, `scripts/check-generated.sh`, `scripts/docker-entrypoint.sh`, `scripts/docker-smoke.sh`. Сохранить версии и права исполнения скриптов. Runtime — один процесс FastAPI/Uvicorn, обслуживает API и статику; данные хранятся в памяти. |
| Перенести настройки агентов | `.junie/skills/` целиком и `skills-lock.json`, включая `to-spec`, `to-tickets`, `implement-spec`; `AGENTS.md`, `GLOSSARY.md`, `docs/agents/`, `docs/adr/` (`0001`–`0012`). В `.junie/mcp/mcp.json` перенести только проверенную запись Render с публичным URL (в исходнике у неё только поле `url`), вместе с инструкцией `docs/agents/render-mcp.md`. Не переносить токены, заголовки авторизации, `.env`, локальные конфиги и credentials; не подключать и не перенастраивать Render. |
| Сохранить из `387` | `.github/workflows/hexlet-check.yml` и `.github/workflows/README.md` без изменений; `docs/steps/01-hexlet-task.md` без изменений. `README.md` дополнить на месте, сохранив название продолжения, учебные ссылки, бейдж и раздел проверки Хекслета. |
| Адаптировать CI | Перенести `.github/workflows/ci.yml`: `push`/`pull_request`, `contents: read`, отмена устаревших прогонов, установка Chromium, полный `mise run check`, Docker build/smoke. По согласованному варианту отдельный дублирующий `e2e.yml` не переносить, но проверить исходный сбой и сохранить Playwright обязательным в едином CI. |
| Перенести релизную конфигурацию без автоматического запуска на импорт | `release-please-config.json`, `.release-please-manifest.json`, `CHANGELOG.md`, `.github/workflows/release-please.yml`. Сохранить базу `0.1.0` и исторические ссылки; в `387` защитить job явным opt-in через переменную репозитория, по умолчанию выключено. Включение — отдельное согласование после проверки отсчёта версий без старых тегов и настроек разрешения Actions создавать PR. Не переносить старый тег [`v0.1.0`](https://github.com/vamidojo/ai-for-developers-project-386/releases/tag/v0.1.0) и открытый [релизный PR `386#24`](https://github.com/vamidojo/ai-for-developers-project-386/pull/24); не включать автослияние. |

### Трекер и происхождение решений
В `docs/agents/issue-tracker.md` сменить активную цель на `vamidojo/ai-for-developers-project-387`: URL и явный `--repo` во всех примерах команд. Проверить `AGENTS.md`, навыки и инструкции триажа на устаревшие **активные** цели; не заменять `386` глобально. В разделе «Что перенесено из первого проекта» в README дать ссылку на зафиксированный снимок, [спецификацию MVP `386#11`](https://github.com/vamidojo/ai-for-developers-project-386/issues/11), [карту решений `386#1`](https://github.com/vamidojo/ai-for-developers-project-386/issues/1), исходные тикеты реализации `386#12`–`386#19`, [PR MVP `386#20`](https://github.com/vamidojo/ai-for-developers-project-386/pull/20) и [Docker-тикет `386#22`](https://github.com/vamidojo/ai-for-developers-project-386/issues/22). Из этого раздела ссылаться на перенесённые ADR, а для файлов первого проекта, которые остаются только там, использовать ссылки на исходный SHA. В частности, заменить относительную ссылку на `docs/steps/02-scaffolding.md` ссылкой на этот файл в снимке `386`; `.scratch/`, старые учебные шаги, `.junie/plans/`, локальные артефакты и дубликаты тикетов не переносить. Проверить относительные ссылки в копируемых документах и превратить голые исторические `#N` в ссылки на `386`, где они могут быть поняты как номера `387`.

### Связи компонентов
```mermaid
graph LR
T[TypeSpec] --> O[OpenAPI]
O --> S[TypeScript SDK]
O --> K[Контрактные тесты FastAPI]
S --> F[React и Vite]
F --> B[FastAPI]
A[CI приложения] --> P[Playwright с Vite и FastAPI]
A --> D[Docker build и smoke]
H[Проверка Хекслета] --> R[Результат в 387]
```

# Приёмка

- Из чистого окружения выполнить `mise install`, `mise run install`, `mise run gen:check` и `mise run check`. Генерация не должна менять OpenAPI/SDK; CI должен пройти Ruff, ESLint/Prettier, mypy/tsc, pytest/Schemathesis, Vitest, Playwright и сборку Vite.
- Разобрать исходный E2E-сбой: запросить лог при наличии доступа или повторить `mise run check` в Linux/Chromium и отдельно `mise run test:e2e` несколько раз. При воспроизведении устранить подтверждённую причину, не отключая сценарий бронирования, не подменяя backend моками и не зачисляя удаление дубля как исправление теста. Если сбой не воспроизведён и лог недоступен, явно указать это.
- Выполнить `docker build -t call-calendar:local .` и `bash scripts/docker-smoke.sh call-calendar:local`: страницы, `/api/health`, API типов встреч, `404` неизвестного API и поддержка стандартного/переопределённого `PORT`. В README указать `mise run dev` с `http://localhost:5173/`, а также Docker-запуск `docker run --rm -p 10000:10000 call-calendar:local`. Повторно проверить Render и указать его только как демо исходного проекта, если доступно.
- Проверить неизменность файлов Хекслета, отсутствие секретов и работающие исторические ссылки. Проверить активную цель трекера без создания пробных issues и убедиться, что релизный job не запустится без opt-in.
- Только после разрешённого push подтвердить зелёные `ci` и `hexlet-check` по SHA в `387`. Проверить наличие `HEXLET_ID` в настройках `387` без чтения или вывода значения; при отсутствии либо недоступности проверок Хекслета зафиксировать блокер, не менять workflow и не считать локальный прогон заменой.

# Delivery Steps

### ✓ Step 1: Перенести приложение и контракт
Приложение запускается локально из `387`, а контракт и генерируемый клиент совпадают со снимком `386`.
- Перенести `frontend/`, `backend/`, `api/`, lock-файлы, `mise.toml`, `hk.pkl`, `.gitignore` и `scripts/check-generated.sh`.
- Проверить установку из lock-файлов, запуск приложения, генерацию без расхождений и тесты frontend/backend.

### ✓ Step 2: Перенести контейнер и собрать единый CI
Один workflow приложения проверяет весь стек, включая реальный браузерный сценарий и Docker, независимо от проверки Хекслета.
- Перенести `Dockerfile`, `.dockerignore`, Docker-скрипты и `ci.yml`; не изменять `hexlet-check.yml` и не переносить дубль `e2e.yml`.
- Повторить полный прогон и Playwright отдельно, разобрать воспроизводимые падения и проверить Docker smoke.

### ✓ Step 3: Настроить навыки, трекер и ссылки
Агенты работают с трекером `387`, а происхождение спецификации, тикетов и решений остаётся прослеживаемым.
- Перенести `AGENTS.md`, `GLOSSARY.md`, `docs/agents/`, `docs/adr/`, `.junie/skills/`, `skills-lock.json` и проверенный конфиг MCP без секретов.
- Обновить активный трекер и проверить исторические ссылки. Дополнить существующий README происхождением проекта, проверенными командами запуска и ссылкой на доступное старое демо.

### ! Step 4: Перенести релизную схему и подтвердить проверки
Релизная политика сохранена без запуска выпуска на импорте; результаты проверок `387` подтверждены отдельно от `386`.
- Перенести workflow и конфиги release-please с явным opt-in; сохранить changelog и базовую версию без импорта тегов и PR.
- После разрешённой публикации проверить статусы `ci` и `hexlet-check` в `387` и зафиксировать ссылки на прогоны либо конкретные блокеры.