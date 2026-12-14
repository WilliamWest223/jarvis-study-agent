<!-- project-scaffold:begin -->
# jarvis-study-agent
Sanitized template of an autonomous nightly study agent that reads Blackboard and syncs assignments to Notion

## Commands
- Setup (not run by scaffold): `python3 -m venv .venv && .venv/bin/pip install playwright && .venv/bin/playwright install chromium`
- Run: `.venv/bin/python auto_scraper.py` (needs Chrome signed in to Blackboard; optional env `BB_URL`, `BB_USERNAME`, `BB_PASSWORD`; writes gitignored `blackboard_dump.json`)
- Check: `python3 -m py_compile auto_scraper.py` (no test suite)
- `skill/assignment-tracker.md` is the agent skill the nightly run follows; it is a sanitized template with placeholder IDs. Never commit real IDs, phone numbers or course lists.

Keep this a single file until it truly needs a second one. No framework, no package layout.
<!-- project-scaffold:end -->
