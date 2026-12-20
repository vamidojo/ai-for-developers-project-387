# Инструкции проекта

## Структура

- `api/` — TypeSpec-контракт и его артефакты: `generated/openapi.yaml` и SDK в `frontend/src/api/generated/`.
- `backend/` — FastAPI, точка создания приложения `backend.app:create_app`; код разделён на `api/`, `application/` и `storage/`.
- `frontend/` — React-приложение на Vite; страницы находятся в `src/pages/`, сгенерированный API SDK — в `src/api/generated/`; в режиме разработки Vite проксирует `/api` на backend.
- `scripts/check-generated.sh` — проверка генерации API, вызываемая задачей `gen:check`.

## Команды

Версии инструментов закреплены в `mise.toml`. Команды выполняются из корня репозитория.

| Команда | Назначение |
|---|---|
| `mise install && mise run install` | Установить инструменты и зависимости backend, API, frontend и git-хуки. |
| `mise run dev` | Запустить backend на `:8000` и frontend на `:5173` как daemons. |
| `mise daemons status` / `mise daemons stop` | Проверить состояние или остановить daemons. |
| `mise run gen` | Сгенерировать OpenAPI и TypeScript SDK из TypeSpec. |
| `mise run test` | Запустить backend-, frontend- и Playwright E2E-тесты. |
| `mise run test:e2e` | Запустить браузерный сценарий с настоящими FastAPI и Vite процессами. |
| `mise run lint` | Проверить backend через Ruff, frontend через ESLint и Prettier. |
| `mise run format` | Автоматически исправить форматирование backend и frontend. |
| `mise run check` | Выполнить `gen:check`, lint, проверку типов, тесты и production-сборку. |
| [Инструкция контейнерного запуска](README.md#контейнерный-запуск) | Канонические команды сборки, запуска и проверки production-образа, включая пользовательский `PORT`. |

Перед завершением работы обязательно запустите `mise run check`.

## Правила проекта

- Источник истины для API — `api/main.tsp`. `mise run gen` генерирует `api/generated/openapi.yaml` через TypeSpec и TypeScript SDK (`typescript-fetch`) в `frontend/src/api/generated/` из OpenAPI; версии генераторов закреплены lock-файлами. Не редактируйте эти артефакты вручную: после изменения контракта запускайте `mise run gen` и включайте оба пути в тот же набор изменений. `mise run check` выполняет `gen:check`, повторно генерирует артефакты и проверяет отсутствие расхождений; CI запускает эту проверку.
- Все frontend-вызовы контрактного API выполняйте через сгенерированный SDK в `frontend/src/api/generated/`; не создавайте параллельный вручную написанный клиент.
- Playwright E2E-сценарии должны запускать frontend и настоящий FastAPI backend. Не подменяйте запросы и ответы API бронирования.
- Backend реализуется вручную по контракту; соответствие проверяется тестами Schemathesis (см. [ADR 0001](docs/adr/0001-hand-written-backend-against-contract.md)).
- Используйте формат [Conventional Commits](https://www.conventionalcommits.org/), например `feat: add health endpoint` или `fix(api)!: change response contract`. Формат сообщения проверяет git-хук `commit-msg`. Каждый коммит реализации должен содержать номер соответствующего GitHub Issue, например `feat(booking): implement slot reservation (#12)`.
- Не изменяйте и не переименовывайте `.github/workflows/hexlet-check.yml`.
- Реализован MVP бронирования по согласованной спецификации; не добавляйте бизнес-функциональность вне согласованных этапов. При изменении хранения бронирований соблюдайте ограничения по одному процессу и атомарности, описанные в [README](README.md#архитектурные-принципы).
- В PR ориентируйтесь на [шаблон](.github/pull_request_template.md) и заполняйте проверенный head SHA, доказательства, риск и откат. Автоматическое ревью только читает и не одобряет/мержит PR; комментарий ревью сам по себе не разрешает правки. В GitHub-автоматизации правка той же ветки допустима лишь по явной команде доверенного владельца `/junie fix <указание>`; не создавайте эту команду от имени пользователя. Не меняйте workflows и настройки агента автоматическим исправлением. Сверяйте браузерный артефакт с текущим SHA; решение о merge принимает человек, CI остаётся обязательным.
- Реализация Issue по спецификации запускается только явной командой доверенного владельца `/junie /implement-spec #N` после отдельного согласования спецификации и тикетов. Этот маршрут получает только подготовленный Issue-контекст; модель может изменять код и запускать разрешённые проверки, но не получает `GITHUB_TOKEN`, `AGENT_GITHUB_TOKEN` или MCP-инструменты. После полного `mise run check` доверенный publisher создаёт Conventional Commit с номером тикета, отправляет новую ветку и создаёт draft PR через `AGENT_GITHUB_TOKEN`; решение о merge остаётся за человеком.
- `GITHUB_TOKEN` используется подготовительным шагом для чтения Issues, отдельными издателями для комментариев и изолированным издателем аудита для создания Issues. `AGENT_GITHUB_TOKEN` не передаётся модели; задайте его как fine-grained token одного репозитория с `Contents: read/write` и `Pull requests: write`, без `Actions` и `Workflows`, и проверьте реальные permissions вручную. Его имя пока находится среди repository secrets; перед live push перенесите его в environment `junie-pr-fix-push` и удалите repository-level копию. Не добавляйте credentials в `.junie/mcp/mcp.json`; автоматизированные запуски Junie отключают default MCP только для своей сессии.
- `.github/workflows/junie-audit.yml` — отдельный read-only сборщик, изолированный анализатор и publisher Issues. Сбор получает только `contents: read`, анализатор — `permissions: {}` и `JUNIE_API_KEY` из environment `junie-audit`, publisher — встроенный `GITHUB_TOKEN` как `GH_TOKEN` только для шага с `contents: read` и `issues: write`. Не используйте `AGENT_GITHUB_TOKEN`; созданный audit Issue не разрешает изменять код, создавать ветку или PR.

## Agent skills

### Issue tracker

Новые задачи ведутся в GitHub Issues репозитория `vamidojo/ai-for-developers-project-387`. См. [правила работы с трекером](docs/agents/issue-tracker.md).

### Triage labels

Используйте [стандартные метки Matt Pocock Skills](docs/agents/triage-labels.md).

### Domain docs

Один доменный контекст: `GLOSSARY.md` в корне и решения в `docs/adr/`. См. [правила работы с доменной документацией](docs/agents/domain.md).
