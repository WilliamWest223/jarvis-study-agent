# Jarvis: autonomous study agent

An AI agent that runs on its own every night and keeps my coursework in order
without me touching it. At 3 AM it reads my university's Blackboard LMS through
a **live browser session that's already signed in**, checks what it finds
against a Notion database, writes me a short briefing, and texts me if anything
breaks.

Built by William West. This repo is a **sanitized template**. The account IDs,
phone number, and course list from my own setup are swapped for placeholders so
the design can be read and reused.

## Why it's built this way

Scraping a page wasn't the hard part. The hard part was running it unattended,
and safely, against a system that really doesn't want to be automated.

- **It's an agent, not a script.** The core (`skill/assignment-tracker.md`) is a
  [Model Context Protocol](https://modelcontextprotocol.io) skill. That means
  it's a set of tools and instructions that a model works through, deciding
  what to do at each step, instead of a fixed sequence of clicks. Switching to a
  different LMS or a different destination is an edit to the instructions, not
  a rewrite.

- **It doesn't fight the login.** The university's Blackboard sits behind
  Shibboleth single sign-on and MFA, and that kills headless scrapers. So the
  agent drives my *own* signed-in Chrome over MCP and calls Blackboard's
  internal gradebook API from inside the page, pulling the Angular `$http`
  service straight off the DOM. The agent never handles credentials.

- **It matches assignments on more than the name.** New assignments are checked
  against Notion by **name *and* due date**. Courses reuse assignment titles
  across sections and semesters, so matching on the name alone quietly drops
  real work. It never overwrites an existing page, because those hold study
  notes I wrote myself.

- **Dates come out right.** Deadlines are converted to local time with DST
  taken into account. Blackboard stores an 11:59 PM due time as early morning
  UTC the next day, so a fixed offset would put it on the wrong day for half the
  year.

- **It fails safe.** If the session expired, an API call errored, or Notion is
  down, the agent sends me one text and stops. It has a hard rule to never type
  a password or try to get around a login. Something that runs on its own
  against a school account has to be trustworthy before it gets to be clever.

## What's here

```
skill/assignment-tracker.md   the MCP agent skill (the real brain) — templated
auto_scraper.py               a Playwright fallback for basic-auth institutions
```

The MCP skill is the main path and the one used in production.
`auto_scraper.py` is a standalone Playwright scraper I kept as a fallback for
schools that don't use SSO. It signs in through its own browser profile and falls
back to credentials from environment variables.

## Stack

`Python` · `Model Context Protocol` · `Claude-in-Chrome automation` ·
`Notion API` · `iMessage` · `Playwright` · `cron`

## Using it

Fill in the placeholders in `skill/assignment-tracker.md`
(`<BLACKBOARD_BASE_URL>`, `<YOUR_PHONE>`, the Notion IDs, and your course list),
register it with an agent runner that supports MCP, and schedule it to run
nightly. For the fallback scraper:

```bash
pip install -r requirements.txt && playwright install chromium
BB_URL="https://blackboard.youruniversity.edu" JARVIS_HEADLESS=0 python auto_scraper.py  # first run: sign in
BB_URL="https://blackboard.youruniversity.edu" python auto_scraper.py                    # later runs: headless
```

The scraper uses its own browser profile (`~/.jarvis-study-agent/chrome-profile`,
override with `JARVIS_CHROME_PROFILE`), not your everyday Chrome profile, so it
never sees your other logged-in sites and does not conflict with a running Chrome.

## License

MIT. See [LICENSE](LICENSE).
