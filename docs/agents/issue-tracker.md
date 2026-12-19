# Issue tracker: GitHub

Активный трекер — [GitHub Issues](https://github.com/vamidojo/ai-for-developers-project-387/issues). Новые задачи и спецификации, которые навыки публикуют в трекере, размещаются здесь. При командах `gh issue` передавайте `--repo vamidojo/ai-for-developers-project-387` явно, чтобы не выбрать другой репозиторий.

[Спецификация каркаса первого проекта](https://github.com/vamidojo/ai-for-developers-project-386/blob/246a85169c4ff1d8036010123e2738604d61c51c/docs/steps/02-scaffolding.md) и локальные тикеты в `.scratch/02-scaffolding/issues/` относятся к истории первого проекта. Это не параллельный трекер: не переносите их и не создавайте дубликаты.

## Доступ и операции

- Нужен GitHub CLI (`gh`). Проверьте сессию командой `gh auth status --hostname github.com`, а цель — `gh repo view vamidojo/ai-for-developers-project-387 --json nameWithOwner,hasIssuesEnabled,viewerPermission`. Если сессии нет, выполните `gh auth login --hostname github.com`.
- Чтение задачи: `gh issue view <номер> --repo vamidojo/ai-for-developers-project-387 --json number,title,body,labels,comments`; список: `gh issue list --repo vamidojo/ai-for-developers-project-387 --state open`, при необходимости с `--label`.
- Публикация новой задачи: `gh issue create --repo vamidojo/ai-for-developers-project-387 --title "..." --body "..."`. Публикуйте только когда это требуется для текущей работы. Для меток используйте [словарь триажа](triage-labels.md).
- Дочерние задачи связывайте с родительской через `gh issue create --repo vamidojo/ai-for-developers-project-387 --parent <номер>` или `gh issue edit <родитель> --repo vamidojo/ai-for-developers-project-387 --add-sub-issue <дочерняя>`; блокировки — через `gh issue create --repo vamidojo/ai-for-developers-project-387 --blocked-by <номер>` или `gh issue edit <задача> --repo vamidojo/ai-for-developers-project-387 --add-blocked-by <блокер>` (`gh` 2.94+). Если штатные связи недоступны, укажите `Part of #<родитель>` или `Blocked by: #<блокер>` в описании и перечислите дочерние задачи в чек-листе родителя. Задача разблокирована, когда закрыты все её блокеры.
- Перед закрытием задачи запишите причину командой `gh issue comment <номер> --repo vamidojo/ai-for-developers-project-387 --body "..."`, затем выполните `gh issue close <номер> --repo vamidojo/ai-for-developers-project-387`.

## Pull requests as a triage surface

**PRs as a request surface: no.**

## Wayfinding

Карта `wayfinder` — задача с меткой `wayfinder:map`; тикеты — её дочерние задачи с меткой `wayfinder:<тип>` (`research`, `prototype`, `grilling` или `task`). Для работы берите первую по порядку открытую задачу без исполнителя и открытых блокеров. Назначьте её на себя через `gh issue edit <номер> --repo vamidojo/ai-for-developers-project-387 --add-assignee @me`; после закрытия добавьте в `Decisions so far` карты краткий итог и ссылку на задачу.