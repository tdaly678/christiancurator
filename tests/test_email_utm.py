"""Newsletter UTM: every christiancurator.com link in the daily email carries
utm_source=cc_email&utm_medium=email&utm_campaign=daily.

curator/email_sender.py add_email_utm() is the final pass over the finished
email, so a link is tagged whichever section wrote it.
"""
import re
import sys
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from curator import email_sender as es  # noqa: E402

UTM = "utm_source=cc_email&utm_medium=email&utm_campaign=daily"
SITE = "https://www.christiancurator.com"
SITE_HREF_RE = re.compile(r"https?://(www\.)?christiancurator\.com(/|$)")


def tag(href: str) -> str:
    out = es.add_email_utm(f'<a href="{href}">x</a>')
    return re.search(r'href="([^"]*)"', out).group(1)


def test_site_links_get_utm():
    assert es.EMAIL_UTM == UTM
    assert tag(f"{SITE}/") == f"{SITE}/?{UTM}"
    assert tag(f"{SITE}/topics/prayer/") == f"{SITE}/topics/prayer/?{UTM}"
    assert tag("https://christiancurator.com/voices/") == f"https://christiancurator.com/voices/?{UTM}"


def test_existing_query_is_preserved():
    assert tag(f"{SITE}/search/?q=grace") == f"{SITE}/search/?q=grace&{UTM}"
    # An escaped ampersand stays escaped.
    assert tag(f"{SITE}/search/?q=grace&amp;page=2") == (
        f"{SITE}/search/?q=grace&amp;page=2&amp;" + UTM.replace("&", "&amp;"))


def test_fragment_stays_last():
    assert tag(f"{SITE}/archive/2026-12-12/#daily-pulse") == f"{SITE}/archive/2026-12-12/?{UTM}#daily-pulse"
    assert tag(f"{SITE}/?a=1#cc-email-box") == f"{SITE}/?a=1&{UTM}#cc-email-box"


def test_external_and_non_web_links_are_unchanged():
    for href in ("https://www.thegospelcoalition.org/article/x/",
                 "https://example.com/?ref=https://www.christiancurator.com/",
                 "https://christiancurator.com.example.org/",
                 "https://notchristiancurator.com/",
                 "mailto:?body=https%3A%2F%2Fwww.christiancurator.com%2F",
                 "#top"):
        html = f'<a href="{href}">x</a>'
        assert es.add_email_utm(html) == html, href


def test_idempotent_and_never_double_appended():
    html = (f'<a href="{SITE}/">a</a><a href=\'{SITE}/topics/prayer/#faq\'>b</a>'
            f'<a href="{SITE}/?{UTM}&utm_content=cta">c</a>')
    once = es.add_email_utm(html)
    assert es.add_email_utm(once) == once
    assert once.count("utm_source=") == 3
    assert f'"{SITE}/?{UTM}&utm_content=cta"' in once
    assert f"'{SITE}/topics/prayer/?{UTM}#faq'" in once


def test_unsubscribe_and_brevo_merge_tags_are_untouched():
    for href in ("{{ unsubscribe }}", "{{ mirror }}", "{{ update_profile }}",
                 f"{SITE}/unsubscribe/", SITE + "/?u={{ contact.EMAIL }}"):
        html = f'<a href="{href}">x</a>'
        assert es.add_email_utm(html) == html, href


def _layout():
    def art(i):
        return {"title": f"Headline number {i} says something", "url": f"https://example.com/{i}",
                "source_name": "Example", "author": ""}
    return {"lead": art(0), "subleads": [art(1), art(2), art(3)],
            "board": [{"key": k, "label": k, "articles": [art(10 + i)]}
                      for i, k in enumerate(("church", "commentary", "news"))],
            "debate": [], "worth_your_time": [], "watch_listen": [], "research": []}


def test_every_site_link_in_the_built_email_is_tagged_once():
    summary = {"paragraphs_html": [
        f'A link the Pulse wrote: <a href="{SITE}/topics/prayer/">prayer</a>.'],
        "themes": ["prayer"]}
    with mock.patch.object(es, "_get_spotlight_topic", return_value=None):
        out = es.build_email_html([], layout=_layout(), daily_summary=summary)
    hrefs = re.findall(r'href="([^"]*)"', out)
    site = [h for h in hrefs if SITE_HREF_RE.match(h)]
    assert len(site) >= 4
    for h in site:
        assert h.count("utm_source=cc_email") == 1, h
        assert "utm_medium=email" in h, h
        assert re.search(r"utm_campaign=daily(&|#|$)", h), h
        assert "utm_" not in h.partition("#")[2], h
    publisher = [h for h in hrefs if h.startswith("https://example.com")]
    assert publisher and all("utm_" not in h for h in publisher)
    assert es.add_email_utm(out) == out
