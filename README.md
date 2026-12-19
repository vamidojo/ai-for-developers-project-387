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

## Агентная разработка

Инструкции для агентов находятся в [AGENTS.md](AGENTS.md). Конфигурация Skills и трекера задач находится в [docs/agents/](docs/agents/). Словарь предметной области — в [GLOSSARY.md](GLOSSARY.md), архитектурные решения — в [docs/adr/](docs/adr/).

Новые спецификации и тикеты создаются в [GitHub Issues текущего репозитория](https://github.com/vamidojo/ai-for-developers-project-387/issues) по [правилам трекера](docs/agents/issue-tracker.md). Ссылки на решения первого проекта сохранены:

- [Спецификация MVP (`386#11`)](https://github.com/vamidojo/ai-for-developers-project-386/issues/11), [карта решений (`386#1`)](https://github.com/vamidojo/ai-for-developers-project-386/issues/1) и [архитектурные решения](docs/adr/).
- Тикеты реализации: [`386#12`](https://github.com/vamidojo/ai-for-developers-project-386/issues/12), [`386#13`](https://github.com/vamidojo/ai-for-developers-project-386/issues/13), [`386#14`](https://github.com/vamidojo/ai-for-developers-project-386/issues/14), [`386#15`](https://github.com/vamidojo/ai-for-developers-project-386/issues/15), [`386#16`](https://github.com/vamidojo/ai-for-developers-project-386/issues/16), [`386#17`](https://github.com/vamidojo/ai-for-developers-project-386/issues/17), [`386#18`](https://github.com/vamidojo/ai-for-developers-project-386/issues/18), [`386#19`](https://github.com/vamidojo/ai-for-developers-project-386/issues/19).
- [PR с реализацией MVP (`386#20`)](https://github.com/vamidojo/ai-for-developers-project-386/pull/20) и [задача по Docker (`386#22`)](https://github.com/vamidojo/ai-for-developers-project-386/issues/22).

Release Please перенесён с базовой версией `0.1.0`, но не выпускает релизы без переменной репозитория `ENABLE_RELEASE_PLEASE=true`. Включение согласовывается отдельно после проверки отсчёта версий без старых тегов и разрешения GitHub Actions создавать pull requests.

---

<details>
<summary>Автоматические тесты Хекслета</summary>

Тесты запускаются на каждый коммит. За запуск отвечает файл `.github/workflows/hexlet-check.yml` — не удаляйте и не переименовывайте ни его, ни репозиторий.

</details>

## О Хекслете

[Хекслет](https://ru.hexlet.io/) — школа программирования: авторские программы обучения с практикой, поддержкой наставников и реальными проектами, которые остаются в резюме. Этот репозиторий — один из таких проектов.
