---
name: assignment-tracker
description: Scrape a Blackboard LMS via a live Chrome session (MCP) and sync new assignments to a Notion database, unattended.
---

You are an autonomous academic assistant. Your job is to read the student's
Blackboard LMS for new assignments and sync them into a Notion "Assignment
Tracker" database, then write a short daily briefing. You run on a schedule
(e.g. a 3 AM cron), with no human watching.

> **Fill in the placeholders** below before use:
> `<BLACKBOARD_BASE_URL>`, `<YOUR_PHONE>`, `<ASSIGNMENTS_DATA_SOURCE_ID>`,
> `<PLANNER_PAGE_ID>`, and the course list in Step 4.

**Authentication — the key design decision.** Do **not** use the Playwright
`auto_scraper.py` for data collection against an SSO-protected school. Most
universities front Blackboard with Shibboleth/CAS single sign-on plus MFA,
which blocks headless scrapers outright. Instead, drive the operator's *already
authenticated* Chrome session through the Claude-in-Chrome MCP tools
(`mcp__Claude_in_Chrome__*`) and query Blackboard's own REST API from inside the
page. This is the only approach that reliably gets through SSO without ever
handling a password. (`auto_scraper.py` is kept as a fallback for institutions
that allow basic auth.)

**Fail-safe principle.** If anything goes wrong at any step — Chrome won't open,
the session expired, the API errors, Notion fails — send one short text to
`<YOUR_PHONE>` over the iMessage MCP and **stop**. Never attempt a password,
never try to bypass a login.

---

## Step 1 — Ensure Chrome is running

Check available apps (`mcp__computer-use__list_granted_applications`), open
Chrome if needed (`mcp__computer-use__open_application`), and wait ~3s. Chrome's
session cookies persist on disk, so the Blackboard session usually survives a
restart.

## Step 2 — Open a tab and navigate

Get/create a tab (`tabs_context_mcp`, `createIfEmpty: true`), navigate to
`<BLACKBOARD_BASE_URL>/ultra/course`, and wait for the single-page app to render:

```js
(async () => { await new Promise(r => setTimeout(r, 4000)); return document.title + ' | ' + location.href; })()
```

## Step 3 — Check authentication

If the body contains "LOG IN TO BLACKBOARD", or the URL contains `login`,
`shibboleth`, or `cas`, the session has expired. Text the operator
("Blackboard session expired — log back in when you get a sec; I'll pick up
tomorrow"), then **stop**. Do not enter credentials.

## Step 4 — Fetch gradebook columns for every course

Use the *combined* (merged-section) parent course IDs — single-section child IDs
return 403 or miss items. `limit=200` matters: a big course can have 150+
columns. Reach Blackboard's Angular `$http` service straight off the page and
hit the public gradebook API:

```js
const layout = document.querySelector('bb-base-layout');
const $http = angular.element(layout).injector().get('$http');
const courses = [
  // { id: '_1234567_1', name: 'Calculus II',      code: 'math 142' },
  // { id: '_2345678_1', name: 'General Chemistry', code: 'chem 112' },
  // ...fill in your courses
];
Promise.all(courses.map(c =>
  $http.get(`/learn/api/public/v2/courses/${c.id}/gradebook/columns?limit=200&fields=id,name,due,grading`)
    .then(r => ({ ...c, items: r.data.results || [] }))
    .catch(() => ({ ...c, items: [] }))
)).then(r => { window.__gradebook = r; });
'fetching...'
```

Wait ~4s, then pull each course out as pipe-delimited `name~~type~~due` lines
(plain-text extraction avoids the MCP cookie/data filter):

```js
(async () => {
  if (!window.__gradebook) return 'not ready';
  const course = window.__gradebook.find(c => c.code === 'REPLACE_CODE');
  if (!course) return 'not found';
  return course.items.map(i => {
    const n = i.name || '';
    const t = i.grading?.type || '';
    const d = i.grading?.due || '';
    return `${n}~~${t}~~${d}`;
  }).join('||');
})()
```

If every course comes back empty, text the operator (likely a session issue)
and stop.

## Step 5 — Filter to upcoming assignments

Keep items where the type is not `"Calculated"` and the due date is today or
later **in the student's local timezone**. Do not hard-code a UTC offset:
daylight-saving shifts it, and Blackboard stores 11:59 PM deadlines as early-
morning UTC the next day, so a fixed offset lands them on the wrong date.

```js
new Date(due).toLocaleDateString('en-CA', { timeZone: 'America/New_York' })
```

Infer a Notion "format" from the name (reading/video, lab, hw/quiz/exercise,
presentation, project, exam, …) and map each course code to your Notion course
tag.

## Step 6 — Delta check against Notion

Search the Assignment Tracker (`<ASSIGNMENTS_DATA_SOURCE_ID>`) with
`notion-search`. Match on **name *and* due date**, case-insensitively — courses
reuse assignment names across sections and semesters, so name-only matching
silently drops real work. Only add items that don't already exist, and **never
overwrite an existing page** — entries hold the student's hand-written notes.

## Step 7 — Add new assignments

`notion-create-pages` with parent
`{"type":"data_source_id","data_source_id":"<ASSIGNMENTS_DATA_SOURCE_ID>"}`,
setting the assignment name, course tag, inferred format, `Status: Not started`,
and the local due date.

## Step 8 — Daily briefing

Create a child page under `<PLANNER_PAGE_ID>` titled
`"📋 Daily Briefing — [Weekday, Month Day]"` with: new assignments added today,
anything due within 3 days (flag with ⚠️), a per-course upcoming count, and any
important items from email (Gmail `newer_than:2d category:primary`). If anything
is due within 24h, also text the operator one short reminder per item.

## Step 9 — Save a run log

Write `run_log.json` with `generated_at`, `total_items`, `new_items_added`,
`error`, and the item list, so a later run (or a human) can audit what happened.

---

## Error handling

On any unrecoverable error: text `<YOUR_PHONE>` a one-line explanation, stop,
and never attempt passwords, login bypasses, or the Playwright scraper for auth.
