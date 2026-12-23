"""The dashboard's ads as an Excel workbook (clients with `"download": true`): a sheet per platform with a row per ad and a picture
of its preview (previews.py), and a Copy check sheet with a row per issue. Built with each refresh, from the same data the page shows."""
import math
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from openpyxl import Workbook
from openpyxl.drawing.image import Image
from openpyxl.drawing.spreadsheet_drawing import AnchorMarker, TwoCellAnchor
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.utils.units import pixels_to_EMU
from openpyxl.writer.excel import ExcelWriter

FILE = "ads.xlsx"
HEAD_FILL = PatternFill("solid", fgColor="1F2937")
HEAD_FONT = Font(bold=True, color="FFFFFF")
WRAP = Alignment(wrap_text=True, vertical="top")
MAX_CELL = 32000  # Excel's limit is 32,767 characters a cell
PIC_COL, PIC_W, PIC_H, PIC_PAD = 46, 316, 430, 4  # the Preview column's width in characters (327 px), and the picture's largest size in it in px
MAX_ROW_PT = 409  # Excel's tallest row


def _lines(xs):
    return "\n".join(str(x) for x in (xs or []) if x not in (None, ""))


def _copy(ad):
    c = ad.get("copy") or {}
    p = c.get("promos") or {}
    issues = c.get("issues") or []
    return (", ".join(x["code"] for x in p.get("codes") or []),
            _lines(sorted({o["text"] for o in p.get("offers") or []})),
            len(issues))


def _issue_text(i):
    word = i["text"][i["o"]:i["o"] + i["n"]]
    fix = (" → " + " / ".join(i["fix"][:2])) if i.get("fix") else ""
    return f'{i["kind"]}: "{word}"{fix}'


def _google_rows(ads):
    for a in ads:
        e = a.get("ext") or {}
        codes, offers, n = _copy(a)
        promo_assets = [" ".join([p.get("x") or ""] + [x for x in p.get("l") or [] if x and x != "unknown"]).strip() for p in e.get("promotions") or []]
        yield [a.get("id"), a.get("kind"), a.get("account"), a.get("campaign"), a.get("adGroup"),
               "Yes" if a.get("served") else "No", a.get("impressions") or 0, a.get("strength") or "",
               _lines(a.get("headlines")), _lines(a.get("longHeadlines")), _lines(a.get("descriptions")),
               a.get("finalUrl") or "", "/".join(x for x in (a.get("path1"), a.get("path2")) if x),
               _lines(" | ".join([s.get("x") or ""] + list(s.get("l") or [])) for s in e.get("sitelinks") or []),
               _lines(e.get("callouts")), _lines(promo_assets), codes, offers, n]


GOOGLE_COLS = [("Ad ID", 16), ("Type", 10), ("Account", 18), ("Campaign", 28), ("Ad group", 24), ("Served", 8), ("Impressions", 11),
               ("Ad strength", 11), ("Headlines", 40), ("Long headlines", 40), ("Descriptions", 50), ("Final URL", 40), ("Path", 16),
               ("Sitelinks", 40), ("Callouts", 26), ("Promotion assets", 30), ("Promo codes", 14), ("Offers in the copy", 24), ("Copy issues", 10)]


def _meta_rows(ads):
    for a in ads:
        codes, offers, n = _copy(a)
        en = a.get("enhancements") or {}
        items = en.get("items") or []
        group = lambda g, on: ", ".join(i["label"] for i in items if i.get("group") == g and bool(i.get("on")) == on)  # noqa: E731
        o = a.get("optimization") or {}
        pl = a.get("placements") or {}
        yield [a.get("id"), a.get("name"), a.get("status"), a.get("created"), a.get("campaign"), a.get("adset"), a.get("objective"),
               a.get("format"), _lines(a.get("primary")), _lines(a.get("headline")), _lines(a.get("description")),
               a.get("ctaText") or a.get("cta") or "", a.get("link") or "",
               "Automatic" if pl.get("automatic") else ", ".join(pl.get("networks") or []),
               group("setup", True), group("setup", False), group("creative", True), group("creative", False),
               o.get("goal") or "", o.get("bid") or "", codes, offers, n]


META_COLS = [("Ad ID", 20), ("Ad name", 30), ("Status", 14), ("Created", 11), ("Campaign", 28), ("Ad set", 26), ("Objective", 16),
             ("Format", 9), ("Primary text", 60), ("Headline", 36), ("Description", 40), ("Call to action", 14), ("Link", 36),
             ("Placements", 18), ("Creative setup on", 18), ("Creative setup off", 18), ("Advantage+ enhancements on", 30),
             ("Advantage+ enhancements off", 30), ("Goal", 16), ("Bid strategy", 16), ("Promo codes", 14), ("Offers in the copy", 24), ("Copy issues", 10)]


def _other_rows(ads):
    for a in ads:
        codes, offers, n = _copy(a)
        yield [a.get("id"), a.get("name") or "", a.get("status") or "", a.get("campaign") or "",
               a.get("headline") or a.get("title") or "", a.get("body") or "", a.get("link") or a.get("url") or "", codes, offers, n]


OTHER_COLS = [("Ad ID", 20), ("Ad name", 30), ("Status", 14), ("Campaign", 28), ("Headline", 40), ("Text", 60), ("Link", 36),
              ("Promo codes", 14), ("Offers in the copy", 24), ("Copy issues", 10)]


class Picture(Image):
    """An ad's picture, stored under its own file name, so that ads with the same preview share one copy in the workbook."""
    @property
    def path(self):
        return f"/xl/media/{Path(self.ref).stem}.{self.format}"


class Writer(ExcelWriter):
    def _write_images(self):
        self._images = list({i.path: i for i in self._images}.values())
        super()._write_images()


def _text_height(values, cols):
    """The height in points the row's text needs, wrapped to its columns: a row with a height of its own no longer grows by itself."""
    lines = max((sum(max(1, math.ceil(len(x) / max(1, w - 1))) for x in str(v).split("\n")) for v, (_, w) in zip(values, cols) if v not in (None, "")), default=1)
    return min(MAX_ROW_PT, 15 * lines + 2)


def _add_pictures(ws, cols, pics):
    """Put each row's picture in its Preview cell, tied to the cell so that it moves, sorts and is filtered out with its row."""
    at = [c for c, _ in cols].index("Preview")
    for n, pic in enumerate(pics, 2):
        tall = _text_height([c.value for c in ws[n]], cols)
        if pic:
            img = Picture(str(pic))
            k = min(PIC_W / img.width, PIC_H / img.height, 1)
            w, h = round(img.width * k), round(img.height * k)
            start = AnchorMarker(col=at, row=n - 1, colOff=pixels_to_EMU(PIC_PAD), rowOff=pixels_to_EMU(PIC_PAD))
            end = AnchorMarker(col=at, row=n - 1, colOff=pixels_to_EMU(PIC_PAD + w), rowOff=pixels_to_EMU(PIC_PAD + h))
            img.anchor = TwoCellAnchor(editAs="twoCell", _from=start, to=end)
            ws.add_image(img)
            tall = max(tall, (h + 2 * PIC_PAD) * 0.75)
        ws.row_dimensions[n].height = tall


def _sheet(wb, title, cols, rows, pics=None):
    ws = wb.create_sheet(title)
    ws.append([c for c, _ in cols])
    for cell in ws[1]:
        cell.fill, cell.font = HEAD_FILL, HEAD_FONT
    for r in rows:
        ws.append([(v[:MAX_CELL] if isinstance(v, str) else v) for v in r])
    for i, (_, w) in enumerate(cols, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    for row in ws.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = WRAP
    ws.freeze_panes = "B2"
    ws.auto_filter.ref = ws.dimensions
    if pics:
        _add_pictures(ws, cols, pics)
    return ws


def workbook(payload, pics=None):
    """The workbook for one dashboard payload. `pics`: {(platform, ad id): picture file} from previews.capture; without any there is no Preview column."""
    wb = Workbook()
    wb.remove(wb.active)
    drop = set()  # columns this dashboard shows no part of, so none in its Excel either
    if payload.get("hideStrength"):
        drop.add("Ad strength")
    if payload.get("hideCopyCheck"):
        drop.add("Copy issues")

    def keep(cols, rows):
        idx = [k for k, c in enumerate(cols) if c[0] not in drop]
        return [cols[k] for k in idx], (lambda ads: ([r[k] for k in idx] for r in rows(ads)))

    gcols, grows = keep(GOOGLE_COLS, _google_rows)
    plats = [("Google", "g", payload.get("ads") or [], gcols, grows)]
    for key, title, cols, rows in (("meta", "Meta", META_COLS, _meta_rows), ("reddit", "Reddit", OTHER_COLS, _other_rows),
                                   ("gpt", "ChatGPT", OTHER_COLS, _other_rows)):
        ads = (payload.get(key) or {}).get("ads") or []
        if ads:
            plats.append((title, key, ads) + keep(cols, rows))
    issues = []
    for title, key, ads, cols, rows in plats:
        if pics:
            mine = [pics.get(("google" if key == "g" else key, str(a.get("id")))) for a in ads]
            _sheet(wb, title, cols[:1] + [("Preview", PIC_COL)] + cols[1:],
                   (r[:1] + ["" if p else "No preview"] + r[1:] for r, p in zip(rows(ads), mine)), mine)
        else:
            _sheet(wb, title, cols, rows(ads))
        for a in ads:
            for i in (a.get("copy") or {}).get("issues") or []:
                issues.append([title, str(a.get("id")), a.get("name") or a.get("campaign") or "", a.get("status") or ("Served" if a.get("served") else ""),
                               i["field"], _issue_text(i), i.get("msg") or "", i["text"]])
    if not payload.get("hideCopyCheck"):
        _sheet(wb, "Copy check", [("Platform", 10), ("Ad ID", 20), ("Ad", 30), ("Status", 12), ("Field", 16), ("Issue", 34), ("Why", 50), ("Text", 70)], issues)
    return wb


def write(payload, path, pics=None):
    wb = workbook(payload, pics)
    with ZipFile(path, "w", ZIP_DEFLATED, allowZip64=True) as z:
        Writer(wb, z).save()
