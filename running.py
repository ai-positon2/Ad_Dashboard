"""Which ads are really running, by one rule for every platform: switched on at every level, approved, inside its dates, and shown to someone in the last 7 days.

Each API pull leaves what it read on the ad as `run`: {why, seen, starts, ends}. `why` is the platform's own reason the ad does not run ("" when it says it does),
`seen` the impressions since 7 days ago (None when that could not be read). mark() turns it into `active` and `why` at every rebuild, so an ad whose end date
passes between two pulls leaves the Active section too.
"""
import calendar
import re
import time

DAYS = 7
UNSEEN = f"Not shown in last {DAYS} days"
GOOGLE_WHY = {"CAMPAIGN_ENDED": "Campaign ended", "CAMPAIGN_PENDING": "Campaign not started", "CAMPAIGN_PAUSED": "Campaign paused", "CAMPAIGN_REMOVED": "Campaign removed",
              "AD_GROUP_PAUSED": "Ad group paused", "AD_GROUP_REMOVED": "Ad group removed", "AD_GROUP_AD_PAUSED": "Paused", "AD_GROUP_AD_REMOVED": "Removed",
              "AD_GROUP_AD_DISAPPROVED": "Disapproved", "AD_GROUP_AD_UNDER_REVIEW": "In review", "ASSET_GROUP_PAUSED": "Paused", "ASSET_GROUP_REMOVED": "Removed",
              "ASSET_GROUP_DISAPPROVED": "Disapproved", "ASSET_GROUP_UNDER_REVIEW": "In review"}
GOOGLE_OFF = {"PAUSED": "Paused", "REMOVED": "Removed", "PENDING": "Waiting to start", "NOT_ELIGIBLE": "Not eligible to run"}


def epoch(v):
    """Seconds since 1970 from a number or an ISO time ("2026-10-01T10:00:00-0700", "...Z", "...+00:00"); 0 when there is none."""
    if isinstance(v, (int, float)) or str(v or "").isdigit():
        return int(v)
    m = re.match(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.\d+)?(?:([+-])(\d\d):?(\d\d)|Z)?$", str(v or ""))
    if not m:
        return 0
    off = (int(m.group(3)) * 60 + int(m.group(4))) * 60 * (1 if m.group(2) == "+" else -1) if m.group(2) else 0
    return max(0, calendar.timegm(time.strptime(m.group(1), "%Y-%m-%dT%H:%M:%S")) - off)


def facts(why, seen, starts=(), ends=()):
    """What a pull knows about an ad. Several levels can carry dates: it runs from the latest start to the earliest end."""
    return {"why": why, "seen": seen, "starts": max([epoch(s) for s in starts] or [0]), "ends": min([e for e in map(epoch, ends) if e] or [0])}


def google_facts(rec):
    """From [primary status, its reasons, impressions] (gads_api.delivery)."""
    status, reasons, seen = rec
    why = ""
    if status in GOOGLE_OFF:
        why = next((GOOGLE_WHY[r] for r in reasons if r in GOOGLE_WHY), GOOGLE_OFF[status])
    return facts(why, seen)


def judge(run, now):
    """(active, why not)."""
    if run["why"]:
        return False, run["why"]
    if run["ends"] and run["ends"] <= now:
        return False, "Ended"
    if run["starts"] > now:
        return False, "Not started yet"
    return (False, UNSEEN) if run["seen"] == 0 else (True, "")


def mark(payload, delivery=None, now=None):
    """Give every ad `active` and `why`. `delivery` is the Google pull's {"ad": {id: rec}, "ag": {id: rec}}; without it (the sheet, or a refused query)
    an ad counts as active only when Google reported combinations for it. Says how many ads it could not check."""
    now = now or time.time()
    for a in payload["ads"]:
        rec = ((delivery or {}).get("ag" if a["kind"] == "PMAX" else "ad") or {}).get(str(a["id"]))
        a["run"] = google_facts(rec) if rec else facts("" if a.get("served") else "Not confirmed as running", None)
    hold = (payload.get("meta") or {}).get("account") or {}
    held = ("Account payment issue" if hold.get("payment") else "Account on hold") if hold.get("hold") else ""
    for name, ads in [("Google", payload["ads"])] + [(n, (payload.get(k) or {}).get("ads") or []) for k, n in (("meta", "Meta"), ("reddit", "Reddit"), ("gpt", "ChatGPT"))]:
        blind = 0
        for a in ads:
            run = a.pop("run", None) or facts("", None)
            if name == "Meta" and held and not run["why"]:
                run["why"] = held
            a["active"], a["why"] = judge(run, now)
            blind += run["seen"] is None
        if ads:
            print(f"{name}: {sum(a['active'] for a in ads)} of {len(ads)} ads active" + (f"  ! {blind} could not be checked for impressions" if blind else ""))
