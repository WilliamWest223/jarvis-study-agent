# Jarvis — autonomous study agent

An AI agent that runs itself every night and keeps my coursework in order
without me touching it. On a 3 AM schedule it reads my university's Blackboard
LMS through a **live, already-authenticated browser session**, reconciles what
it finds against a Notion database, writes me a short briefing, and texts me if
anything breaks.

Built by William West. This repository is a **sanitized template** — the
account IDs, phone number, and course list from my own setup are replaced with
placeholders so the design can be read and reused.

## Why it's built this way

The interesting problems here weren't "scrape a page" — they were everything
around doing it unattended, safely, against a system actively hostile to
automation.

- **It's an agent, not a script.** The core (`skill/assignment-tracker.md`) is a
  [Model Context Protocol](https://modelcontextprotocol.io) skill: a set of
  tools and instructions a model executes, deciding what to do at each step,
  rather than a fixed sequence of clicks. Swapping the LMS or the destination is
  an edit to the instructions, not a rewrite.

- **It beats SSO the only way that actually works.** University Blackboard sits
  behind Shibboleth single sign-on and MFA, which kills headless scrapers. So
  instead of fighting the login, the agent drives my *own* signed-in Chrome over
  MCP and calls Blackboard's internal gradebook API from inside the page —
  reaching the Angular `$http` service straight off the DOM. No credentials are
  ever handled by the agent.

- **It syncs like a human would, not a dumb importer.** New assignments are
  reconciled against Notion by **name *and* due date** — courses reuse
  assignment titles across sections and semesters, so naïve name matching
  silently drops real work. Existing pages are never overwritten, because they
  hold my hand-written study notes.

- **Dates are handled correctly.** Deadlines are normalized to local time with
  DST in mind — Blackboard stores 11:59 PM due times as early-morning UTC the
  next day, so a fixed offset would file them on the wrong day half the year.

- **It fails safe.** Expired session, API error, Notion down — the agent sends
  me one text and stops. It has a hard rule never to type a password or attempt
  a login bypass. An autonomous agent that touches a school account has to be
  trustworthy first and clever second.

## What's here

```
skill/assignment-tracker.md   the MCP agent skill (the real brain) — templated
auto_scraper.py               a Playwright fallback for basic-auth institutions
```

The MCP skill is the primary, production path. `auto_scraper.py` is a
standalone Playwright scraper kept as a fallback for schools that don't use SSO;
it reuses an existing Chrome profile and falls back to env-var credentials.

## Stack

`Python` · `Model Context Protocol` · `Claude-in-Chrome automation` ·
`Notion API` · `iMessage` · `Playwright` · `cron`

## Using it

Fill in the placeholders in `skill/assignment-tracker.md`
(`<BLACKBOARD_BASE_URL>`, `<YOUR_PHONE>`, the Notion IDs, and your course list),
register it with an MCP-capable agent runner, and schedule a nightly run. For
the fallback scraper:

```bash
pip install -r requirements.txt && playwright install chromium
BB_URL="https://blackboard.youruniversity.edu" JARVIS_HEADLESS=0 python auto_scraper.py  # first run: sign in
BB_URL="https://blackboard.youruniversity.edu" python auto_scraper.py                    # later runs: headless
```

The scraper uses its own browser profile (`~/.jarvis-study-agent/chrome-profile`,
override with `JARVIS_CHROME_PROFILE`), not your everyday Chrome profile, so it
never sees your other logged-in sites and does not conflict with a running Chrome.

## License

MIT — see [LICENSE](LICENSE).
