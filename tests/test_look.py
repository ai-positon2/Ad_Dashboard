"""The page's look (style#skin and the script's last block) sits on top of the layout: it must not move anything, change what is shown, or reach the Excel pictures."""
import copy
import re

import previews
import test_previews as tp
from test_previews import browser_ok  # noqa: F401

PARTS = [".top h1", "#f-plat", "#fresh", "#sumBtn", "#f-account", "#f-kind", "#f-mstat", "#f-campaign", "#f-q", "#list", "#detail"]
WHERE = "l=>l.map(s=>{const e=document.querySelector(s),r=e&&e.getBoundingClientRect();return r&&r.width?[r.left,r.top,r.width]:null})"


def data():
    d = copy.deepcopy(tp.PAYLOAD)
    d["previewLinks"] = []
    for ad in d["ads"]:
        ad.update(id=str(ad["id"]), active=True)
    for plat in ("meta", "reddit", "gpt"):
        for ad in d[plat]["ads"]:
            ad["active"] = True
    return d


def chromium(p):
    return p.chromium.launch(executable_path=previews.chromium(), args=["--no-sandbox"])


def test_the_look_moves_nothing(tmp_path, browser_ok):  # noqa: F811
    from playwright.sync_api import sync_playwright
    page_file = tp.site(tmp_path, data())
    with sync_playwright() as p:
        b = chromium(p)
        for width in (1440, 390):
            page = b.new_page(viewport={"width": width, "height": 900}, reduced_motion="reduce")
            page.goto(page_file.as_uri())
            styled = page.evaluate(WHERE, PARTS)
            assert page.evaluate("document.documentElement.scrollWidth") <= width
            page.evaluate("document.getElementById('skin').remove()")
            for part, a, z in zip(PARTS, styled, page.evaluate(WHERE, PARTS)):
                assert (a is None) == (z is None), part
                assert a is None or all(abs(x - y) <= 45 for x, y in zip(a, z)), (width, part, a, z)
        b.close()


def test_each_platform_draws_in_its_own_colour_without_errors(tmp_path, browser_ok):  # noqa: F811
    from playwright.sync_api import sync_playwright
    page_file = tp.site(tmp_path, data())
    with sync_playwright() as p:
        b = chromium(p)
        page, errors, seen = b.new_page(), [], set()
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(page_file.as_uri())
        for plat in ("meta", "reddit", "gpt", "google"):
            page.click(f'#f-plat [data-v="{plat}"]')
            assert page.evaluate("document.documentElement.dataset.plat") == plat
            page.wait_for_timeout(700)
            seen.add(page.evaluate("getComputedStyle(document.querySelector('.top')).backgroundColor"))
            assert page.locator("#list .item").count() and page.locator("#detail .stage > *").count() == 1, plat
        page.click("#sumBtn")
        page.wait_for_timeout(1100)
        assert page.inner_text(".kpi .v >> nth=0") == page.evaluate("fmt(ads.filter(a=>a.kind==='RSA'&&a.served).length)")  # the count up ends on the real figure
        b.close()
    assert not errors and len(seen) == 4


def test_the_excel_pictures_never_see_the_look(tmp_path, browser_ok):  # noqa: F811
    from playwright.sync_api import sync_playwright
    page_file = tp.site(tmp_path, data())
    with sync_playwright() as p:
        b = chromium(p)
        page = b.new_page()
        page.goto(page_file.as_uri())
        skin = page.evaluate("document.getElementById('skin').textContent")
        css = page.evaluate(previews.SETUP, previews.STYLE)
        b.close()
    assert "--brand" in skin and "--brand" not in css and ".serp" in css and ".mf" in css


def test_chatgpt_ads_show_the_title_people_see_not_the_internal_name(tmp_path, browser_ok):  # noqa: F811
    from playwright.sync_api import sync_playwright
    page_file = tp.site(tmp_path, data())  # the ad is named "Card" in the account and titled "Cream"
    with sync_playwright() as p:
        b = chromium(p)
        page = b.new_page()
        page.goto(page_file.as_uri())
        card = page.evaluate("exportCard('gpt','c1')")
        b.close()
    assert re.search(r">Cream<", card) and ">Card<" not in card


def test_refresh_is_a_button_of_its_own_on_every_platform(tmp_path, browser_ok):  # noqa: F811
    from playwright.sync_api import sync_playwright
    html, url = tp.site(tmp_path, data()).read_text(encoding="utf-8"), "https://dash.test/x/"
    with sync_playwright() as p:
        b = chromium(p)
        page = b.new_page()
        page.route("**/*", lambda r: r.fulfill(body=html, content_type="text/html") if r.request.url.split("#")[0] == url else r.abort())
        page.goto(url)
        for plat in ("google", "meta", "reddit", "gpt"):
            page.click(f'#f-plat [data-v="{plat}"]')
            assert page.is_visible(".topbtns #refBtn") and page.evaluate("document.getElementById('refBtn').href") == url + "api/rebuild", plat
            assert "Refresh" not in page.inner_text("#fresh") and page.locator(f'#f-plat [data-v="{plat}"] svg.logo-{plat}').count() == 1
        b.close()


def test_the_top_of_an_ad_shows_its_facts_links_and_copies_the_id(tmp_path, browser_ok):  # noqa: F811
    from playwright.sync_api import sync_playwright
    d = data()
    d["meta"]["ads"][0].update(active=False, why="Campaign paused", created="2026-10-27", link="https://x.test/go", igPermalink="https://instagram.test/p/1")
    html, url = tp.site(tmp_path, d).read_text(encoding="utf-8"), "https://dash.test/x/"
    with sync_playwright() as p:
        b = chromium(p)
        ctx = b.new_context(permissions=["clipboard-read", "clipboard-write"])
        page, errors = ctx.new_page(), []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.route("**/*", lambda r: r.fulfill(body=html, content_type="text/html") if r.request.url.split("#")[0] == url else r.abort())
        page.goto(url)
        for plat in ("google", "reddit", "gpt", "meta"):
            page.click(f'#f-plat [data-v="{plat}"]')
            page.click("#list .item >> nth=0")
            assert page.locator(f".adhead .hlogo svg.logo-{plat}").count() == 1, plat
            assert page.locator(".adhead .fact").count() >= 2 and page.inner_text(".adhead h2") and page.inner_text(".adhead .note"), plat
            assert "undefined" not in page.inner_text(".adhead"), plat
        page.click('#f-mstat [data-v="All"]')
        first = d["meta"]["ads"][0]
        page.click(f'#list .item[data-id="meta:{first["id"]}"]')
        facts = page.inner_text(".adhead .facts")
        assert "Not running" in facts and "Campaign paused" in facts and "27 Oct 2026" in facts and str(first["id"]) in facts
        assert page.eval_on_selector_all(".adhead .hbtn", "l=>l.map(a=>[a.innerText.trim(),a.href])") == [["Landing page", "https://x.test/go"], ["On Instagram", "https://instagram.test/p/1"]]
        page.click(".fid")
        page.wait_for_function("document.querySelector('.fid .cl').textContent==='Copied'")
        assert page.evaluate("navigator.clipboard.readText()") == str(first["id"])
        b.close()
    assert not errors


def test_an_empty_list_says_why_and_offers_the_way_out(tmp_path, browser_ok):  # noqa: F811
    from playwright.sync_api import sync_playwright
    d = data()
    for ad in d["meta"]["ads"]:
        ad.update(active=False, why="Campaign paused")
    page_file, n = tp.site(tmp_path, d), len(d["meta"]["ads"])
    with sync_playwright() as p:
        b = chromium(p)
        page, errors = b.new_page(), []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(page_file.as_uri())
        items = page.locator("#list .item")
        for plat in ("google", "reddit", "gpt"):  # everything runs here
            page.click(f'#f-plat [data-v="{plat}"]')
            total = items.count()
            page.click('#f-mstat:not([hidden]) [data-v="paused"], #f-mfmt:not([hidden]) [data-v="paused"]')
            assert "is running" in page.inner_text("#list .none b"), plat
            page.click("#list .nbtn")
            assert items.count() == total, plat
        page.click('#f-plat [data-v="meta"]')
        page.click('#f-mstat [data-v="active"]')  # nothing runs here
        text = page.inner_text("#list .none")
        assert "No Meta ads are running right now" in text and f"{n} ad" in text and "paused" in text and "no ad to preview" in page.inner_text("#detail")
        page.click("#list .nbtn")
        assert items.count() == n and page.get_attribute('#f-mstat [data-v="paused"]', "aria-pressed") == "true"
        page.fill("#f-q", "<i>zzqq</i>")
        assert "No ads match" in page.inner_text("#list .none") and "<i>zzqq</i>" in page.inner_text("#list .none")
        page.click("#list .nbtn")
        assert items.count() == n and page.input_value("#f-q") == ""
        b.close()
    assert not errors


def test_the_choice_made_in_the_portal_wins_over_the_computers_setting(tmp_path, browser_ok):  # noqa: F811
    from playwright.sync_api import sync_playwright
    body = tp.site(tmp_path, data()).read_text(encoding="utf-8")
    with sync_playwright() as p:
        b = chromium(p)
        cx = b.new_context(color_scheme="dark")
        cx.route("https://portal.test/**", lambda r: r.fulfill(
            body=body if r.request.url.endswith("/dash") else '<iframe src="/dash"></iframe>', content_type="text/html"))
        page = cx.new_page()
        page.goto("https://portal.test/")
        frame = page.frames[1]
        theme = "() => document.documentElement.dataset.theme"
        assert frame.evaluate(theme) == "dark"  # nobody chose: the computer decides
        page.evaluate("localStorage.setItem('p2-theme', 'light')")  # what the portal's switch does
        frame.wait_for_function("document.documentElement.dataset.theme === 'light'")
        colours = """() => [...document.querySelectorAll('body *')].map(e => {
            const c = getComputedStyle(e); return c.backgroundColor + c.color; })"""
        at_once = frame.evaluate(colours)
        page.wait_for_timeout(1500)
        assert at_once == frame.evaluate(colours)  # the whole page changes together, no part fades in later
        page.reload()
        assert page.frames[1].evaluate(theme) == "light"
        b.close()
