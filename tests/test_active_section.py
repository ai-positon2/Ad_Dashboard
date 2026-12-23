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
        page = b.new_page(reduced_motion="reduce")
        page.set_default_timeout(4000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(page_file.as_uri())
        shown = lambda: [i.split(":")[-1] for i in page.eval_on_selector_all("#list .item", "l=>l.map(x=>x.dataset.id)")]  # noqa: E731
        for plat in ("google", "meta", "reddit", "gpt"):
            page.click(f'#f-plat [data-v="{plat}"]')
            assert not errors, (plat, errors)
            assert page.inner_text('#f-mstat [aria-pressed="true"]').replace(" ", "") == "Active1" and shown() == ["on1"], plat
            assert page.inner_text("#say").startswith("1 ad running") and page.inner_text(f'#f-plat [data-v="{plat}"] .n') == "1", plat
            assert "off1" not in page.inner_html("#strip"), plat                       # the moving pictures at the top are running ads too
            page.click('#f-mstat [data-v="paused"]')
            assert shown() == ["off1"] and "Ended" in page.inner_text("#list"), plat
            page.click("#list .item")
            assert "Ended" in page.inner_text("#detail .meta") and "Active" not in page.inner_text("#detail .meta"), plat
            assert page.url.endswith("off1"), plat
            page.click("#back")
            page.wait_for_function("document.documentElement.dataset.view==='wall'")
            page.click('#f-mstat [data-v="All"]')
            assert shown() == ["on1", "off1"], plat
        page.goto("about:blank")
        page.goto(page_file.as_uri() + "#ad-off1")                                      # a comment link to an ad that stopped still opens it
        assert "Ended" in page.inner_text("#detail .meta")
        b.close()
    assert not errors


def test_the_excel_pictures_do_not_depend_on_the_page_design(tmp_path, browser_ok):  # noqa: F811
    from playwright.sync_api import sync_playwright
    page_file = tp.site(tmp_path, copy.deepcopy(tp.PAYLOAD))
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=previews.chromium(), args=["--no-sandbox"])
        page = b.new_page()
        page.goto(page_file.as_uri())
        page.evaluate("document.querySelector('style#ui').textContent+='.g{color:red}'")
        css = page.evaluate(previews.SETUP, previews.STYLE)
        b.close()
    assert "color:red" not in css and ".serp" in css and ".mf" in css and ".rc" in css and ".gc" in css


def test_chatgpt_ads_show_the_title_people_see_not_the_internal_name(tmp_path, browser_ok):  # noqa: F811
    from playwright.sync_api import sync_playwright
    page_file = tp.site(tmp_path, copy.deepcopy(tp.PAYLOAD))  # the ad is named "Card" in the account and titled "Cream"
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=previews.chromium(), args=["--no-sandbox"])
        page = b.new_page(reduced_motion="reduce")
        page.goto(page_file.as_uri())
        card = page.evaluate("exportCard('gpt','c1')")
        page.click('#f-plat [data-v="gpt"]')
        page.click('#f-mstat [data-v="All"]')
        page.click("#list .item")
        preview = page.inner_text("#detail .pv")
        b.close()
    assert ">Cream<" in card and ">Card<" not in card
    assert "Cream" in preview and "Card" not in preview


def test_back_returns_to_the_wall_and_a_link_opens_its_ad(tmp_path, browser_ok):  # noqa: F811
    from playwright.sync_api import sync_playwright
    data = copy.deepcopy(tp.PAYLOAD)
    data["previewLinks"] = []  # both as the build writes them
    for ad in data["ads"]:
        ad["id"] = str(ad["id"])
    page_file = tp.site(tmp_path, data)
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=previews.chromium(), args=["--no-sandbox"])
        page = b.new_page(reduced_motion="reduce")
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        view = lambda: page.evaluate("document.documentElement.dataset.view")  # noqa: E731
        page.goto(page_file.as_uri())
        page.click('#f-mstat [data-v="All"]')
        assert view() == "wall"
        page.click("#list .item")
        assert view() == "studio" and "#ad-" in page.url
        page.go_back()
        page.wait_for_function("document.documentElement.dataset.view==='wall'")
        page.goto("about:blank")
        page.goto(page_file.as_uri() + "#ad-2")
        assert view() == "studio" and page.evaluate("state.sel") == "2"
        b.close()
    assert not errors
