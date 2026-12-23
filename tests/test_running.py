"""running.py and the Google delivery read: only an ad that is on, approved, inside its dates and lately shown counts as active.

    python tests/test_running.py      (or pytest)
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import gads_api  # noqa: E402
import meta_api  # noqa: E402
import gpt_api  # noqa: E402
import running  # noqa: E402

NOW = running.epoch("2026-12-23T12:00:00Z")


def g(i, kind="RSA", served=True):
    return {"id": i, "kind": kind, "served": served}


def test_times_are_read_in_every_shape_the_platforms_use():
    assert running.epoch("2026-12-23T04:00:00-0800") == running.epoch("2026-12-23T12:00:00+00:00") == running.epoch("2026-12-23T12:00:00.123Z") == running.epoch(NOW) == NOW
    assert running.epoch(None) == running.epoch("") == running.epoch("soon") == running.epoch("1969-12-31T16:00:00-0800") == 0


def test_google_needs_an_eligible_status_and_recent_impressions():
    ads = [g("1"), g("2"), g("3"), g("4"), g("5", "DG", False), g("6", "PMAX"), g("7"), g("8", served=False)]
    running.mark({"ads": ads}, {"ad": {"1": ["ELIGIBLE", [], 9], "2": ["ELIGIBLE", [], 0], "3": ["NOT_ELIGIBLE", ["CAMPAIGN_ENDED"], 50], "4": ["NOT_ELIGIBLE", ["AD_GROUP_AD_DISAPPROVED"], 0],
                                       "5": ["LIMITED", ["AD_GROUP_AD_APPROVED_LABELED"], 3], "6": ["ELIGIBLE", [], 0]}, "ag": {"6": ["ELIGIBLE", [], 2]}}, NOW)
    assert [(a["active"], a["why"]) for a in ads] == [
        (True, ""), (False, "Not shown in last 7 days"), (False, "Campaign ended"), (False, "Disapproved"),
        (True, ""),                                       # a Demand Gen ad that runs is active, though Google reports no combinations for it
        (True, ""),                                       # an asset group is looked up among asset groups, not ads
        (True, ""), (False, "Not confirmed as running")]  # no answer about an ad: only what Google reported as shown counts
    assert all("run" not in a for a in ads)               # nothing of this goes to the page but the verdict


def test_an_ad_past_its_end_date_or_before_its_start_is_not_active():
    f = running.facts
    assert running.judge(f("", 9, ends=[None, "2026-12-23T11:00:00Z"]), NOW) == (False, "Ended")
    assert running.judge(f("", 9, ends=["2027-01-01T00:00:00Z", "2026-12-01T00:00:00Z"]), NOW) == (False, "Ended")        # the earliest end counts
    assert running.judge(f("", 0, starts=["2026-12-01T00:00:00Z", "2026-12-24T00:00:00Z"]), NOW) == (False, "Not started yet")
    assert running.judge(f("", 9, starts=["2026-12-01T00:00:00Z"], ends=["2026-12-24T00:00:00Z"]), NOW) == (True, "")
    assert running.judge(f("", None), NOW) == (True, "")                                                                # impressions unread: the platform's own status decides


def test_meta_says_active_after_the_ad_set_ended_and_when_the_account_is_on_hold():
    ad = {"id": "1", "effective_status": "ACTIVE", "campaign": {}, "adset": {"end_time": "2026-12-20T00:00:00-0800"}}
    ran, off = meta_api.run_facts(ad, {"1": 70}), meta_api.run_facts({"id": "2", "effective_status": "ADSET_PAUSED"}, {"2": 5})
    fine = meta_api.run_facts({"id": "3", "effective_status": "ACTIVE"}, {"3": 5})
    pay = {"ads": [], "meta": {"account": {"hold": ""}, "ads": [{"run": ran}, {"run": off}, {"run": dict(fine)}]}}
    running.mark(pay, None, NOW)
    assert [a["why"] for a in pay["meta"]["ads"]] == ["Ended", "Ad set paused", ""] and pay["meta"]["ads"][2]["active"]
    held = {"ads": [], "meta": {"account": {"hold": "x", "payment": True}, "ads": [{"run": dict(fine)}]}}
    running.mark(held, None, NOW)
    assert held["meta"]["ads"][0] == {"active": False, "why": "Account payment issue"}


def test_a_chatgpt_ad_still_in_review_is_not_active():
    on = {"status": "active"}
    assert gpt_api.run_facts(on, on, dict(on, id="a", review_status="in_review"), {"a": 3})["why"] == "In review"
    assert gpt_api.run_facts(on, on, dict(on, id="a", review_status="approved"), {"a": 3})["why"] == ""


class FakeGoogle:
    def __init__(self, refuse=""):
        self.refuse, self.asked = refuse, []

    def search(self, cid, q):
        self.asked.append(q)
        if self.refuse and self.refuse in q:
            raise gads_api.ApiError(400, '"message": "no"')
        if "FROM asset_group " in q:
            return [{"assetGroup": {"id": "6"}, "metrics": {"impressions": "2"}}] if "metrics" in q else [{"assetGroup": {"id": "6", "primaryStatus": "ELIGIBLE"}}]
        if "metrics" in q:
            return [{"adGroupAd": {"ad": {"id": "1"}}, "metrics": {"impressions": "4"}}, {"adGroupAd": {"ad": {"id": "1"}}, "metrics": {"impressions": "5"}}]
        return [{"adGroupAd": {"ad": {"id": "1"}, "primaryStatus": "ELIGIBLE"}}, {"adGroupAd": {"ad": {"id": "2"}, "primaryStatus": "NOT_ELIGIBLE", "primaryStatusReasons": ["CAMPAIGN_ENDED"]}}]


def test_google_delivery_joins_the_status_and_the_impressions():
    log = []
    assert gads_api.delivery(FakeGoogle(), {"id": "1", "tz": "America/New_York"}, log.append) == {
        "ad": {"1": ["ELIGIBLE", [], 9], "2": ["NOT_ELIGIBLE", ["CAMPAIGN_ENDED"], 0]}, "ag": {"6": ["ELIGIBLE", [], 2]}} and not log


def test_a_refused_google_query_is_said_and_never_read_as_no_impressions():
    log = []
    got = gads_api.delivery(FakeGoogle("metrics.impressions"), {"id": "1", "tz": "No/Where"}, log.append)
    assert got["ad"]["1"] == ["ELIGIBLE", [], None] and len(log) == 2 and "last-7-days" in log[0]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
