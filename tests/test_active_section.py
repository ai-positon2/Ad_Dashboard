"""The page's Active section on every platform holds running ads only. Needs Playwright and a Chromium; skipped without them."""
import copy
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import previews  # noqa: E402
import test_previews as tp  # noqa: E402
from test_previews import browser_ok  # noqa: E402,F401


def test_each_platform_opens_on_active_and_keeps_the_rest_apart(tmp_path, browser_ok):  # noqa: F811
    from playwright.sync_api import sync_playwright
    pay = copy.deepcopy(tp.PAYLOAD)
    lists = {"google": pay["ads"], "meta": pay["meta"]["ads"], "reddit": pay["reddit"]["ads"], "gpt": pay["gpt"]["ads"]}
    for ads in lists.values():
        ads[:] = [dict(ads[0], id="on1", active=True, why=""), dict(ads[0], id="off1", active=False, why="Ended")]   # both still say ACTIVE on the platform itself
    pay["previewLinks"] = []
    page_file = tp.site(tmp_path, pay)
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=previews.chromium(), args=["--no-sandbox"])
        page = b.new_page()
        page.set_default_timeout(4000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(page_file.as_uri())
        shown = lambda: [i.split(":")[-1] for i in page.eval_on_selector_all("#list .item", "l=>l.map(x=>x.dataset.id)")]  # noqa: E731
        bar = {"google": "#f-mstat", "meta": "#f-mstat", "reddit": "#f-mfmt", "gpt": "#f-mfmt"}
        for plat, box in bar.items():
            page.click(f'#f-plat [data-v="{plat}"]')
            assert not errors, (plat, errors)
            assert page.inner_text(f'{box} [aria-pressed="true"]') == "Active" and shown() == ["on1"], plat
            page.click(f'{box} [data-v="paused"]')
            assert shown() == ["off1"] and "ENDED" in page.inner_text("#list").upper() and "ENDED" in page.inner_text("#detail .meta").upper(), plat
            page.click(f'{box} [data-v="All"]')
            assert sorted(shown()) == ["off1", "on1"], plat
        page.goto("about:blank")
        page.goto(page_file.as_uri() + "#ad-off1")                                      # a comment link to an ad that stopped still opens it
        assert "ENDED" in page.inner_text("#detail .meta").upper()
        b.close()
    assert not errors
