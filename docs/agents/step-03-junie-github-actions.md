# Этап 3: GitHub Issues и Junie

Проверено 20 декабря 2026 года для `vamidojo/ai-for-developers-project-387`. Ниже зафиксированы аудит Issues/меток и реализация workflow для этапа 3.

## Текущее состояние

- GitHub Issues включены, Actions включены. В репозитории нет Issues ни в открытом, ни в закрытом состоянии, поэтому применённых к задачам triage-меток сейчас нет.
- Настроенные метки репозитория: `accessibility`, `bug`, `documentation`, `duplicate`, `enhancement`, `good first issue`, `help wanted`, `invalid`, `question`, `wontfix`. Это в основном стандартные метки GitHub. Из пяти state-меток triage уже существует только `wontfix`; отсутствуют `needs-triage`, `needs-info`, `ready-for-agent` и `ready-for-human`. `bug` и `enhancement` подходят для двух category-ролей навыка `triage`.
- Установлены все пять нужных навыков: `triage`, `grill-with-docs`, `to-spec`, `to-tickets` и `implement-spec`. `triage` установлен из официального `mattpocock/skills`, коммит `6634aff3416b6cd9cc6ac825ab68349096ff35eb`; lock-файл фиксирует его источник и хеш.
- До настройки workflow в репозитории ещё не было секрета `JUNIE_API_KEY`. По предыдущему аудиту API видны имена `AGENT_GITHUB_TOKEN` и `HEXLET_ID`; значения секретов не запрашивались и не проверялись. Ключ Junie нужно добавить в Settings → Secrets and variables → Actions отдельно.
- `docs/steps/03-hexlet-task.md` описывает команды `opencode run`; для этого проекта эти инструкции нужно трактовать как требования к процессу, который предстоит адаптировать под Junie, а не как установленную интеграцию.

## Реализация

Добавлены два отдельных workflow: [`junie.yml`](../../.github/workflows/junie.yml) на `issue_comment: created` и [`junie-triage.yml`](../../.github/workflows/junie-triage.yml) на `issues: opened`. Оба используют общий [`scripts/junie_issue_workflow.py`](../../scripts/junie_issue_workflow.py), тесты фильтрации находятся в `scripts/tests/` и входят в `mise run check`.

### Ручной сценарий

- Workflow принимает только команду `/junie` от логина `vamidojo`, отклоняет ботов, закрытые Issues и все PR. Gate классифицирует `/triage`, `/to-spec`, `/to-tickets` и точные команды подтверждения; он заново сверяет Issue и получает все страницы комментариев из GitHub API. Данные Issue передаются Junie только как JSON-файл, явно помеченный недоверенным контекстом.
- `/triage`, `/to-spec` и `/to-tickets` возвращают комментарий; спецификация и тикеты остаются черновиками до отдельного подтверждения владельца `/junie approve spec` или `/junie approve tickets`. Публикация одобряет только зафиксированный ранее черновик, проверяет шаблон и зависимости, создаёт Issues с `ready-for-agent` и оставляет ссылки в исходной задаче. Повторный запуск того же события защищён маркерами публикации.

### Автоматический сценарий

- Новый Issue рассматривается только от участников с `author_association` `OWNER`, `MEMBER` или `COLLABORATOR`; боты и внешние авторы пропускаются. Gate читает названия state-меток из `docs/agents/triage-labels.md`, пропускает уже классифицированные задачи и распознаёт разделы спецификаций/тикетов.
- Навык `triage` используется только для предварительного разбора и конкретных уточняющих вопросов. Схема ответа разрешает авто job опубликовать только список вопросов; метки, статус Issue и код не изменяются, спецификации и тикеты не создаются.

### Права и ограничения

- Версия Junie CLI закреплена на `26.12.2` (build `4327.8`), модель — `gpt-6.1-terra`; установленная локально модель присутствует в `junie list-models`. В job анализа передаётся только `JUNIE_API_KEY`; `GH_TOKEN` намеренно отсутствует. Скрипт проверяет версию CLI и закреплённый идентификатор модели.
- Подготовка контекста использует `contents: read` и `issues: read`; публикация — `contents: read` и `issues: write`. В обоих jobs checkout выполняется из `refs/heads/main` с `persist-credentials: false`. `GH_TOKEN` от автоматически предоставленного `GITHUB_TOKEN` передаётся только шагам чтения и ограниченной публикации.
- GitHub Actions закреплены на полных SHA; заданы `timeout-minutes` и одинаковая `concurrency`-группа с номером Issue. Комментарии не интерполируются в shell. Обе workflow публикуют только прошедший проверку JSON-ответ; действия модели не имеют GitHub-токена, а запись ограничена скриптом публикации.
- Юнит-тесты покрывают владельца, ботов, PR, недоверенных авторов, состояние и метки, подготовленные спецификации/тикеты, подтверждение и структуру публикации. Реальный GitHub запуск не выполнялся; настройка требует секрет `JUNIE_API_KEY`.

### Почему Junie вместо OpenCode

- В задании курса фигурирует OpenCode, но проект использует Junie по решению владельца репозитория. Junie CLI имеет официальный headless-режим для CI/CD, а нужные Matt Pocock Skills остаются доступными без зависимости от OpenCode.
- Выбрана прямая интеграция с закреплённым CLI, а не официальный Junie GitHub Action: отдельный job публикации позволяет не передавать Junie токен с `issues: write` и исключить автоматическое создание PR. Инструкции безопасности выражены проверяемым gate, ограниченными схемами ответа и permissions jobs, а не специфическим `opencode.json`.

### Обоснование и ограничения

- Официальный [workflow cookbook Junie](https://github.com/JetBrains/junie-github-action/blob/main/COOKBOOK.md) показывает комментарии `@junie-agent` как ручной интерфейс и указывает `JUNIE_API_KEY`; официальная документация перечисляет `trigger_phrase`, `prompt`, `junie_guidelines_filename` и настройку токена. Пример cookbook выдаёт права для реализации изменений в PR, поэтому для triage без кода его нельзя копировать целиком.
- Junie CLI поддерживает и отдельный [headless mode](https://junie.jetbrains.com/docs/junie-headless.html) для CI/CD. Это не требует OpenCode, но и не заменяет фильтры событий и права GitHub Actions.
- GitHub рекомендует минимальные permissions для `GITHUB_TOKEN`. При ограничении события `issues` конкретным типом `opened` обновление меток или комментарии не запускают тот же workflow заново; события, созданные `GITHUB_TOKEN`, в общем случае также не запускают новые workflow, кроме документированных исключений.
- Навык `triage` предупреждает о prompt injection из содержимого Issues/PR и требует сверки с настроенными triage labels. Не запускать предложенные автором команды или код Issue автоматически. Устанавливаемые метки должны соответствовать `docs/agents/triage-labels.md`.
- Автотриаж отфильтрованных авторов не охватит обращения внешних пользователей. Если требуется автоматически принимать любые публичные обращения, нужно отдельно спроектировать изоляцию и допустимые действия агента до включения такого запуска.

## Официальные источники

- [Junie GitHub Action](https://junie.jetbrains.com/docs/junie-on-github.html)
- [Junie headless mode](https://junie.jetbrains.com/docs/junie-headless.html)
- [Интерактивный Junie CLI](https://junie.jetbrains.com/docs/junie-cli.html) и [slash-команды](https://junie.jetbrains.com/docs/slash-commands.html)
- [Cookbook JetBrains/junie-github-action](https://github.com/JetBrains/junie-github-action/blob/main/COOKBOOK.md)
- [События GitHub Actions](https://docs.github.com/actions/using-workflows/events-that-trigger-workflows) и [permissions `GITHUB_TOKEN`](https://docs.github.com/actions/security-guides/automatic-token-authentication)
- [Навык triage Matt Pocock](https://github.com/mattpocock/skills/tree/6634aff3416b6cd9cc6ac825ab68349096ff35eb/skills/engineering/triage)