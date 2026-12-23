"""previews.py: a picture of every ad, taken from the dashboard page itself. Needs Playwright and a Chromium; skipped without them.

    pytest tests/test_previews.py
"""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import previews  # noqa: E402

PAGE = {"name": "Acme", "ig": "acme", "picture": "", "igPicture": ""}
META = {"id": "m1", "name": "Static", "status": "ACTIVE", "campaign": "Sales", "adset": "Feed", "format": "image", "primary": ["Soft skin."], "headline": ["Acme Cream"],
        "description": [], "ctaText": "Shop now", "link": "https://acme.test", "images": ["assets/a.webp"], "videos": [], "cards": [], "page": PAGE, "slots": {},
        "placements": {"automatic": True}, "previews": {}}


def google(i, kind, combos=(), **more):
    return dict({"id": i, "kind": kind, "account": "Acme", "campaign": "Brand", "adGroup": "acme", "served": bool(combos), "impressions": 5, "strength": "",
                 "headlines": ["Acme Cream"], "descriptions": ["Soothes skin."], "longHeadlines": [], "finalUrl": "https://acme.test", "path1": "", "path2": "",
                 "ext": {}, "pins": {}, "combos": list(combos)}, **more)


TEXT = {"cat": "TEXT", "imp": 9, "rank": 1, "parts": [{"f": "HEADLINE_1", "t": "TEXT", "x": "Text headline"}]}
IMAGE = {"cat": "IMAGE", "imp": 3, "rank": 1, "parts": [{"f": "HEADLINE_1", "t": "TEXT", "x": "Image headline"}, {"f": "MARKETING_IMAGE", "t": "IMAGE", "img": "assets/a.webp"}]}
PAYLOAD = {
    "client": "Acme", "domain": "acme.test", "source": "api", "dateRange": "Last 30 Days", "exportedAt": "2026-01-01 10:00", "builtAt": "2026-01-01 10:00", "logos": {}, "businesses": {},
    "previewLinks": {}, "performance": [],
    "ads": [google(1, "RSA"), google(2, "PMAX", [TEXT, IMAGE]), google(3, "DG"), google(4, "RSA", headlines=[])],
    "meta": {"account": {"name": "Acme"}, "pulledAt": "2026-01-01 10:00", "ads": [META, dict(META, id="m2", placements={"networks": ["instagram"], "positions": ["ig:story"]})], "log": []},
    "reddit": {"account": {"name": "Acme", "icon": ""}, "pulledAt": "2026-01-01 10:00", "log": [], "ads": [
        {"id": "r1", "name": "Post", "headline": "Hello", "body": "", "status": "active", "format": "image", "images": ["assets/a.webp"], "cards": [], "link": "https://acme.test", "cta": "Shop"}]},
    "gpt": {"account": {"name": "Acme", "brand": "Acme", "icon": ""}, "pulledAt": "2026-01-01 10:00", "log": [], "ads": [
        {"id": "c1", "name": "Card", "title": "Cream", "body": "Soft", "status": "active", "format": "single", "images": [], "link": "https://acme.test"}]},
}


def site(tmp_path, payload):
    from PIL import Image
    (tmp_path / "assets").mkdir(exist_ok=True)
    Image.new("RGB", (400, 400), "#cc3333").save(tmp_path / "assets" / "a.webp")
    page = tmp_path / "_export.html"
    page.write_text((ROOT / "dashboard" / "template.html").read_text(encoding="utf-8").replace("__CLIENT__", "Acme").replace("/*__DATA__*/null", json.dumps(payload)), encoding="utf-8")
    return page


@pytest.fixture(scope="module")
def browser_ok():
    api = pytest.importorskip("playwright.sync_api")
    try:
        with api.sync_playwright() as p:
            p.chromium.launch(executable_path=previews.chromium(), args=["--no-sandbox"]).close()
    except Exception as e:  # noqa: BLE001
        pytest.skip(f"no Chromium here: {str(e).splitlines()[0]}")


def test_a_picture_of_every_ad_and_only_new_ones_are_taken_again(browser_ok, tmp_path, capsys):
    from PIL import Image
    page, shots = site(tmp_path, PAYLOAD), tmp_path / "shots"
    pics = previews.capture(page, PAYLOAD, shots)
    assert set(pics) == {("google", "1"), ("google", "2"), ("google", "3"), ("meta", "m1"), ("meta", "m2"), ("reddit", "r1"), ("gpt", "c1")}     # ad 4 has no headline to draw
    size = {k: Image.open(v).size for k, v in pics.items()}
    assert {w for w, _ in size.values()} == {570}
    assert size[("meta", "m2")][1] / 570 > 1.7                                                     # runs only in Stories, so the tall card
    red = lambda k: sum(1 for r, g, b in Image.open(pics[k]).convert("RGB").resize((60, 60)).getdata() if r > 180 and g < 90 and b < 90)  # noqa: E731
    assert all(red(k) > 300 for k in (("google", "2"), ("meta", "m1"), ("meta", "m2"), ("reddit", "r1")))     # the ad's own image is in it
    assert "7 of 8 ads, 7 taken" in capsys.readouterr().out
    changed = json.loads(json.dumps(PAYLOAD))
    changed["meta"]["ads"][0]["headline"] = ["New words"]
    again = previews.capture(site(tmp_path, changed), changed, shots)
    assert "7 of 8 ads, 1 taken" in capsys.readouterr().out
    assert again[("meta", "m1")] != pics[("meta", "m1")] and again[("meta", "m2")] == pics[("meta", "m2")]
    assert {f.name for f in shots.iterdir()} == {f.name for f in again.values()}                   # the replaced picture is gone


def test_an_image_that_did_not_load_is_tried_again(browser_ok, tmp_path, capsys):
    page = site(tmp_path, PAYLOAD)
    img = tmp_path / "assets" / "a.webp"
    good = img.read_bytes()
    img.unlink()
    previews.capture(page, PAYLOAD, tmp_path / "shots")
    assert "4 with an image that would not load" in capsys.readouterr().out
    img.write_bytes(good)
    previews.capture(page, PAYLOAD, tmp_path / "shots")
    assert "7 of 8 ads, 4 taken" in capsys.readouterr().out


def test_out_of_time_or_out_of_browser_never_stops_the_build(browser_ok, tmp_path, monkeypatch, capsys):
    page = site(tmp_path, PAYLOAD)
    assert previews.capture(page, PAYLOAD, tmp_path / "shots", budget=-1) == {}
    assert "7 left for the next build" in capsys.readouterr().out
    monkeypatch.setenv("CHROMIUM_PATH", str(tmp_path / "nothing"))
    assert previews.capture(page, PAYLOAD, tmp_path / "shots") == {}
    assert "ad pictures stopped" in capsys.readouterr().out
