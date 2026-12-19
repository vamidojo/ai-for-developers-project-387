# Календарь звонков (продолжение)


[![hexlet-check](https://github.com/vamidojo/ai-for-developers-project-387/actions/workflows/hexlet-check.yml/badge.svg)](https://github.com/vamidojo/ai-for-developers-project-387/actions)

Во втором учебном проекте Хекслета мы переносим готовый «Календарь звонков» и учимся автоматизировать разработку вокруг него в GitHub Issues и Pull Requests. Разбор задач, реализация, ревью и регулярный аудит описаны в [задании курса](docs/steps/01-hexlet-task.md); новые агентные workflows появятся на следующих этапах.

Учебный проект Хекслета: https://ru.hexlet.io/programs/ai-for-developers
Как это должно работать: https://files.hexlet.app/a/2ipc5m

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

## Использование

[Публичное демо первого проекта на Render](https://call-calendar-u4up.onrender.com/) доступно; это не развёртывание `387`.

Для локальной разработки выполните `mise run dev` и откройте <http://localhost:5173/>. Страница `/owner` позволяет создать тип встречи, а на `/booking` гость выбирает время и бронирует звонок. Остановка: `mise daemons stop`.

Для полной локальной проверки установите Chromium и запустите:

```bash
mise exec -- npm --prefix frontend exec -- playwright install chromium
mise run check
```

### Контейнерный запуск

Из корня репозитория:

```bash
docker build -t call-calendar:local .
docker run --rm -p 10000:10000 call-calendar:local
```

Главная страница: <http://localhost:10000/>. Чтобы запустить контейнер на другом порту, выполните `docker run --rm -e PORT=8080 -p 8080:8080 call-calendar:local` и откройте <http://localhost:8080/>. Команда `bash scripts/docker-smoke.sh call-calendar:local` автоматически запускает контейнеры и проверяет оба варианта.

### Архитектурные принципы

В контейнере один процесс FastAPI/Uvicorn обслуживает API и собранный интерфейс. Бронирования хранятся в памяти и теряются при перезапуске. Один процесс и атомарная проверка занятости при записи защищают от двойного бронирования; для нескольких процессов потребуется общее хранилище с такой же гарантией.

## Что перенесено из первого проекта

Источник: [vamidojo/ai-for-developers-project-386](https://github.com/vamidojo/ai-for-developers-project-386), коммит [`246a85169c4ff1d8036010123e2738604d61c51c`](https://github.com/vamidojo/ai-for-developers-project-386/commit/246a85169c4ff1d8036010123e2738604d61c51c), тег [`vBuild879313`](https://github.com/vamidojo/ai-for-developers-project-386/tree/vBuild879313). Историческая версия [`v0.1.0`](https://github.com/vamidojo/ai-for-developers-project-386/releases/tag/v0.1.0) относится к более раннему коммиту; теги не импортированы в `387`.

- [Спецификация MVP (`386#11`)](https://github.com/vamidojo/ai-for-developers-project-386/issues/11), [карта решений (`386#1`)](https://github.com/vamidojo/ai-for-developers-project-386/issues/1) и [архитектурные решения](docs/adr/).
- Тикеты реализации: [`386#12`](https://github.com/vamidojo/ai-for-developers-project-386/issues/12), [`386#13`](https://github.com/vamidojo/ai-for-developers-project-386/issues/13), [`386#14`](https://github.com/vamidojo/ai-for-developers-project-386/issues/14), [`386#15`](https://github.com/vamidojo/ai-for-developers-project-386/issues/15), [`386#16`](https://github.com/vamidojo/ai-for-developers-project-386/issues/16), [`386#17`](https://github.com/vamidojo/ai-for-developers-project-386/issues/17), [`386#18`](https://github.com/vamidojo/ai-for-developers-project-386/issues/18), [`386#19`](https://github.com/vamidojo/ai-for-developers-project-386/issues/19).
- [PR с реализацией MVP (`386#20`)](https://github.com/vamidojo/ai-for-developers-project-386/pull/20) и [задача по Docker (`386#22`)](https://github.com/vamidojo/ai-for-developers-project-386/issues/22).

Новые спецификации и задачи публикуются только в [GitHub Issues проекта `387`](https://github.com/vamidojo/ai-for-developers-project-387/issues) по [правилам трекера](docs/agents/issue-tracker.md).

Release Please перенесён с базовой версией `0.1.0`, но не выпускает релизы без переменной репозитория `ENABLE_RELEASE_PLEASE=true`. Включение согласовывается отдельно после проверки отсчёта версий без старых тегов и разрешения GitHub Actions создавать pull requests.

---

<details>
<summary>Автоматические тесты Хекслета</summary>

Тесты запускаются на каждый коммит. За запуск отвечает файл `.github/workflows/hexlet-check.yml` — не удаляйте и не переименовывайте ни его, ни репозиторий.

</details>

## О Хекслете

[Хекслет](https://ru.hexlet.io/) — школа программирования: авторские программы обучения с практикой, поддержкой наставников и реальными проектами, которые остаются в резюме. Этот репозиторий — один из таких проектов.
