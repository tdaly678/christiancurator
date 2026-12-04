"""ERLC bylines come from the article page, never the posting account (Dec 3 2026).

The feed's dc:creator is the staff member who posted the piece (Amanda Hays,
Lauren Pratt, Lindsay Nicolet). The markup below is trimmed from live
erlc.com pages opened on Dec 3 2026.
"""
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from fetcher import rss_fetcher  # noqa: E402
from fetcher.sources import SOURCES  # noqa: E402


def author_block(*people):
    entries = "".join(
        f'<div class="post_author auth_num_{i}"> <div class="author_image"> '
        f'<a href="https://erlc.com/profile/x/"> <img alt="{name}" /> </a> </div> '
        f'<div class="author_info"> <p class="author_name mb-0"> '
        f'<a href="https://erlc.com/profile/x/"> {name} </a> </p> '
        f'<p class="author_title mb-0"> {title} </p> </div> </div>'
        for i, (name, title) in enumerate(people, 1))
    return f'<html><body><h1>Title</h1><div class="post_authors"> {entries} </div><p>Body</p></body></html>'


def test_article_page_names_the_writer():
    page = author_block(("Nathan Finn", "Senior Fellow"))
    assert rss_fetcher.page_byline(page) == "Nathan Finn"


def test_two_writers():
    page = author_block(("RaShan Frost", "Director of Research and Senior Fellow"), ("Hunter Baker", "Research Fellow"))
    assert rss_fetcher.page_byline(page) == "RaShan Frost and Hunter Baker"


def test_desk_credit_names_nobody():
    assert rss_fetcher.page_byline(author_block(("Policy Staff", ""))) == ""


def test_podcast_page_names_nobody():
    # Podcast pages list the host and guest, then the people on other
    # episodes, in blocks with no post_author entries of the article kind.
    page = ('<html><body><div class="post_authors"> <p class="author_name mb-4"> Elizabeth Bristow </p> '
            '<p class="author_name mb-4"> Mike Proud </p> </div>'
            + author_block(("Evan Lenow", "President")) + "</body></html>")
    assert rss_fetcher.page_byline(page) == ""


def test_only_the_first_block_counts():
    page = author_block(("Greg Kame", "")) + author_block(("Evan Lenow", "President"))
    assert rss_fetcher.page_byline(page) == "Greg Kame"


def test_case_page_without_block_names_nobody():
    page = ('<html><head><script type="application/ld+json">{"author":{"@id":"https://erlc.com/#organization"}}'
            "</script></head><body><h1>Polk v. Montgomery County Public Schools</h1></body></html>")
    assert rss_fetcher.erlc_visible_byline(page) is None
    assert rss_fetcher.page_byline(page) == ""


def test_other_outlets_unchanged():
    assert rss_fetcher.page_byline('<meta name="author" content="Ephraim Radner">') == "Ephraim Radner"


def test_source_reads_bylines_from_the_page():
    erlc = next(s for s in SOURCES if s["name"] == "ERLC")
    assert erlc.get("byline_from_page") is True
