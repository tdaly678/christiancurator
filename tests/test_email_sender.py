"""Email subject, preheader, trims, UTM links, Debate filter and Pulse fallback
(curator/email_sender.py).

Run: python3 -m unittest discover -s tests
"""
import re
import sys
import unittest
from datetime import date, datetime, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from curator import email_sender as es  # noqa: E402


def art(title, source="Source", url=None, **kw):
    return {"title": title, "source_name": source,
            "url": url or f"https://example.com/{abs(hash(title))}", **kw}


def layout(**kw):
    base = {
        "lead": art("The lead story", "The Gospel Coalition"),
        "subleads": [art("Sublead one", "Desiring God"), art("Sublead two", "Ligonier"),
                     art("Sublead three", "9Marks")],
        "debate": [],
        "board": [{"key": k, "label": k, "articles": [art(f"{k} {i}") for i in range(6)]}
                  for k in ("news", "commentary", "church")],
        "worth_your_time": [art(f"Deep {i}") for i in range(5)],
        "watch_listen": [art(f"Media {i}", media_format=f) for i, f in
                         enumerate(["video", "video", "podcast", "podcast", "video"])],
        "research": [],
    }
    base.update(kw)
    return base


def pulse(first, *rest, **kw):
    return {"paragraphs_plain": [" ".join((first,) + rest)], **kw}


def at_et(y, m, d, hour=5):
    """Freeze the edition clock at a New York wall time."""
    return mock.patch.object(es, "_now_et",
                             return_value=datetime(y, m, d, hour, tzinfo=es.EDITION_TZ))


ORDINARY_DAY = (2026, 11, 9)


class Subject(unittest.TestCase):
    """Subject follows the Daily Pulse, never the lead headline (2026-11-09)."""

    def check_voice(self, s):
        self.assertLessEqual(len(s), es.SUBJECT_MAX)
        for bad in ("…", "...", "—", "–", "!"):
            self.assertNotIn(bad, s)
        self.assertFalse(s.endswith("."))

    def test_claude_subject_preferred(self):
        s = es.build_subject(pulse("Writers are arguing about friendship.",
                                   subject="What the local church owes lonely people."))
        self.assertEqual(s, "What the local church owes lonely people")

    def test_claude_subject_cleaned(self):
        s = es.build_subject(pulse("x.", subject="Friendship and the church \u2014 a new look!"))
        self.assertEqual(s, "Friendship and the church, a new look")

    def test_bad_claude_subject_falls_through_to_pulse(self):
        for bad in ("Pastor resigns amid abuse allegations at megachurch",
                    "\U0001F525 What the local church owes lonely people",
                    "Short one",
                    "x" * 120):
            s = es.build_subject(pulse("Evangelical writers are arguing about what the "
                                       "local church owes lonely people.", subject=bad))
            self.assertEqual(s, "Evangelical writers are arguing about what the local "
                                "church owes lonely people")

    def test_long_first_sentence_shortened_by_clause_not_ellipsis(self):
        s = es.build_subject(pulse(
            "Evangelical writers are pressing this week on what faithful church membership "
            "actually requires, and the answers are pulling in different directions.",
            "David Mathis argues something."))
        self.assertEqual(s, "Evangelical writers are pressing on what faithful church "
                            "membership requires")
        self.check_voice(s)

    def test_lead_in_dropped_when_still_too_long(self):
        s = es.build_subject(pulse(
            "Today the church is asking whether its public witness has become "
            "indistinguishable from political power, and whether that trade has cost "
            "something it cannot get back."))
        self.assertEqual(s, "Whether its public witness has become indistinguishable "
                            "from political power")

    def test_scandal_opening_never_leads(self):
        s = es.build_subject(pulse(
            "Today the church is reckoning, again, with what happens when spiritual "
            "authority becomes a predator's cover.", "A pastor was convicted.",
            themes=["pastoral accountability", "protecting the vulnerable"]))
        self.assertEqual(s, "Today's conversation: pastoral accountability")
        s = es.build_subject(pulse("A megachurch pastor was convicted of fraud and abuse "
                                   "in a case that shook the denomination."))
        self.assertTrue(s.startswith("Christian Curator · "))

    def test_missing_pulse_falls_back_to_dated_masthead(self):
        day = date(2026, 11, 9)
        self.assertEqual(es.build_subject(None, today=day),
                         "Christian Curator · November 9, 2026")
        self.assertEqual(es.build_subject({}, today=day),
                         "Christian Curator · November 9, 2026")
        self.assertEqual(es.build_subject(es.fallback_pulse(layout()), today=day),
                         "Christian Curator · November 9, 2026")

    def test_never_uses_lead_headline(self):
        lay = layout(lead=art("Colorado Forces Catholic Preschools to Choose Between "
                              "Faith and Funding in Landmark Ruling"))
        post = mock.Mock(return_value=mock.Mock(status_code=201, json=lambda: {"id": 1}))
        with mock.patch.object(es, "BREVO_API_KEY", "k"), \
             mock.patch.object(es, "BREVO_SENDER_EMAIL", "a@b.c"), \
             mock.patch.object(es, "build_email_html", return_value="<html></html>"), \
             mock.patch.object(es, "save_email_html", return_value="x"), \
             mock.patch.object(es, "brevo_sent_campaign", return_value=None), \
             mock.patch.object(es.requests, "post", post):
            es.send_email([], daily_summary=pulse("The church is asking what prayer "
                                                  "is for, and writers disagree."),
                          layout=lay)
        self.assertEqual(post.call_args_list[0].kwargs["json"]["subject"],
                         "The church is asking what prayer is for, and writers disagree")

    def test_recent_pulse_openings(self):
        cases = {
            "It's election eve, and the church is being asked to account for itself on "
            "two fronts at once: who it votes for, and whether it can be trusted.":
                "The church is being asked to account for itself on two fronts at once",
            "The church is talking today about whether it actually knows what it claims "
            "to know.":
                "The church is talking about whether it knows what it claims to know",
            "The pro-life movement is having a reckoning, and the church doesn't agree "
            "on what it means.":
                "The pro-life movement is having a reckoning",
        }
        for opening, want in cases.items():
            s = es.build_subject(pulse(opening))
            self.assertEqual(s, want)
            self.check_voice(s)


class Preheader(unittest.TestCase):
    def setUp(self):
        frozen = at_et(*ORDINARY_DAY)
        frozen.start()
        self.addCleanup(frozen.stop)

    def test_pulse_second_sentence(self):
        summary = {"paragraphs_plain": ["Grief is the thread today. Second sentence here."]}
        self.assertEqual(es.build_preheader(layout(), summary), "Second sentence here.")

    def test_skips_scandal_sentence(self):
        summary = pulse("Grief is the thread.", "A pastor was convicted on 27 counts.",
                        "Writers are asking how lament heals.")
        self.assertEqual(es.build_preheader(layout(), summary),
                         "Writers are asking how lament heals.")

    def test_long_pulse_clipped(self):
        summary = {"paragraphs_plain": ["First. " + "word " * 60 + "."]}
        self.assertLessEqual(len(es.build_preheader(layout(), summary)), es.PREHEADER_MAX)

    def test_headline_fallback_without_pulse(self):
        p = es.build_preheader(layout(), None)
        self.assertEqual(p, "Leading: The lead story | Sublead one")

    def test_fallback_pulse_not_used(self):
        p = es.build_preheader(layout(), es.fallback_pulse(layout()))
        self.assertTrue(p.startswith("Leading: "))


class Trims(unittest.TestCase):
    def test_email_caps(self):
        e = es._email_layout([], layout=layout())
        self.assertTrue(all(len(c["articles"]) == 3 for c in e["board"]))
        self.assertEqual(len(e["worth_your_time"]), 3)
        self.assertEqual([a["media_format"] for a in e["watch_listen"]], ["video", "podcast"])

    def test_homepage_layout_untouched(self):
        page = layout()
        es._email_layout([], layout=page)
        self.assertEqual(len(page["board"][0]["articles"]), 6)
        self.assertEqual(len(page["worth_your_time"]), 5)
        self.assertEqual(len(page["watch_listen"]), 5)


class Debate(unittest.TestCase):
    def pair(self, **kw):
        return {"topic": "T", "label_a": "Point", "label_b": "Counterpoint",
                "a": art("A"), "b": art("B"), **kw}

    def test_scorer_fallback_dropped(self):
        self.assertEqual(es._email_debate([self.pair(kind="scorer")]), [])

    def test_claude_pair_needs_both_theses_when_recorded(self):
        self.assertEqual(es._email_debate([self.pair(kind="claude", thesis_a="X", thesis_b="")]), [])
        ok = self.pair(kind="claude", thesis_a="X", thesis_b="Not X")
        self.assertEqual(es._email_debate([ok]), [ok])

    def test_cached_pair_without_thesis_fields_kept(self):
        old = self.pair(kind="claude")
        self.assertEqual(es._email_debate([old]), [old])


class Links(unittest.TestCase):
    def test_site_links_get_utm(self):
        u = es._site_link("https://www.christiancurator.com/#cc-email-box", "subscribe")
        self.assertIn(f"utm_campaign=daily_{date.today().isoformat()}", u)
        self.assertIn("utm_content=subscribe", u)
        self.assertTrue(u.endswith("#cc-email-box"))

    def test_publisher_links_clean(self):
        url = "https://www.thegospelcoalition.org/article/x/"
        self.assertEqual(es._site_link(url, "lead"), url)

    def test_rendered_email(self):
        with mock.patch.object(es, "_get_spotlight_topic", return_value=None), \
             at_et(*ORDINARY_DAY):
            out = es.build_email_html([], layout=layout())
        self.assertIn("utm_content=cta", out)
        self.assertIn("utm_content=masthead", out)
        self.assertNotIn("example.com/" + "?utm", out)
        self.assertNotIn("utm_", out.split("https://example.com", 1)[1].split('"', 1)[0])
        # CTA sits after the board and before Worth Your Time.
        self.assertLess(out.index("church 2"), out.index("utm_content=cta"))
        self.assertLess(out.index("utm_content=cta"), out.index("Worth Your Time"))
        # Fallback Pulse fills the opener when the Claude summary is missing.
        self.assertIn("Today&rsquo;s lead: The lead story (The Gospel Coalition).", out)
        self.assertIn("Leading: The lead story | Sublead one", out)

    def test_pulse_internal_links_tagged(self):
        summary = {"paragraphs_html": ['See <a href="https://www.christiancurator.com/daily/2026-10-29/">'
                                       'yesterday</a> and <a href="https://example.com/a">this</a>.'],
                   "slug": "2026-10-30"}
        out = es._render_pulse(summary)
        # A link to an earlier day's Pulse lands on that day's edition page.
        self.assertIn("/archive/2026-10-29/?utm_source=cc_email", out)
        self.assertIn('href="https://example.com/a"', out)
        # "Read today's Pulse on the site" goes to the merged edition page.
        m = re.search(r'href="([^"]+)"[^>]*>\s*Read today&rsquo;s Pulse on the site', out)
        self.assertIsNotNone(m)
        self.assertTrue(m.group(1).startswith("https://www.christiancurator.com/archive/2026-10-30/?utm_source"))
        self.assertTrue(m.group(1).endswith("#daily-pulse"))
        self.assertNotIn("/daily/", out)


class BottomChrome(unittest.TestCase):
    """Everything under the board (footer cleanup, Dec 6 2026)."""

    TOPIC = {"slug": "complementarianism-egalitarianism", "name": "Men, Women & the Church",
             "category": "Church Life", "hook": "Who may preach?",
             "summary": "How evangelicals read the texts on men and women in ministry."}

    def render(self, topic=None, day=ORDINARY_DAY, **kw):
        with mock.patch.object(es, "_get_spotlight_topic", return_value=topic), at_et(*day):
            return es.build_email_html([], layout=layout(**kw))

    def bottom(self, out):
        """From the front-page line to the end of the email."""
        return out[out.index("utm_content=cta"):]

    def test_order_under_the_board(self):
        out = self.render(self.TOPIC)
        marks = ["church 2", "utm_content=cta", "Worth Your Time", "Watch and Listen",
                 ">Go Deeper</div>", "utm_content=footer", es.FOOTER_LINE, "</body>"]
        # The supporting line is also under the masthead; the footer's copy is the last.
        places = [out.rindex(m) for m in marks]
        self.assertEqual(places, sorted(places))

    def test_front_page_line_is_one_plain_link(self):
        cta = es._render_cta()
        self.assertEqual(cta.count("<a "), 1)
        self.assertIn("utm_content=cta", cta)
        self.assertIn("The rest of today&rsquo;s headlines are on the front page", cta)
        for gone in ("The email has the top few", "Church Life", "World News",
                     "border-radius", "background:"):
            self.assertNotIn(gone, cta)
        self.assertNotIn("The email has the top few", self.render(self.TOPIC))

    def test_go_deeper_is_a_label_a_name_and_one_line(self):
        block = es._render_go_deeper(self.TOPIC)
        self.assertIn(f'<div style="{es._LABEL_STYLE}">Go Deeper</div>', block)
        self.assertIn("Men, Women &amp; the Church", block)
        self.assertIn(self.TOPIC["summary"], block)
        self.assertEqual(block.count("utm_content=go_deeper"), 1)
        for gone in ("Topic Spotlight", "Who may preach?", "Explore this topic",
                     "Church Life", "background:", "border-radius"):
            self.assertNotIn(gone, block)
        self.assertEqual(es._render_go_deeper(None), "")

    def test_go_deeper_falls_back_to_the_hook(self):
        block = es._render_go_deeper({**self.TOPIC, "summary": ""})
        self.assertIn("Who may preach?", block)

    def test_footer_link_row(self):
        foot = es._render_footer()
        labels = re.findall(r"<a [^>]*>([^<]+)</a>", foot)
        self.assertEqual(labels, ["Front page", "Topics", "About", "Forward"])
        hrefs = re.findall(r'<a href="([^"]+)"', foot)
        self.assertTrue(hrefs[0].startswith("https://www.christiancurator.com/?utm_source"))
        self.assertTrue(hrefs[1].startswith("https://www.christiancurator.com/topics/?utm_source"))
        self.assertTrue(hrefs[2].startswith("https://www.christiancurator.com/about/?utm_source"))
        self.assertTrue(all(h.endswith("utm_content=footer") for h in hrefs[:3]))
        self.assertTrue(hrefs[3].startswith("mailto:?subject=Christian%20Curator%20Daily%20Digest"))
        self.assertEqual(foot.count("&middot;"), 3)
        self.assertIn("text-transform:uppercase", foot)

    def test_forward_lives_only_in_the_link_row(self):
        out = self.render(self.TOPIC)
        self.assertEqual(out.count("mailto:"), 1)
        self.assertNotIn("Know a curious Christian", out)
        self.assertNotIn("Forward this email", out)
        self.assertNotIn("Visit Site", out)
        # The top bar still offers the subscription to a forwarded reader.
        self.assertIn("Forwarded to you?", out)
        self.assertIn("utm_content=subscribe", out)

    def test_tagline_stays_in_the_masthead_only(self):
        out = self.render(self.TOPIC)
        self.assertEqual(out.count("Christian debates from every side"), 1)
        self.assertNotIn("Christian debates from every side", self.bottom(out))
        self.assertEqual(self.bottom(out).count(es.FOOTER_LINE), 1)
        self.assertNotIn("in one place", out)

    def test_no_long_dashes_or_legal_inventions(self):
        out = self.render(self.TOPIC)
        bottom = self.bottom(out)
        for bad in ("\u2014", "\u2013", "%E2%80%94", "%E2%80%93", "&mdash;", "&ndash;", "--", "#"):
            self.assertNotIn(bad, re.sub(r'style="[^"]*"|href="[^"]*#[^"]*"', "", bottom)
                             if bad == "#" else bottom)
        # Brevo adds unsubscribe and the address at send time; the draft names neither.
        for bad in ("unsubscribe", "{{", "{%", "[UNSUBSCRIBE]", "P.O.", "Suite"):
            self.assertNotIn(bad.lower(), out.lower())

    def test_footer_ends_in_plain_type_with_room_below(self):
        out = self.render(self.TOPIC)
        tail = out[out.rindex(es.FOOTER_LINE):]
        self.assertNotIn("background:", tail)
        self.assertNotIn("border", tail)
        self.assertIn("padding:0 0 40px;", out)

    def test_watch_listen_omitted_when_empty(self):
        out = self.render(self.TOPIC, watch_listen=[])
        self.assertNotIn("Watch and Listen", out)
        self.assertLess(out.index("Worth Your Time"), out.index(">Go Deeper</div>"))


class EditorNote(unittest.TestCase):
    """One-day note for the biblical literacy page, Nov 11, 2026 (New York) only."""

    LITERACY = {"slug": "biblical-literacy", "name": "Biblical Literacy",
                "category": "Spiritual Formation", "hook": "H", "summary": "S"}
    PRAYER = {"slug": "prayer", "name": "On Prayer", "category": "Spiritual Formation",
              "hook": "How should we pray?", "summary": "S"}

    def render(self, day, topic=None, hour=5, summary=None):
        with mock.patch.object(es, "_get_spotlight_topic", return_value=topic), \
             at_et(*day, hour=hour):
            return es.build_email_html([], layout=layout(), daily_summary=summary)

    def test_note_present_on_nov_11(self):
        out = self.render((2026, 11, 11))
        self.assertIn(">A note</div>", out)
        self.assertIn("Bible reading surveys, set side by side", out)
        self.assertIn("We added charts and a survey tracker to our page on biblical "
                      "literacy. It now places the latest studies", out)
        self.assertIn("a rise in one measure is not treated as a contradiction of a "
                      "decline in another.", out)
        self.assertIn("The daily edition itself has been tightened as well.", out)
        self.assertIn("the rest of the board is on the front page.", out)
        self.assertIn('href="https://www.christiancurator.com/topics/biblical-literacy/'
                      '?utm_source=cc_email', out)
        self.assertIn("/topics/biblical-literacy/?utm_source=cc_email&utm_medium=email"
                      "&utm_campaign=daily_", out)
        self.assertIn("utm_content=note#survey-tracker", out)
        self.assertIn(">Survey tracker</a>", out)
        self.assertIn(">Front page</a>", out)
        self.assertIn("utm_content=note_cta", out)
        self.assertEqual(out.count("Read the biblical literacy page"), 2)
        for bad in ("\u2014", "!"):
            self.assertNotIn(bad, es._NOTE_P1 + es._NOTE_P2)

    def test_note_sits_between_masthead_and_lead(self):
        out = self.render((2026, 11, 11))
        self.assertLess(out.index("Christian debates from every side"), out.index(">A note</div>"))
        self.assertLess(out.index(">A note</div>"), out.index("The Lead"))
        self.assertLess(out.index("The Lead"), out.index("The Daily Pulse"))

    def test_note_absent_other_days(self):
        for day in ((2026, 11, 10), (2026, 11, 12)):
            out = self.render(day)
            self.assertNotIn("Bible reading surveys", out)
            self.assertNotIn("utm_content=note", out)

    def test_gate_uses_new_york_date(self):
        # 03:30 UTC on Nov 11 is still Nov 10 in New York.
        utc = datetime(2026, 11, 11, 3, 30, tzinfo=timezone.utc)
        with mock.patch.object(es, "_now_et", return_value=utc.astimezone(es.EDITION_TZ)):
            self.assertEqual(es.edition_date(), date(2026, 11, 10))
        self.assertNotIn("Bible reading surveys", self.render((2026, 11, 10), hour=23))

    def test_subject_still_from_pulse(self):
        summary = pulse("The church is asking what prayer is for, and writers disagree.")
        post = mock.Mock(return_value=mock.Mock(status_code=201, json=lambda: {"id": 1}))
        with mock.patch.object(es, "BREVO_API_KEY", "k"), \
             mock.patch.object(es, "BREVO_SENDER_EMAIL", "a@b.c"), \
             mock.patch.object(es, "_get_spotlight_topic", return_value=None), \
             mock.patch.object(es, "save_email_html", return_value="x"), \
             mock.patch.object(es, "brevo_sent_campaign", return_value=None), \
             mock.patch.object(es.requests, "post", post), \
             at_et(2026, 11, 11):
            es.send_email([], daily_summary=summary, layout=layout())
        payload = post.call_args_list[0].kwargs["json"]
        self.assertEqual(payload["subject"],
                         "The church is asking what prayer is for, and writers disagree")
        self.assertIn("Bible reading surveys, set side by side", payload["htmlContent"])

    def test_preheader_uses_note_on_nov_11_only(self):
        summary = pulse("Grief is the thread today.", "Second sentence here.")
        with at_et(2026, 11, 11):
            self.assertEqual(es.build_preheader(layout(), summary),
                             "We added charts and a survey tracker to our page on "
                             "biblical literacy.")
        with at_et(2026, 11, 12):
            self.assertEqual(es.build_preheader(layout(), summary), "Second sentence here.")
            self.assertEqual(es.build_preheader(layout(), None),
                             "Leading: The lead story | Sublead one")
        out = self.render((2026, 11, 11))
        preview = out.split('color:#e8e5e0;">', 1)[1].split("&nbsp;", 1)[0].strip()
        self.assertEqual(preview, es.EDITOR_NOTE_PREHEADER)

    def test_go_deeper_skipped_for_literacy_on_nov_11(self):
        out = self.render((2026, 11, 11), topic=self.LITERACY)
        self.assertNotIn("Go Deeper", out)
        self.assertNotIn("utm_content=go_deeper", out)

    def test_go_deeper_kept_for_other_topic_or_day(self):
        out = self.render((2026, 11, 11), topic=self.PRAYER)
        self.assertIn("Go Deeper", out)
        self.assertIn("/topics/prayer/?utm_source", out)
        out = self.render((2026, 11, 12), topic=self.LITERACY)
        self.assertIn("Go Deeper", out)
        self.assertIn("/topics/biblical-literacy/?utm_source", out)


if __name__ == "__main__":
    unittest.main()
