# Автоматизация агентной разработки


[![hexlet-check](https://github.com/vamidojo/ai-for-developers-project-387/actions/workflows/hexlet-check.yml/badge.svg)](https://github.com/vamidojo/ai-for-developers-project-387/actions)

Учебный проект курса «ИИ для разработчиков» на Хекслете.

## Цель проекта

Автоматизация процесса разработки приложения с использованием ИИ-агентов, GitHub Issues, Pull Requests, GitHub Actions и инженерных Skills Мэтта Покока.

Автоматизируются следующие этапы:

- разбор пользовательских обращений;
- формирование спецификаций и тикетов;
- реализация согласованных задач;
- автоматическое ревью кода;
- доработка по замечаниям;
- регулярный аудит приложения;
- контроль прав доступа и запусков автоматизации.

Окончательные решения по требованиям, рискам и объединению изменений принимает человек. Процесс описан в [задании курса](docs/steps/01-hexlet-task.md); агентные workflows вводятся поэтапно.

Учебный проект Хекслета: <https://ru.hexlet.io/programs/ai-for-developers>. Описание целевого процесса: <https://files.hexlet.app/a/2ipc5m>.

## Исходное приложение

В качестве основы используется приложение «Календарь звонков», реализованное в первом учебном проекте Хекслета.

Исходный репозиторий: <https://github.com/vamidojo/ai-for-developers-project-386>.

Исходная версия: коммит [`246a85169c4ff1d8036010123e2738604d61c51c`](https://github.com/vamidojo/ai-for-developers-project-386/commit/246a85169c4ff1d8036010123e2738604d61c51c), тег [`vBuild879313`](https://github.com/vamidojo/ai-for-developers-project-386/tree/vBuild879313). Исторический релиз [`v0.1.0`](https://github.com/vamidojo/ai-for-developers-project-386/releases/tag/v0.1.0) относится к более раннему коммиту; теги первого проекта не импортированы в этот репозиторий.

## Стек

- React, TypeScript, Vite и Playwright.
- Python, FastAPI, uv, pytest и Schemathesis.
- TypeSpec → OpenAPI → сгенерированный TypeScript SDK.
- `mise` для локальных задач, Docker для запуска собранного приложения.

## Установка

Установите [mise](https://mise.jdx.dev/getting-started.html), затем выполните:

```bash
git clone https://github.com/vamidojo/ai-for-developers-project-387.git
cd ai-for-developers-project-387
mise install
mise run install
```

## Запуск приложения

### Опубликованное приложение

[Публичное демо первого проекта на Render](https://call-calendar-u4up.onrender.com/). Это проверенная публикация исходного проекта, а не развёртывание текущего репозитория.

### Локальный запуск через Docker

Из корня репозитория соберите образ и запустите контейнер:

```bash
docker build -t meeting-scheduler .
docker run --rm -e PORT=8080 -p 8080:8080 meeting-scheduler
```

Приложение доступно по адресу <http://localhost:8080/>. Дополнительные сведения о контейнере и архитектурных ограничениях приведены в разделах [контейнерного запуска](#контейнерный-запуск) и [архитектурных принципов](#архитектурные-принципы).

### Локальная разработка

После [установки проекта](#установка) запустите `mise run dev` и откройте <http://localhost:5173/>. Страница `/owner` позволяет создать тип встречи, а на `/booking` гость выбирает время и бронирует звонок. Для остановки выполните `mise daemons stop`.

## Проверки

Установите Chromium для Playwright и запустите полный набор проверок:

```bash
mise exec -- npm --prefix frontend exec -- playwright install chromium
mise run check
```

### Контейнерный запуск

Для запуска на порту по умолчанию:

```bash
docker build -t call-calendar:local .
docker run --rm -p 10000:10000 call-calendar:local
```

Главная страница: <http://localhost:10000/>. Команда `bash scripts/docker-smoke.sh call-calendar:local` автоматически запускает контейнеры и проверяет стандартный и пользовательский порты.

### Архитектурные принципы

В контейнере один процесс FastAPI/Uvicorn обслуживает API и собранный интерфейс. Бронирования хранятся в памяти и теряются при перезапуске. Один процесс и атомарная проверка занятости при записи защищают от двойного бронирования; для нескольких процессов потребуется общее хранилище с такой же гарантией.

При бронировании гость может добавить публичную заметку (до 500 символов после обрезки пробелов); не указывайте в ней конфиденциальные данные. Заметка отображается у соответствующей предстоящей встречи на странице владельца `/owner` и, как и бронирование, хранится только в памяти.

## Агентная разработка

Инструкции для агентов находятся в [AGENTS.md](AGENTS.md). Конфигурация Skills и трекера задач находится в [docs/agents/](docs/agents/). Словарь предметной области — в [GLOSSARY.md](GLOSSARY.md), архитектурные решения — в [docs/adr/](docs/adr/).

Новые спецификации и тикеты создаются в [GitHub Issues текущего репозитория](https://github.com/vamidojo/ai-for-developers-project-387/issues) по [правилам трекера](docs/agents/issue-tracker.md). Ссылки на решения первого проекта сохранены:

- [Спецификация MVP (`386#11`)](https://github.com/vamidojo/ai-for-developers-project-386/issues/11), [карта решений (`386#1`)](https://github.com/vamidojo/ai-for-developers-project-386/issues/1) и [архитектурные решения](docs/adr/).
- Тикеты реализации: [`386#12`](https://github.com/vamidojo/ai-for-developers-project-386/issues/12), [`386#13`](https://github.com/vamidojo/ai-for-developers-project-386/issues/13), [`386#14`](https://github.com/vamidojo/ai-for-developers-project-386/issues/14), [`386#15`](https://github.com/vamidojo/ai-for-developers-project-386/issues/15), [`386#16`](https://github.com/vamidojo/ai-for-developers-project-386/issues/16), [`386#17`](https://github.com/vamidojo/ai-for-developers-project-386/issues/17), [`386#18`](https://github.com/vamidojo/ai-for-developers-project-386/issues/18), [`386#19`](https://github.com/vamidojo/ai-for-developers-project-386/issues/19).
- [PR с реализацией MVP (`386#20`)](https://github.com/vamidojo/ai-for-developers-project-386/pull/20) и [задача по Docker (`386#22`)](https://github.com/vamidojo/ai-for-developers-project-386/issues/22).

### Junie в GitHub Actions

Issue-процесс `triage → to-spec → to-tickets → implement-spec` сохраняется без изменения своих требований к подтверждению человеком:

- [`junie.yml`](.github/workflows/junie.yml) обрабатывает команды `/junie` в Issues только от владельца `vamidojo`; доступны `/junie /triage`, `/junie /to-spec`, `/junie /to-tickets` и `/junie /implement-spec #N`. Для совместимости распознаётся и точная формулировка `/junie Запусти скилл implement-spec для согласованной спецификации #N и связанных с ней тикетов.`; в ней также допустим URL Issue этого репозитория вместо `#N` и перенос строки перед словом `спецификации`.
- [`junie-triage.yml`](.github/workflows/junie-triage.yml) делает предварительный разбор новых Issues от доверенных участников (`OWNER`, `MEMBER`, `COLLABORATOR`), задаёт вопросы и пропускает ботов, внешних авторов, классифицированные Issues, спецификации и тикеты.
- Triage и обычный анализ остаются read-only. Причина прежнего отказа implement-spec была в том, что неизвестная команда попадала в общий prompt с прямым запретом менять код; GitHub credentials там намеренно отсутствовали. Теперь gate повторно проверяет живой комментарий владельца, его предыдущее согласование, открытую спецификацию `ready-for-agent`, связанные открытые тикеты и их блокирующие задачи.
- Для `implement-spec` Junie получает подготовленные тексты Issues как данные, рабочий checkout `main` и временный allowlist для редактирования кода и запуска разрешённых `mise` проверок. Этот job не получает `GITHUB_TOKEN` или `AGENT_GITHUB_TOKEN`; проектные MCP отключены флагом `--mcp-default-locations false`. Workflows, `.junie`, `AGENTS.md`, `REVIEW.md` и скрипты автоматизации не входят в допустимые изменения. Junie не коммитит и не отправляет ветки.
- Отчёт `implement-spec` Junie записывает в отдельный UTF-8 JSON-файл `report.json` во временном каталоге checkout; workflow проверяет ровно непустые строковые поля `summary`, `risk` и `rollback`, ограничивает размер файла 64 КиБ и не использует финальный stdout. Каталог удаляется до сбора patch; если Junie добавил его файлы в Git index, экспорт patch отклоняется. При ошибке ищите в логе `Junie implementation report ...`: диагностика указывает категорию (например, отсутствующий/нечитаемый файл, неверный UTF-8 или JSON, схема, тип/размер поля), не выводя содержимое отчёта, значения или имена неизвестных ключей.
- После работы модели отдельный job применяет ограниченный patch к сохранённому base SHA, запускает `mise run check` и собирает Docker-образ без секретов. Только прошедший проверку patch отдельный publisher коммитит в новую ветку без force push и создаёт draft PR; сообщение Conventional Commit содержит номер тикета. Человек проверяет PR и решает, когда его объединять.
- `GITHUB_TOKEN` с `issues: read` используется для перечитывания Issues и тикетов; `issues: write` — только для комментариев и отчёта. `AGENT_GITHUB_TOKEN` используется только publisher для push и создания PR; требуемый fine-grained token одного репозитория — `Contents: read/write` и `Pull requests: write`, без `Actions` и `Workflows`.
- GitHub environments `junie-review`, `junie-pr-fix-agent` и `junie-pr-fix-push` настроены с deployment branch policy только для `main`. По состоянию на проверку имена `AGENT_GITHUB_TOKEN` и `JUNIE_API_KEY` существуют только как repository secrets; environments пока не содержат секретов. Перед включением автоматической публикации перенесите `AGENT_GITHUB_TOKEN` в environment `junie-pr-fix-push` и удалите repository-level копию; проверьте его реальные fine-grained permissions в GitHub UI. Не удаляйте repository-level `JUNIE_API_KEY`, пока не перенесёте его и не настроите все существующие Issue jobs — иначе triage и интерактивный анализ перестанут работать. Значения секретов через API не читаются и не раскрывались.

#### Автоматическое ревью PR

- [`junie-review.yml`](.github/workflows/junie-review.yml) принимает `opened`, `synchronize` и `reopened` без секретов, а [`junie-review-run.yml`](.github/workflows/junie-review-run.yml) из `main` через GitHub API повторно проверяет workflow, репозиторий, PR, автора и актуальный head SHA. Fork не получает ключ модели. По умолчанию ревью допускает `vamidojo`; настройте переменную `JUNIE_REVIEW_TRUSTED_AUTHORS` списком логинов и/или стабильных идентификаторов вида `id:123`. Явно добавляйте разрешённую учётную запись автоматизации; тип автора `Bot` сам по себе не является причиной отказа.
- Критерии предметного ревью находятся в [`REVIEW.md`](REVIEW.md). Публикатор принимает только замечания, привязанные к изменённому файлу и строке diff, сам добавляет PR, SHA и ссылку на запуск. При отсутствии подтверждённых дефектов это указывается явно; недоступные согласования, неполные доказательства и ещё выполняющиеся проверки помечаются отдельно. Ревью не заменяет линтер/CI, не исправляет файлы, не одобряет и не мержит PR. Используйте [шаблон PR](.github/pull_request_template.md), чтобы связать Issue, спецификацию, тикеты, человеческое согласование, результаты проверок, SHA, риск и откат.

#### Правки по команде владельца

- Общий комментарий к PR или опубликованный комментарий непосредственно в строке diff может запросить правку только явной командой `/junie fix <указание>` от доверенного **не-bot** автора. Настройте `JUNIE_PR_FIX_TRUSTED_AUTHORS` (по умолчанию `vamidojo`). В Files changed отправьте inline-комментарий через `Add single comment` или `Submit review`: комментарии в ещё не отправленном Pending review не создают событие GitHub Actions. Доверенный обработчик повторно читает комментарий и PR через API, отклоняет изменённый комментарий, повтор доставки, fork, закрытый PR и inline-позицию не на текущем head; для inline запуска он также связывает ref/SHA workflow с текущей веткой PR и сверяет автора события с автором команды. Сам комментарий ревьюера не запускает исправление.
- На каждый PR допускаются не более трёх зарезервированных вызовов Junie, общих для обоих видов комментариев. Один concurrency-lock на PR удерживается от проверки истории до завершения модели, поэтому параллельные общие и построчные комментарии не могут одновременно занять последний слот. Запущенный шаг `Record PR fix reservation` — точка расхода слота: отмена или timeout после неё учитываются, как и новый `run_attempt` при Re-run; повтор доставки без новой попытки не учитывается повторно. До этой точки модель не вызывается.
- Бюджет читается из истории доверенных GitHub Actions runs/jobs, включая каждый `run_attempt`, а не из комментариев или данных, доступных агенту. Храните историю запусков минимум 90 дней; резервирующие артефакты также хранятся 90 дней для аудита. Запрос к PR старше срока истории или запрос при недоступной/неполной истории завершается fail-closed без модели. После трёх резервирований четвёртый запрос получает `limit_exhausted` без вызова модели. При остановке публикуется причина `limit_exhausted`, `timeout`, `infra` или `agent_failed`, проверенный SHA и ссылка на логи именно этой попытки; статусный артефакт привязан к `run_id` и `run_attempt`.
- Junie получает только контекст и тексты изменённых файлов как данные — без checkout PR и GitHub-токена. Проверка результата разрешает менять только существующие текстовые файлы, уже затронутые PR; workflows, `AGENTS.md`, `.junie` и сам helper автоматизации защищены. Применение и обычный коммит выполняются отдельными jobs на зафиксированном SHA, с повторной проверкой head перед публикацией; push не использует force. Только push-job получает `AGENT_GITHUB_TOKEN`; он должен быть fine-grained токеном одного репозитория с `Contents: read/write`, без разрешений `Actions` или `Workflows`. Историю бюджета читает отдельный `GITHUB_TOKEN` с `actions: read`; права записи этого токена не расширяются. Решение о merge остаётся за человеком.

#### Независимая браузерная проверка

- [`pr-browser-check.yml`](.github/workflows/pr-browser-check.yml) запускает существующий `mise run test:e2e`-сценарий Playwright на точном `github.event.pull_request.head.sha`, сверяет его с `git rev-parse HEAD` и сохраняет HTML-отчёт и trace (`--trace on`). Конфигурация поднимает настоящие FastAPI и Vite; API бронирования не подменяется.
- Артефакт `pr-browser-<PR>-<SHA>` содержит ожидаемый/фактический SHA, этап и результат, ссылку на запуск, HTML-отчёт и трассы, если тест стартовал; загрузка настроена и для успеха, и для сбоя. Раннер без секретов, с правом только `contents: read`, без общего кэша с привилегированными jobs. Артефакт не исполняется и не передаётся ревьюеру. Человек сверяет SHA с текущим head и использует обычный обязательный CI как отдельное доказательство; это не автоматическое разрешение на merge.

#### Настройка Actions и подтверждение

- Сохраните repository secret `JUNIE_API_KEY` для существующих Issue-workflows; добавьте его копии в environments `junie-review` и `junie-pr-fix-agent`. Создайте environment `junie-pr-fix-push` и поместите `AGENT_GITHUB_TOKEN` только туда. Ограничьте все три environments deployments веткой `main`; настройки environments/secrets проверьте до включения workflows. Browser workflow не использует секреты, а fork не должен получать секрет модели или токен записи.
- Ревьюер выполняет финальную проверку SHA анонимным GET к публичному GitHub API, поэтому при закрытом репозитории, недоступном API или исчерпании лимита запрос завершается fail-closed без вызова модели.
- Junie CLI закреплён на версии `26.12.2` и модели `gpt-6.1-terra`; секреты используются только в соответствующих jobs. Release Please, `ci.yml`, `hexlet-check.yml` и цепочка TypeSpec → OpenAPI → SDK не изменены.
- До подключения workflows в `main` и настройки environments реальные прогоны GitHub, отмена старого ревью и артефакты на success/failure не подтверждены. После настройки проверьте их на учебном PR и внесите ссылки на прогоны в PR-шаблон.

`/junie /to-spec` и `/junie /to-tickets` публикуют только черновик-комментарий. План не считается согласованным автоматически: после проверки владельцем отправьте отдельный комментарий `/junie approve spec` или `/junie approve tickets`; только тогда workflow создаст Issue(ы) с меткой `ready-for-agent`.

Для проекта используется закреплённый Junie CLI в headless-режиме, а не действие, создающее PR. Для Issue/PR-агентов и аудита проектные и пользовательские MCP отключаются только в конкретном CLI-вызове; workflows не меняют `.junie/mcp/mcp.json`. OpenCode-конфигурация и `opencode.json` не используются. Права и границы задаются GitHub jobs/environments, проверяемым Python gate и ограниченным форматом результата.

Источники: [Junie headless mode](https://junie.jetbrains.com/docs/junie-headless.html), [Junie Action Allowlist](https://junie.jetbrains.com/docs/action-allowlist-junie-cli.html), [workflow_run](https://docs.github.com/actions/using-workflows/events-that-trigger-workflows#workflow_run), [permissions](https://docs.github.com/actions/using-workflows/workflow-syntax-for-github-actions#permissions), [GitHub environments and secrets](https://docs.github.com/en/actions/security-for-github-actions/security-guides/using-secrets-in-github-actions), [upload-artifact](https://github.com/actions/upload-artifact), [Playwright CLI](https://playwright.dev/docs/test-cli).

## Регулярный аудит приложения

[`junie-audit.yml`](.github/workflows/junie-audit.yml) проверяет доступность интерфейса «Календаря звонков» для пользователей (например, наличие альтернативного текста у изображений и доступных имён у кнопок и ссылок) и заводит отдельный Issue для каждой новой подтверждённой находки. Аудит использует Lighthouse CI `0.18.0`, Chrome for Testing `159.0.8154.112` и Junie CLI `26.12.2` (сборка `4327.8`) в неинтерактивном режиме с моделью `gpt-6.1-terra`. Версии инструментов закреплены в workflow и [lockfile](scripts/audit/package-lock.json).

Аудит запланирован ежедневно на `03:17 UTC` (`17 3 * * *`). Для ручного запуска откройте [Actions → Junie Lighthouse audit](https://github.com/vamidojo/ai-for-developers-project-387/actions/workflows/junie-audit.yml), нажмите **Run workflow**, выберите `main` и режим:

- `live` — реальная проверка `/` и `/booking`, по три измерения на страницу. Аудит не бронирует встречи и не открывает `/owner`. Расписание всегда использует `live`.
- `demo` — проверка анализа и публикации на [фиксированных синтетических данных](scripts/audit/fixtures/hexlet-demo.json), без обращения к приложению и без `APP_URL`. Issue помечается `[УЧЕБНОЕ]` в заголовке и теле; это не дефект приложения.

Для `live` задайте `APP_URL` в **Settings → Secrets and variables → Actions → Variables**: это публичный HTTPS origin приложения, например `https://calendar.example.com`, без пути, учётных данных, параметров запроса и фрагмента. Для обоих режимов настройте environment `junie-audit` в **Settings → Environments**, ограничьте его веткой `main` и добавьте в него секрет `JUNIE_API_KEY`.

Сбор Lighthouse работает без секретов, с `contents: read`. Junie получает только проверенную JSON-выжимку, работает в отдельном job без checkout приложения, GitHub-токенов и прав GitHub (`permissions: {}`). Он не меняет код, не создаёт ветки, PR или Issues. Измерения и вывод Junie перепроверяет отдельный публикатор (`contents: read`, `issues: write`); встроенный `GITHUB_TOKEN` передаётся как `GH_TOKEN` только шагу публикации. `AGENT_GITHUB_TOKEN` не используется. Созданный Issue не разрешает реализацию.

Перед созданием Issue публикатор постранично проверяет открытые и закрытые задачи по маркеру в теле. Маркер зависит от режима, окружения (`APP_URL` в `live`, `hexlet-demo` в `demo`), пути страницы и идентификатора проверки Lighthouse, а не от заголовка. Известный Issue попадает в сводку без комментариев, обновления или переоткрытия. Запуски не публикуют задачи параллельно.

В **Summary** каждого прогона находится итог, а в **Artifacts** на 14 дней сохраняются `junie-audit-collection-*` (Lighthouse JSON/HTML при наличии и `collection.json`), `junie-audit-analysis-*` (`analysis.json`, если анализ запускался) и `junie-audit-outcome-*` (`outcome.json`). Сводка различает проверку без находок, известные находки, создание Issues, отсутствие данных и ошибки анализа или публикации. Недоступность приложения или неполный набор измерений не считается чистой проверкой и блокирует создание Issues.

Локальные тесты классификации, анализа и дедупликации: `mise exec -- python -m unittest scripts.tests.test_junie_audit_workflow`. Чтобы приостановить расписание, отключите workflow в GitHub Actions; это остановит и ручные запуски.

### Фактические результаты GitHub Actions

В доступной истории на 20 декабря 2026 года (21:25 UTC) были два ручных запуска `live` из `main`. Запусков по расписанию и запусков `demo` в истории на момент проверки не было.

| Прогон | Что подтвердилось |
| --- | --- |
| [Первый `live`, № 1](https://github.com/vamidojo/ai-for-developers-project-387/actions/runs/50680848264) | Установка Chrome завершилась ошибкой до запуска Lighthouse. В [`outcome.json`](https://github.com/vamidojo/ai-for-developers-project-387/actions/runs/50680848264/artifacts/17388056823) — `collection_unavailable`, Issues не созданы. Это отсутствие данных, а не отсутствие проблем. |
| [Повторный `live`, № 2](https://github.com/vamidojo/ai-for-developers-project-387/actions/runs/50681518577) | После исправления проверки версии Chrome получены [шесть измерений: по три на `/` и `/booking`](https://github.com/vamidojo/ai-for-developers-project-387/actions/runs/50681518577/artifacts/17388162849). В [`outcome.json`](https://github.com/vamidojo/ai-for-developers-project-387/actions/runs/50681518577/artifacts/17388327544) — `clean`: подтверждённых находок в заданном наборе проверок нет, Issues не созданы. |

**Созданный Issue и проверка дубликатов:** ссылки на учебные прогоны и созданный Issue пока нет. Шаг создания Issues был пропущен в обоих `live`-прогонах, поэтому отсутствие новых задач в повторном `live` не подтверждает дедупликацию. Для проверки нужны два ручных `demo`-запуска: в `outcome.json` первого ожидается `issues_created`, а в `outcome.json` второго — `known_findings` со ссылкой на тот же Issue и без новой задачи.

### Что показала настройка аудита

Удалось автоматизировать сбор замеров, анализ и сохранение итогов даже без находок; создание задач для подтверждённых проблем проверили локально. В инструкциях Junie уточнили, что опираться можно только на проверенную выжимку Lighthouse, нельзя додумывать причины, а предлагать действия можно только для уже подтверждённых измерениями кандидатов.

Чтобы не выдавать Junie права на запись, поиск и создание Issues вынесли в отдельный шаг публикатора с `issues: write`; отказа в правах в двух проверенных прогонах не наблюдалось. Первый запуск остановился на проверке версии Chrome: после перехода от сравнения всей строки `chrome --version` к проверке номера версии следующий запуск собрал все шесть замеров. При проверке GitHub API также обнаружился другой формат ссылки на следующую страницу, поэтому добавили обработку курсора и регрессионный тест.

В локальном тесте закрытый и переименованный Issue на второй странице распознавался по маркеру: публикатор возвращал его номер и не отправлял запрос на создание новой задачи. Сквозная проверка через два запуска `demo` пока не выполнена. Решение о реализации осталось за человеком: замеры подтверждают симптом, но не определяют приоритет и не доказывают причину, поэтому Issue — повод для разбора, а не разрешение менять код или открывать PR.

## Выпуск релизов

Release Please перенесён с базовой версией `0.1.0`, но не выпускает релизы без переменной репозитория `ENABLE_RELEASE_PLEASE=true`. Включение согласовывается отдельно после проверки отсчёта версий без старых тегов и разрешения GitHub Actions создавать pull requests.

---

<details>
<summary>Автоматические тесты Хекслета</summary>

Тесты запускаются на каждый коммит. За запуск отвечает файл `.github/workflows/hexlet-check.yml` — не удаляйте и не переименовывайте ни его, ни репозиторий.

</details>

## О Хекслете

[Хекслет](https://ru.hexlet.io/) — школа программирования: авторские программы обучения с практикой, поддержкой наставников и реальными проектами, которые остаются в резюме. Этот репозиторий — один из таких проектов.
