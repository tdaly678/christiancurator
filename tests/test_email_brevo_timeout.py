"""Brevo timeouts on the daily email must not crash the step or send twice.

Dec 11 2026: POST /v3/emailCampaigns (create) got no answer in 30s, the
ReadTimeout escaped send_campaign(), and the step failed with no record of
whether Brevo had created the campaign.

Run: python3 -m pytest tests/test_email_brevo_timeout.py
"""
import sys
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import requests  # noqa: E402

from curator import email_sender as es  # noqa: E402

DAY = date(2026, 12, 11)
NAME = "Christian Curator | December 11, 2026"


def camp(cid, status, name=NAME):
    return {"id": cid, "name": name, "status": status,
            "createdAt": "2026-12-11T10:07:20Z", "recipients": {"lists": [2]}}


def ok(body=None):
    return mock.Mock(raise_for_status=mock.Mock(), json=lambda: body or {})


def http_error(status):
    err = requests.exceptions.HTTPError(str(status),
                                        response=mock.Mock(status_code=status, text=""))
    resp = mock.Mock()
    resp.raise_for_status = mock.Mock(side_effect=err)
    return resp


class Brevo:
    """A fake Brevo: campaigns live in self.campaigns; calls are scripted."""

    def __init__(self, campaigns=()):
        self.campaigns = list(campaigns)
        self.create_script = []   # exceptions or "ok" or "ok_but_timeout"
        self.send_script = []     # exceptions or "ok" or "ok_but_timeout"
        self.creates = 0
        self.sends = 0
        self.next_id = 300

    def get(self, url, **kw):
        return ok({"campaigns": [dict(c) for c in reversed(self.campaigns)]})

    def post(self, url, **kw):
        if url == es.BREVO_API_URL:
            self.creates += 1
            action = self.create_script.pop(0) if self.create_script else "ok"
            if action in ("ok", "ok_but_timeout"):
                self.campaigns.append(camp(self.next_id, "draft"))
                self.next_id += 1
            if action == "ok":
                return ok({"id": self.next_id - 1})
            if action == "ok_but_timeout":
                raise requests.exceptions.ReadTimeout("slow")
            raise action
        cid = int(url.rstrip("/").split("/")[-2])
        self.sends += 1
        action = self.send_script.pop(0) if self.send_script else "ok"
        if action in ("ok", "ok_but_timeout"):
            for c in self.campaigns:
                if c["id"] == cid:
                    c["status"] = "sent"
        if action == "ok":
            return ok()
        if action == "ok_but_timeout":
            raise requests.exceptions.ReadTimeout("slow")
        raise action

    def run(self, force=False):
        with mock.patch.object(es, "BREVO_API_KEY", "k"), \
                mock.patch.object(es, "BREVO_SENDER_EMAIL", "a@b.c"), \
                mock.patch.object(es, "edition_date", return_value=DAY), \
                mock.patch.object(es, "email_skip_notice", return_value=None), \
                mock.patch.object(es.requests, "get", side_effect=self.get), \
                mock.patch.object(es.requests, "post", side_effect=self.post), \
                mock.patch.object(es.time, "sleep"):
            return es.send_campaign("Subject", "<html></html>", force=force)

    def sent(self):
        return [c for c in self.campaigns if c["status"] == "sent"]


TIMEOUT = requests.exceptions.ReadTimeout("slow")


class CreateTimeoutTests(unittest.TestCase):
    def test_dec_11_replay_create_timed_out_but_brevo_made_the_draft(self):
        b = Brevo()
        b.create_script = ["ok_but_timeout"]
        self.assertTrue(b.run(force=True))  # the daily step calls with force=True
        self.assertEqual(b.creates, 1)      # no second campaign
        self.assertEqual(len(b.campaigns), 1)
        self.assertEqual(len(b.sent()), 1)

    def test_create_timed_out_and_nothing_was_created_retries_once(self):
        b = Brevo()
        b.create_script = [TIMEOUT, "ok"]
        self.assertTrue(b.run(force=True))
        self.assertEqual(b.creates, 2)
        self.assertEqual(len(b.campaigns), 1)
        self.assertEqual(len(b.sent()), 1)

    def test_create_keeps_timing_out_gives_up_without_sending(self):
        b = Brevo()
        b.create_script = [TIMEOUT, TIMEOUT, TIMEOUT]
        self.assertFalse(b.run(force=True))
        self.assertEqual(b.creates, 3)
        self.assertEqual(b.sends, 0)

    def test_create_5xx_is_reconciled(self):
        b = Brevo()

        calls = {"n": 0}
        real_post = b.post

        def post(url, **kw):
            if url == es.BREVO_API_URL and calls["n"] == 0:
                calls["n"] += 1
                b.creates += 1
                b.campaigns.append(camp(300, "draft"))
                return http_error(502)
            return real_post(url, **kw)

        b.post = post
        self.assertTrue(b.run(force=True))
        self.assertEqual(len(b.campaigns), 1)
        self.assertEqual(len(b.sent()), 1)

    def test_create_timeout_then_brevo_unreachable_does_not_retry(self):
        b = Brevo()
        b.create_script = [TIMEOUT, "ok"]
        gets = {"n": 0}

        def get(url, **kw):
            gets["n"] += 1
            raise requests.exceptions.ConnectionError("down")

        b.get = get
        self.assertFalse(b.run(force=True))
        self.assertEqual(b.creates, 1)
        self.assertEqual(b.sends, 0)

    def test_create_400_is_not_retried(self):
        b = Brevo()

        def post(url, **kw):
            b.creates += 1
            return http_error(400)

        b.post = post
        self.assertFalse(b.run(force=True))
        self.assertEqual(b.creates, 1)

    def test_leftover_draft_from_an_earlier_attempt_is_reused(self):
        b = Brevo([camp(250, "draft")])
        b.create_script = ["ok_but_timeout"]
        self.assertTrue(b.run(force=True))
        self.assertEqual(len(b.sent()), 1)

    def test_other_days_draft_is_not_reused(self):
        b = Brevo([camp(240, "draft", name="Christian Curator | December 10, 2026")])
        b.create_script = [TIMEOUT, "ok"]
        self.assertTrue(b.run(force=True))
        self.assertEqual(b.creates, 2)
        self.assertEqual([c["id"] for c in b.sent()], [300])


class SendNowTimeoutTests(unittest.TestCase):
    def test_sendnow_timed_out_but_went_out_is_success_without_resend(self):
        b = Brevo()
        b.send_script = ["ok_but_timeout"]
        self.assertTrue(b.run(force=True))
        self.assertEqual(b.sends, 1)
        self.assertEqual(len(b.sent()), 1)

    def _timed_out_send_left_in(self, status):
        """sendNow is carried out by Brevo but the answer times out, and the
        campaign shows `status` afterwards."""
        b = Brevo()
        real_post = b.post

        def post(url, **kw):
            try:
                return real_post(url, **kw)
            finally:
                if url != es.BREVO_API_URL:
                    for c in b.campaigns:
                        c["status"] = status

        b.post = post
        b.send_script = ["ok_but_timeout"]
        return b

    def test_dec_11_rerun_sendnow_timed_out_but_campaign_306_was_sent(self):
        # 5:24 AM ET rerun: campaign 306 was created, sendNow timed out (30s),
        # and Brevo still delivered it (5:33 AM ET).
        b = self._timed_out_send_left_in("sent")
        b.next_id = 306
        self.assertTrue(b.run(force=True))
        self.assertEqual([c["id"] for c in b.campaigns], [306])
        self.assertEqual(b.sends, 1)

    def test_sendnow_timed_out_and_campaign_queued_is_success_without_resend(self):
        b = self._timed_out_send_left_in("queued")
        self.assertTrue(b.run(force=True))
        self.assertEqual(b.sends, 1)

    def test_sendnow_timed_out_and_campaign_in_process_is_success_without_resend(self):
        b = self._timed_out_send_left_in("in_process")
        self.assertTrue(b.run(force=True))
        self.assertEqual(b.sends, 1)

    def test_sendnow_timed_out_and_campaign_id_listed_as_string(self):
        b = self._timed_out_send_left_in("sent")
        real_get = b.get

        def get(url, **kw):
            resp = real_get(url, **kw)
            body = resp.json()
            for c in body["campaigns"]:
                c["id"] = str(c["id"])
            return ok(body)

        b.get = get
        self.assertTrue(b.run(force=True))
        self.assertEqual(b.sends, 1)

    def test_sendnow_timed_out_and_still_draft_retries(self):
        b = Brevo()
        b.send_script = [TIMEOUT, "ok"]
        self.assertTrue(b.run(force=True))
        self.assertEqual(b.sends, 2)
        self.assertEqual(len(b.sent()), 1)

    def test_sendnow_connection_error_still_draft_then_gives_up(self):
        b = Brevo()
        err = requests.exceptions.ConnectionError("reset")
        b.send_script = [err, err, err]
        self.assertFalse(b.run(force=True))
        self.assertEqual(b.sends, 3)
        self.assertEqual(b.sent(), [])

    def test_sendnow_timeout_and_status_unknown_does_not_retry(self):
        b = Brevo()
        b.send_script = ["ok_but_timeout"]
        real_get = b.get
        state = {"after_send": False}
        real_post = b.post

        def post(url, **kw):
            try:
                return real_post(url, **kw)
            finally:
                if url != es.BREVO_API_URL:
                    state["after_send"] = True

        def get(url, **kw):
            if state["after_send"]:
                raise requests.exceptions.ReadTimeout("slow")
            return real_get(url, **kw)

        b.post, b.get = post, get
        self.assertFalse(b.run(force=True))
        self.assertEqual(b.sends, 1)



class TodaysCampaignLookupTests(unittest.TestCase):
    """Today's sent campaign (306 on Dec 11) must be found by name."""

    def _lookup(self, campaigns):
        with mock.patch.object(es, "BREVO_API_KEY", "k"), \
                mock.patch.object(es, "edition_date", return_value=DAY), \
                mock.patch.object(es.requests, "get",
                                  return_value=ok({"campaigns": campaigns})):
            return es.brevo_sent_campaign()

    def test_sent_campaign_306_found_by_name_without_recipient_detail(self):
        c = {"id": 306, "name": NAME, "status": "sent",
             "sentDate": "2026-12-11T10:33:00Z"}
        self.assertEqual(self._lookup([c])["id"], 306)

    def test_queued_campaign_306_found_by_name(self):
        c = {"id": 306, "name": NAME, "status": "queued",
             "createdAt": "2026-12-11T10:24:30Z"}
        self.assertEqual(self._lookup([c])["id"], 306)

    def test_named_campaign_reconciliation_sees_sent_306(self):
        todays = es._todays_named_campaigns([camp(306, "sent")], DAY)
        self.assertTrue(any(es._status(c) in es.SENT_STATUSES for c in todays))

    def test_later_unforced_run_does_not_duplicate_sent_306(self):
        b = Brevo([camp(306, "sent")])
        self.assertFalse(b.run(force=False))
        self.assertEqual(b.creates, 0)
        self.assertEqual(b.sends, 0)

class TimeoutSettingTests(unittest.TestCase):
    def test_write_calls_wait_longer_than_30s(self):
        b = Brevo()
        seen = []
        real_post = b.post

        def post(url, **kw):
            seen.append(kw.get("timeout"))
            return real_post(url, **kw)

        b.post = post
        self.assertTrue(b.run(force=True))
        for t in seen:
            self.assertEqual(t, es.BREVO_WRITE_TIMEOUT)
            self.assertGreater(t[1], 30)

    def test_campaign_name_matches_payload(self):
        self.assertEqual(es.campaign_name(DAY), NAME)


if __name__ == "__main__":
    unittest.main()
