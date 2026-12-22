"""
auto_scraper.py — Blackboard Assignment Scraper  (Protocol A — Monday Deep Run)
Generated: 2026-04-06
─────────────────────────────────────────────────────────────────────────────
Strategy (in order of preference):
  1. Launch Chromium with a dedicated persistent profile (never your everyday
     Chrome profile) to reuse a Blackboard session across runs. Sign in once
     with JARVIS_HEADLESS=0, then scheduled runs stay signed in.
  2. Fall back to a headless Chromium context (will hit the login wall unless
     BB_USERNAME / BB_PASSWORD env-vars are set for basic-auth institutions).

Output:  blackboard_dump.json  (same directory as this script)
Env vars (all optional):
  JARVIS_CHROME_PROFILE – profile directory
                 (default: ~/.jarvis-study-agent/chrome-profile)
  JARVIS_HEADLESS – set to 0 to show the browser, e.g. for the first sign-in
  BB_URL       – your institution's Blackboard base URL
                 e.g. https://blackboard.myuniversity.edu
  BB_USERNAME  – Blackboard username (only used in fallback mode)
  BB_PASSWORD  – Blackboard password (only used in fallback mode)
"""

import asyncio
import json
import os
import sys
import re
from datetime import datetime, timezone
from pathlib import Path

try:
    from playwright.async_api import async_playwright, TimeoutError as PWTimeout
except ImportError:
    print("[FATAL] playwright not installed.")
    print("        Run: pip install playwright --break-system-packages && playwright install chromium")
    sys.exit(1)

# ── Configuration ─────────────────────────────────────────────────────────────
BB_BASE = os.environ.get("BB_URL", "https://blackboard.com").rstrip("/")
BB_USER = os.environ.get("BB_USERNAME", "")
BB_PASS = os.environ.get("BB_PASSWORD", "")
OUTPUT  = Path(__file__).parent / "blackboard_dump.json"
CHROME_PROFILE = Path(
    os.environ.get("JARVIS_CHROME_PROFILE")
    or Path.home() / ".jarvis-study-agent" / "chrome-profile"
).expanduser()
HEADLESS = os.environ.get("JARVIS_HEADLESS", "1") != "0"
TIMEOUT = 30_000   # ms
# ─────────────────────────────────────────────────────────────────────────────


def normalize_date(raw: str) -> str:
    """Attempt to parse a raw date string into ISO-8601 format."""
    raw = raw.strip()
    patterns = [
        "%B %d, %Y %I:%M %p",
        "%b %d, %Y %I:%M %p",
        "%B %d, %Y %H:%M",
        "%b %d, %Y %H:%M",
        "%B %d, %Y",
        "%b %d, %Y",
        "%m/%d/%Y %I:%M %p",
        "%m/%d/%Y",
        "%Y-%m-%d",
        "%Y-%m-%dT%H:%M",
    ]
    for fmt in patterns:
        try:
            return datetime.strptime(raw, fmt).isoformat()
        except ValueError:
            continue
    return raw


LOGIN_INDICATORS = ("login", "shibboleth", "cas", "saml", "auth", "signin", "sign-in")
MANUAL_LOGIN_SECONDS = 300


def is_login_url(url: str) -> bool:
    return any(k in url.lower() for k in LOGIN_INDICATORS)


async def wait_for_manual_login(page, seconds: int = MANUAL_LOGIN_SECONDS) -> bool:
    """First run with JARVIS_HEADLESS=0: keep the window open while the user signs in (password, MFA)."""
    print(f"[ACTION] Sign in to Blackboard in the open window. Waiting up to {seconds // 60} minutes …")
    for _ in range(seconds // 2):
        if page.is_closed():
            return False
        if page.url.startswith(BB_BASE) and not is_login_url(page.url):
            print("[INFO] Signed in. The session is saved for later headless runs.")
            return True
        await asyncio.sleep(2)
    return False


async def try_login(page, base_url: str):
    """Attempt a basic-auth login if credentials are available."""
    if not BB_USER or not BB_PASS:
        return False
    selectors = [
        ("#user_id", "#password"),           # Classic BB
        ("input[name='j_username']", "input[name='j_password']"),  # Sakai/CAS style
        ("input[type='text']", "input[type='password']"),          # generic
    ]
    for user_sel, pass_sel in selectors:
        try:
            u = await page.wait_for_selector(user_sel, timeout=5000)
            p = await page.wait_for_selector(pass_sel, timeout=3000)
            await u.fill(BB_USER)
            await p.fill(BB_PASS)
            await page.keyboard.press("Enter")
            await page.wait_for_load_state("networkidle", timeout=15000)
            print("[INFO] Login submitted.")
            return True
        except Exception:
            continue
    return False


async def collect_courses(page, base_url: str) -> list[dict]:
    """Return list of {name, url} dicts for all enrolled courses."""
    courses = []
    # ── Blackboard Ultra ────────────────────────────────────────────────────
    for sel in [
        "a[href*='/ultra/courses/']",
        "a[href*='/ultra/course/']",
    ]:
        try:
            cards = await page.query_selector_all(sel)
            for c in cards:
                href = await c.get_attribute("href") or ""
                label = ((await c.inner_text()) or "").strip()[:80]
                if href:
                    full = href if href.startswith("http") else base_url + href
                    courses.append({"name": label or full, "url": full})
        except Exception:
            pass

    # ── Classic Blackboard ───────────────────────────────────────────────────
    if not courses:
        for sel in [
            "#mybb_courseList a",
            "#course_listing a",
            "ul.portletList-img li a",
        ]:
            try:
                items = await page.query_selector_all(sel)
                for it in items:
                    href = await it.get_attribute("href") or ""
                    label = ((await it.inner_text()) or "").strip()[:80]
                    if href and "/webapps/blackboard/execute/launcher" in href:
                        full = href if href.startswith("http") else base_url + href
                        courses.append({"name": label or full, "url": full})
            except Exception:
                pass

    # De-dup by URL
    seen = set()
    unique = []
    for c in courses:
        if c["url"] not in seen:
            seen.add(c["url"])
            unique.append(c)
    return unique


async def scrape_course(page, course: dict) -> list[dict]:
    """Visit a course page and extract assignments / announcements."""
    items_found = []
    try:
        await page.goto(course["url"], wait_until="networkidle", timeout=TIMEOUT)
        await page.wait_for_timeout(1500)

        # ── Assignment / content rows ────────────────────────────────────────
        content_sels = [
            "div[data-testid='content-list-item']",  # BB Ultra
            "li.coursework-item",
            "li.js-course-content-list-item",
            "tr.assignmentRow",
            "li[id^='contentListItem']",
            "div.content-item",
        ]
        for sel in content_sels:
            try:
                els = await page.query_selector_all(sel)
                for el in els:
                    text = ((await el.inner_text()) or "").strip()
                    if not text:
                        continue
                    due_raw = ""
                    for due_sel in [
                        "[data-testid='due-date']",
                        ".dueDate",
                        ".due-date",
                        "td.date",
                        "span[title*='Due']",
                    ]:
                        try:
                            due_el = await el.query_selector(due_sel)
                            if due_el:
                                due_raw = ((await due_el.inner_text()) or "").strip()
                                break
                        except Exception:
                            pass
                    items_found.append({
                        "course": course["name"],
                        "type":   "assignment",
                        "title":  text[:200],
                        "due_date": normalize_date(due_raw) if due_raw else "",
                        "scraped_at": datetime.now(timezone.utc).isoformat(),
                    })
            except Exception:
                pass

        # ── Announcements ────────────────────────────────────────────────────
        ann_sels = [
            "div[data-testid='announcement-item']",
            ".announcement-item",
            "li.clearfix[id^='announcement_']",
        ]
        for sel in ann_sels:
            try:
                els = await page.query_selector_all(sel)
                for el in els:
                    text = ((await el.inner_text()) or "").strip()
                    if text:
                        items_found.append({
                            "course": course["name"],
                            "type":   "announcement",
                            "title":  text[:200],
                            "due_date": "",
                            "scraped_at": datetime.now(timezone.utc).isoformat(),
                        })
            except Exception:
                pass

    except Exception as e:
        print(f"[WARN] Could not visit {course['name']}: {e}")

    return items_found


async def run() -> dict:
    results   = []
    error_msg = None

    async with async_playwright() as pw:
        context = None
        browser_obj = None
        used_profile = False

        # ── Attempt 1: Use the dedicated persistent profile ──────────────────
        try:
            CHROME_PROFILE.mkdir(parents=True, exist_ok=True)
            context = await pw.chromium.launch_persistent_context(
                user_data_dir=str(CHROME_PROFILE),
                headless=HEADLESS,
                args=["--disable-dev-shm-usage", "--disable-extensions"],
                timeout=TIMEOUT,
            )
            used_profile = True
            print(f"[INFO] Using dedicated profile: {CHROME_PROFILE}")
        except Exception as e:
            print(f"[WARN] Persistent profile launch failed: {e}")
            context = None

        # ── Attempt 2: Fresh headless browser ────────────────────────────────
        if context is None:
            browser_obj = await pw.chromium.launch(
                headless=True,
                args=["--disable-dev-shm-usage"],
            )
            context = await browser_obj.new_context()
            print("[INFO] Using fresh headless browser context.")

        page = await context.new_page()
        page.set_default_timeout(TIMEOUT)

        # ── Navigate ──────────────────────────────────────────────────────────
        print(f"[INFO] Navigating to {BB_BASE} …")
        try:
            await page.goto(BB_BASE, wait_until="networkidle", timeout=TIMEOUT)
        except PWTimeout:
            error_msg = "Navigation timed out."
            print(f"[ERROR] {error_msg}")
            await context.close()
            return {"error": error_msg, "items": []}

        landed = page.url
        print(f"[INFO] Landed on: {landed}")

        # ── Login wall check ──────────────────────────────────────────────────
        if is_login_url(landed):
            print("[WARN] Hit a login page. Attempting credential-based login …")
            logged_in = await try_login(page, BB_BASE)
            if not logged_in and used_profile and not HEADLESS:
                logged_in = await wait_for_manual_login(page)
            if not logged_in:
                error_msg = (
                    "Redirected to login page. No active Chrome session and no "
                    "BB_USERNAME/BB_PASSWORD env vars set. Cannot authenticate."
                )
                print(f"[ERROR] {error_msg}")
                await context.close()
                return {"error": error_msg, "items": []}

        # ── Collect courses ───────────────────────────────────────────────────
        courses = await collect_courses(page, BB_BASE)
        print(f"[INFO] Found {len(courses)} course(s).")

        if not courses:
            # Try navigating to the "My Courses" / activity stream directly
            for fallback in [f"{BB_BASE}/ultra/stream", f"{BB_BASE}/webapps/portal/execute/defaultTab"]:
                try:
                    await page.goto(fallback, wait_until="networkidle", timeout=TIMEOUT)
                    courses = await collect_courses(page, BB_BASE)
                    if courses:
                        print(f"[INFO] Found {len(courses)} course(s) via fallback URL.")
                        break
                except Exception:
                    pass

        # ── Scrape each course ────────────────────────────────────────────────
        for course in courses:
            print(f"[INFO] → {course['name']}")
            found = await scrape_course(page, course)
            results.extend(found)
            print(f"        {len(found)} item(s)")

        await context.close()

    return {"error": None, "items": results}


def main():
    print("=" * 60)
    print("auto_scraper.py  |  Monday Deep Run")
    print(f"Run time: {datetime.now().astimezone().strftime('%Y-%m-%d %H:%M:%S %Z')}")
    print(f"Target:   {BB_BASE}")
    print("=" * 60)

    outcome = asyncio.run(run())

    payload = {
        "generated_at":    datetime.now(timezone.utc).isoformat(),
        "run_protocol":    "A (Monday Deep Run)",
        "blackboard_url":  BB_BASE,
        "total_items":     len(outcome["items"]),
        "error":           outcome.get("error"),
        "items":           outcome["items"],
    }

    OUTPUT.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\n[OK] Saved to {OUTPUT}")

    if outcome.get("error"):
        print(f"[ERROR] Run ended with error: {outcome['error']}")
        sys.exit(2)

    if not outcome["items"]:
        print("[WARN] 0 items scraped — check session / URL.")
        sys.exit(2)

    print(f"[DONE] {payload['total_items']} item(s) scraped successfully.")
    sys.exit(0)


if __name__ == "__main__":
    main()
