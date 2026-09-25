---
created: 2026-09-25T20:35
updated: 2026-09-25T20:35
tags:
  - task
status: Done
depends_on:
  - "[[Dakara Tasks/write Docs v2 - Nextcloud/write Docs v2 - Nextcloud.md|write Docs v2 - Nextcloud]]"
dependency_completion: 100%

---
```meta-bind
INPUT[listSuggester(
	optionQuery(#task)
):depends_on]
```

```dataviewjs
const {update} = this.app.plugins.plugins["metaedit"].api;
const result = {result: {}};
await dv.view('_Assets/Scripts/dv-StatusCategoryUtils', result);
update('dependency_completion', `${result.result}%`, dv.current().file.path)
```
```dataviewjs
// 1. Get all tasks from the current page that are NOT completed
let tasks = dv.current().file.tasks.where(t => !t.completed);

// 2. Check if there are any tasks found
if (tasks.length > 0) {
    // Optional: Add a header so you know what this list is
    dv.header(3, "To Do");
    
    // 3. Render the list
    dv.taskList(tasks);
}
```
---

## Problém
Při otevření složky v Nextcloudu obsahující např. `README.md` (nebo obecně při otevření Markdown souboru) se obsah otevíral v plném editoru namísto pouhého zobrazení / náhledu (view-only).

## Řešení
Povolení otevírání Markdown souborů v režimu pouze pro čtení (read-only) pomocí `occ`:

```sh
php occ config:app:set text open_read_only_enabled --value=1
```

### Alternativní spuštění podle prostředí

```sh
# Běžná instalace na serveru (spuštění pod www-data)
sudo -u www-data php occ config:app:set text open_read_only_enabled --value=1

# Docker kontejner
docker exec -u www-data <nextcloud_container_name> php occ config:app:set text open_read_only_enabled --value=1
```

## Zdroje
- [GitHub - nextcloud/text](https://github.com/nextcloud/text)
- [Nextcloud Help - Surely there is a way to open markdown files as view-only?](https://help.nextcloud.com/t/surely-there-is-a-way-to-open-markdown-files-as-view-only/238753/2)

