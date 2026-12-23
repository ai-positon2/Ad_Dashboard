"""export_xlsx.py: a sheet per platform with a row per ad, and no copy check sheet.

    python tests/test_export_xlsx.py      (or pytest)
"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from openpyxl import load_workbook  # noqa: E402

import export_xlsx  # noqa: E402

ISSUE = {"field": "Headline", "text": "Subsribe and Save", "o": 0, "n": 8, "kind": "Spelling", "msg": "Possible spelling mistake found.", "fix": ["Subscribe"]}
PAYLOAD = {
    "ads": [{"id": 1, "kind": "RSA", "account": "Acme", "campaign": "Brand", "adGroup": "acme", "served": True, "active": True, "why": "", "impressions": 20,
             "strength": "Good", "headlines": ["Acme Cream", "Get 20% Off"], "descriptions": ["Soothes skin."], "finalUrl": "https://acme.test",
             "path1": "shop", "ext": {"sitelinks": [{"x": "Shop", "l": ["All products"]}], "callouts": ["Free shipping"],
                                      "promotions": [{"x": "15% off the kit", "l": ["unknown"]}]},
             "copy": {"issues": [], "promos": {"codes": [], "offers": [{"kind": "Percent off", "text": "Get 20% Off"}]}}}],
    "meta": {"ads": [{"id": "m1", "name": "Static 1", "status": "PAUSED", "active": False, "why": "Paused", "campaign": "Sales", "adset": "Feed", "format": "image",
                      "primary": ["Use code GLOW20"], "headline": ["Subsribe and Save"], "description": [], "ctaText": "Shop now",
                      "enhancements": {"items": [{"label": "Site links", "group": "setup", "on": False}, {"label": "Add music", "group": "creative", "on": True}]},
                      "optimization": {"goal": "Purchases", "bid": "Highest volume"}, "placements": {"automatic": True},
                      "copy": {"issues": [ISSUE], "promos": {"codes": [{"code": "GLOW20", "field": "Primary text"}], "offers": []}}}]},
    "reddit": {"ads": []},
}


def test_a_sheet_per_platform_and_no_copy_check_sheet():
    path = Path(tempfile.mkdtemp()) / "ads.xlsx"
    export_xlsx.write(PAYLOAD, path)
    wb = load_workbook(path)
    assert wb.sheetnames == ["Google", "Meta"]                                   # an empty platform gets no sheet, and the copy check is only on the page
    g = {h.value: c.value for h, c in zip(wb["Google"][1], wb["Google"][2])}
    assert (g["Headlines"], g["Sitelinks"], g["Promotion assets"], g["Offers in the copy"], g["Status"]) == (
        "Acme Cream\nGet 20% Off", "Shop | All products", "15% off the kit", "Get 20% Off", "Active")
    m = {h.value: c.value for h, c in zip(wb["Meta"][1], wb["Meta"][2])}
    assert (m["Status"], m["Promo codes"], m["Creative setup off"], m["Advantage+ enhancements on"], m["Placements"], m["Copy issues"]) == (
        "Paused", "GLOW20", "Site links", "Add music", "Automatic", 1)


def test_no_ad_strength_column_when_the_dashboard_hides_it():
    path = Path(tempfile.mkdtemp()) / "ads.xlsx"
    export_xlsx.write(dict(PAYLOAD, hideStrength=True), path)
    ws = load_workbook(path)["Google"]
    heads = [c.value for c in ws[1]]
    assert "Ad strength" not in heads and len(ws[2]) == len(heads)
    assert dict(zip(heads, [c.value for c in ws[2]]))["Headlines"] == "Acme Cream\nGet 20% Off"



def test_a_dashboard_with_the_copy_check_hidden_has_no_copy_issues_column():
    from openpyxl import load_workbook
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "x.xlsx"
        export_xlsx.write(dict(PAYLOAD, hideCopyCheck=True), path)
        wb = load_workbook(path)
        assert all("Copy issues" not in [c.value for c in ws[1]] for ws in wb)


def test_the_running_ads_come_first():
    with tempfile.TemporaryDirectory() as d:
        path, meta = Path(d) / "x.xlsx", PAYLOAD["meta"]["ads"][0]
        export_xlsx.write(dict(PAYLOAD, meta={"ads": [meta, dict(meta, id="m2", active=True, why=""), dict(meta, id="m3", why="Ended")]}), path)
        assert [(r[0].value, r[2].value) for r in load_workbook(path)["Meta"].iter_rows(min_row=2)] == [("m2", "Active"), ("m1", "Paused"), ("m3", "Ended")]


def _pic(folder, name, size):
    from PIL import Image
    p = Path(folder) / name
    Image.new("RGB", size, "#3366cc").save(p, "JPEG")
    return p


def test_each_ad_has_its_picture_in_its_own_row():
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "x.xlsx"
        tall, wide = _pic(d, "tall.jpg", (570, 1010)), _pic(d, "wide.jpg", (570, 300))
        meta = PAYLOAD["meta"]["ads"][0]
        pay = dict(PAYLOAD, meta={"ads": [meta, dict(meta, id="m2"), dict(meta, id="m3"), dict(meta, id="m4", primary=["line"] * 25)]})
        export_xlsx.write(pay, path, {("google", "1"): wide, ("meta", "m1"): tall, ("meta", "m3"): tall})
        wb = load_workbook(path)
        g, m = wb["Google"], wb["Meta"]
        assert [c.value for c in m[1]][:3] == ["Ad ID", "Preview", "Ad name"] and [c.value for c in m["C"]][1] == "Static 1"
        assert [c.value for c in m["B"]] == ["Preview", None, "No preview", None, "No preview"]    # said, not left blank
        at = [(i.anchor._from.col, i.anchor._from.row, i.anchor.to.col, i.anchor.to.row, i.anchor.editAs) for i in m._images]
        assert at == [(1, 1, 1, 1, "twoCell"), (1, 3, 1, 3, "twoCell")]                           # inside its own cell, and hidden with it by a filter
        for ws in (g, m):
            for i in ws._images:
                a, row = i.anchor, ws.row_dimensions[i.anchor._from.row + 1].height
                w, h = (a.to.colOff - a._from.colOff) / 9525, (a.to.rowOff - a._from.rowOff) / 9525
                assert abs(w / h - i.width / i.height) < 0.01 and a.to.rowOff / 9525 * 0.75 <= row <= 409
        assert m.row_dimensions[5].height >= 25 * 15                                                # a row with no picture still fits its text
        import zipfile
        assert len([n for n in zipfile.ZipFile(path).namelist() if n.startswith("xl/media/")]) == 2  # the same picture is stored once


if __name__ == "__main__":
    test_a_sheet_per_platform_and_no_copy_check_sheet()
    test_no_ad_strength_column_when_the_dashboard_hides_it()
    print("ok")
