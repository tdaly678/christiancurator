"""No daily email on listed Eastern dates (curator/email_skip_dates.py); the
site still publishes. force_email never overrides a skip date.

Covers curator.email_sender.send_campaign / send_email,
scripts/send_daily_email.py (the --defer-email send path), send_email.py,
main.py's email step and scripts/morning_guard.py.

Run: python3 -m unittest tests.test_email_skip_dates
"""
import io
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import date, datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from curator import email_sender as es  # noqa: E402
from curator.email_skip_dates import EMAIL_SKIP_DATES  # noqa: E402
from scripts import send_daily_email  # noqa: E402
from scripts.morning_guard import RUN, decide  # noqa: E402

DEC4 = date(2026, 12, 4)
DEC3 = date(2026, 12, 3)


def brevo_get(campaigns=()):
    resp = mock.Mock(raise_for_status=mock.Mock(),
                     json=lambda: {"campaigns": list(campaigns), "count": len(campaigns)})
    return mock.Mock(return_value=resp)


def brevo_post():
    return mock.Mock(return_value=mock.Mock(raise_for_status=mock.Mock(),
                                            json=lambda: {"id": 202}))


class Keys:
    """Patch the Brevo credentials and pin the edition date."""

    def __init__(self, day):
        self.patches = [
            mock.patch.object(es, "BREVO_API_KEY", "k"),
            mock.patch.object(es, "BREVO_SENDER_EMAIL", "a@b.c"),
            mock.patch.object(es, "edition_date", return_value=day),
        ]

    def __enter__(self):
        for p in self.patches:
            p.start()

    def __exit__(self, *exc):
        for p in self.patches:
            p.stop()


def quiet(fn, *args, **kw):
    out = io.StringIO()
    with redirect_stdout(out):
        result = fn(*args, **kw)
    return result, out.getvalue()


class SkipListTests(unittest.TestCase):
    def test_dec_4_is_listed(self):
        self.assertIn("2026-12-04", EMAIL_SKIP_DATES)

    def test_notice_names_the_date_and_the_site(self):
        with mock.patch.object(es, "edition_date", return_value=DEC4):
            notice = es.email_skip_notice()
        self.assertIn("2026-12-04", notice)
        self.assertIn("site still publishes", notice)
        self.assertNotIn("—", notice)
        self.assertNotIn("–", notice)

    def test_no_notice_on_other_dates(self):
        with mock.patch.object(es, "edition_date", return_value=DEC3):
            self.assertIsNone(es.email_skip_notice())


class SendCampaignSkipTests(unittest.TestCase):
    def test_skip_date_never_calls_brevo(self):
        get, post = brevo_get(), brevo_post()
        with Keys(DEC4), mock.patch.object(es.requests, "get", get), \
             mock.patch.object(es.requests, "post", post):
            sent, out = quiet(es.send_campaign, "Subject", "<html></html>")
        self.assertFalse(sent)
        get.assert_not_called()
        post.assert_not_called()
        self.assertIn("2026-12-04", out)

    def test_force_does_not_override_skip(self):
        get, post = brevo_get(), brevo_post()
        with Keys(DEC4), mock.patch.object(es.requests, "get", get), \
             mock.patch.object(es.requests, "post", post):
            sent, _ = quiet(es.send_campaign, "Subject", "<html></html>", force=True)
        self.assertFalse(sent)
        get.assert_not_called()
        post.assert_not_called()

    def test_send_proceeds_on_a_non_skip_date(self):
        post = brevo_post()
        with Keys(DEC3), mock.patch.object(es.requests, "get", brevo_get()), \
             mock.patch.object(es.requests, "post", post):
            sent, _ = quiet(es.send_campaign, "Subject", "<html></html>")
        self.assertTrue(sent)
        self.assertEqual(post.call_count, 2)  # create, then sendNow

    def test_send_email_with_force_does_not_send(self):
        post = brevo_post()
        with Keys(DEC4), mock.patch.object(es, "prepare_email", return_value=("S", "<h/>")), \
             mock.patch.object(es.requests, "post", post):
            sent, _ = quiet(es.send_email, [], force=True)
        self.assertFalse(sent)
        post.assert_not_called()


class DeferredSendSkipTests(unittest.TestCase):
    """scripts/send_daily_email.py, run after "Commit output files"."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "output" / "email_pending.json"

    def tearDown(self):
        self.tmp.cleanup()

    def hold(self, day, force=False):
        with mock.patch.object(es, "edition_date", return_value=day):
            es.save_pending_email("Subject", "<html>x</html>", force=force, path=self.path)

    def test_held_email_on_skip_date_exits_0_and_sends_nothing(self):
        self.hold(DEC4)
        get, post = brevo_get(), brevo_post()
        with Keys(DEC4), mock.patch.object(es.requests, "get", get), \
             mock.patch.object(es.requests, "post", post):
            code, out = quiet(send_daily_email.main, self.path)
        self.assertEqual(code, 0)
        get.assert_not_called()
        post.assert_not_called()
        self.assertFalse(self.path.exists())
        self.assertIn("2026-12-04", out)

    def test_forced_held_email_on_skip_date_is_not_sent(self):
        self.hold(DEC4, force=True)
        get, post = brevo_get(), brevo_post()
        with Keys(DEC4), mock.patch.object(es.requests, "get", get), \
             mock.patch.object(es.requests, "post", post):
            code, _ = quiet(send_daily_email.main, self.path)
        self.assertEqual(code, 0)
        get.assert_not_called()
        post.assert_not_called()

    def test_no_pending_file_on_skip_date_exits_0(self):
        with Keys(DEC4):
            code, out = quiet(send_daily_email.main, self.path)
        self.assertEqual(code, 0)
        self.assertIn("site still publishes", out)

    def test_held_email_sends_on_a_non_skip_date(self):
        self.hold(DEC3)
        post = brevo_post()
        with Keys(DEC3), mock.patch.object(es.requests, "get", brevo_get()), \
             mock.patch.object(es.requests, "post", post):
            code, _ = quiet(send_daily_email.main, self.path)
        self.assertEqual(code, 0)
        self.assertEqual(post.call_count, 2)
        self.assertFalse(self.path.exists())


class SendEmailScriptSkipTests(unittest.TestCase):
    def test_send_email_py_force_on_skip_date_builds_and_sends_nothing(self):
        import send_email
        with mock.patch.object(es, "edition_date", return_value=DEC4), \
             mock.patch.object(sys, "argv", ["send_email.py", "--force"]), \
             mock.patch.object(send_email, "send_email") as send:
            _, out = quiet(send_email.main)
        send.assert_not_called()
        self.assertIn("2026-12-04", out)


class MainPipelineSkipTests(unittest.TestCase):
    def test_main_checks_the_skip_list_before_building_the_email(self):
        src = (ROOT / "main.py").read_text(encoding="utf-8")
        check = src.index("email_skip = email_skip_notice()")
        self.assertLess(check, src.index("prepare_email(articles"))
        block = src[check:src.index("# --- Load yesterday", check)]
        self.assertIn("send_email_flag = False", block)
        self.assertNotIn("force", block)  # --force-email cannot bypass it


class MorningGuardStillRunsTests(unittest.TestCase):
    def test_dec_4_morning_run_is_not_skipped(self):
        now = datetime(2026, 12, 4, 10, 7, tzinfo=timezone.utc)  # 5:07 AM EST
        decision = decide(now, already_published=False, event_name="schedule")
        self.assertEqual(decision.decision, RUN)
        self.assertEqual(decision.eastern_date, "2026-12-04")


if __name__ == "__main__":
    unittest.main()
