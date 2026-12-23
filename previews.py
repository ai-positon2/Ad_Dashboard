"""A picture of every ad for the Excel download: opens the built dashboard page in headless Chromium and photographs each ad's own preview
card (exportCard in dashboard/template.html), so the workbook shows what the page shows.

Pictures are kept in <dist>/shots under a hash of the card and its styles, so a refresh only photographs ads that are new or changed.
Nothing here is allowed to stop a build: without Chromium, or if it fails part way, the workbook is written with the pictures there are.

Chromium comes from railpack.json on the server. CHROMIUM_PATH points at another one; otherwise the one on the PATH, or Playwright's own.
"""
import hashlib
import os
import shutil
import time
from pathlib import Path

BUDGET = int(os.environ.get("SHOTS_BUDGET", "600"))  # seconds a build may spend on pictures; what is left over is done by the next build
WIDTH = 380       # a phone's width: readable when the picture is shrunk to fit a cell
SCALE = 1.5       # sharper than the cell needs, so it can be enlarged in Excel
IMAGE_WAIT = 8000  # ms to wait for one ad's own images
STYLE = """#xshot{position:absolute;left:0;top:0;width:%dpx;box-sizing:border-box;border:1px solid #DCE0E7;background:#fff}
#xshot>*{max-width:none!important;border-radius:0!important;box-shadow:none!important}
#xshot .gq,#xshot .ga{display:none!important}""" % WIDTH  # ChatGPT: the ad, without the mock question above it

# the page's own design (style#ui) is dropped first: only the ads' styles (style#adcss) reach a picture, so a redesign does not redraw them all
SETUP = """css=>{const ui=document.getElementById('ui');if(ui)ui.remove();document.documentElement.dataset.theme='light';document.body.innerHTML='<div id="xshot"></div>';document.body.style.padding=0;
const s=document.createElement('style');s.textContent=css;document.head.append(s);
return [...document.querySelectorAll('style')].map(x=>x.textContent).join('')}"""
CARDS = "list=>list.map(([p,id])=>{try{return exportCard(p,id)||''}catch(e){return ''}})"
SHOW = """async([html,ms])=>{const el=document.getElementById('xshot');el.innerHTML=html;
const late=new Promise(r=>setTimeout(r,ms));
await Promise.all([...el.querySelectorAll('img')].map(i=>Promise.race([i.decode().catch(()=>{}),late])));
return [...el.querySelectorAll('img')].filter(i=>!i.naturalWidth).length}"""


def chromium():
    """The browser to use, or None for the one Playwright installed itself."""
    return os.environ.get("CHROMIUM_PATH") or next((p for p in map(shutil.which, ("chromium", "chromium-browser", "google-chrome")) if p), None)


def wanted(payload):
    """[(platform, ad id)] in the order of the workbook."""
    out = [("google", str(a.get("id"))) for a in payload.get("ads") or []]
    for plat in ("meta", "reddit", "gpt"):
        out += [(plat, str(a.get("id"))) for a in (payload.get(plat) or {}).get("ads") or []]
    return out


def capture(page_file, payload, folder, budget=None):
    """{(platform, ad id): picture file}. `page_file` is the built dashboard page, next to its assets folder."""
    want, folder, out = wanted(payload), Path(folder), {}
    if not want:
        return out
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("! ad pictures: Playwright is not installed, so the Excel has no previews")
        return out
    folder.mkdir(parents=True, exist_ok=True)
    began, taken, broken, failed, late = time.time(), 0, 0, 0, 0
    used = set()
    budget = BUDGET if budget is None else budget
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=chromium(), args=["--no-sandbox", "--disable-dev-shm-usage", "--allow-file-access-from-files"])
            try:
                page = browser.new_page(viewport={"width": WIDTH + 20, "height": 900}, device_scale_factor=SCALE, color_scheme="light")
                page.set_default_timeout(20000)
                page.route("**/fonts.g*", lambda r: r.abort())  # the cards use system fonts
                page.goto(Path(page_file).resolve().as_uri(), wait_until="domcontentloaded", timeout=60000)
                css = page.evaluate(SETUP, STYLE)
                cards = page.evaluate(CARDS, [list(w) for w in want])
                for key, html in zip(want, cards):
                    if not html:
                        failed += 1
                        continue
                    shot = folder / (hashlib.sha1(f"{SCALE}|{css}|{html}".encode()).hexdigest()[:20] + ".jpg")
                    if not shot.exists():
                        if time.time() - began > budget:
                            late += 1
                            continue
                        try:
                            missing = page.evaluate(SHOW, [html, IMAGE_WAIT])
                            data = page.locator("#xshot").screenshot(type="jpeg", quality=82, animations="disabled")
                        except Exception as e:  # noqa: BLE001  one ad's card never costs the others theirs
                            failed += 1
                            print(f"  ! ad picture {key[0]} {key[1]}: {str(e).splitlines()[0]}")
                            continue
                        if missing:  # shown as it is now, under a name the next build does not reuse, so it is tried again
                            broken += 1
                            shot = shot.with_name(shot.stem + ".retry.jpg")
                        tmp = shot.with_suffix(".tmp")
                        tmp.write_bytes(data)
                        tmp.replace(shot)
                        taken += 1
                    out[key] = shot
                    used.add(shot.name)
            finally:
                browser.close()
    except Exception as e:  # noqa: BLE001
        print(f"! ad pictures stopped: {str(e).splitlines()[0] if str(e) else type(e).__name__}")
    else:
        if not late:
            for f in folder.iterdir():
                if f.name not in used:
                    f.unlink()
    print(f"Ad pictures: {len(out)} of {len(want)} ads, {taken} taken in {time.time() - began:.0f}s"
          + (f", {broken} with an image that would not load" if broken else "") + (f", {failed} could not be drawn" if failed else "")
          + (f", {late} left for the next build" if late else ""))
    return out
