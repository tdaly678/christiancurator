"""The "Latest addition" line on topic hubs follows the hub's content
(frontend/topic_updated.py, scripts/build_topic_updated.py)."""

import re
import sys
from datetime import date
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))
sys.path.insert(0, str(REPO_ROOT))

from frontend import topic_updated as tu  # noqa: E402
from frontend.sitemap_lastmod import date_modified as sitemap_date  # noqa: E402

TOPICS_DIR = REPO_ROOT / "docs" / "topics"
BIG_HUBS = [
    "faith-deconstruction", "biblical-literacy", "complementarianism-egalitarianism",
    "artificial-intelligence", "eschatology", "israel-and-prophecy", "predestination-free-will",
]
TODAY = date(2026, 12, 13)


def page(modified="2026-04-17", shown="April 17, 2026", recent=("December 3, 2026", "November 30, 2026"),
         meta='<div class="cc-topic-meta">Updated April 2026</div>\n'):
    items = "".join(
        f'\n  <div class="cc-recent-item">\n    <a class="cc-recent-link" href="https://example.org/{i}">Piece {i}</a>'
        f'\n    <div class="cc-recent-meta">Desiring God · {d}</div>\n  </div>'
        for i, d in enumerate(recent))
    block = (f'<!-- CC-RECENT-ARTICLES:START -->\n<section class="cc-recent" id="recent">{items}\n</section>\n'
             f'<!-- CC-RECENT-ARTICLES:END -->') if recent else ""
    return f"""<!DOCTYPE html><html><head><title>On Baptism | Christian Curator</title>
<script type="application/ld+json">
{{
  "@context": "https://schema.org",
  "@type": "Article",
  "headline": "On Baptism | Christian Curator",
  "datePublished": "2026-04-01",
  "dateModified": "{modified}"
}}
</script>
</head><body><main><div class="cc-topic-hero">
<h1 class="cc-topic-title">On Baptism</h1>
<p class="cc-topic-deck">Who should be baptized, and how?</p>
{meta}<p class="cc-last-updated">Latest addition: {shown}</p></div><section class="cc-tldr" id="tldr"><p>tl;dr</p></section>
<p>Body copy. Updated April 2026 is only a hero line.</p>
{block}
</main></body></html>"""


def test_newer_piece_on_the_hub_moves_the_line_and_date_modified():
    out = tu.apply_updated(page(), TODAY)
    assert '<p class="cc-last-updated">Latest addition: December 3, 2026</p>' in out
    assert '"dateModified": "2026-12-03"' in out
    assert '"datePublished": "2026-04-01"' in out
    assert sitemap_date(out) == "2026-12-03"  # the sitemap lastmod follows


def test_line_sits_in_the_hero_above_the_tldr_and_appears_once():
    out = tu.apply_updated(page(), TODAY)
    assert out.count('class="cc-last-updated"') == 1
    hero = out[out.index('class="cc-topic-hero"'):out.index('class="cc-tldr"')]
    assert "Latest addition: December 3, 2026" in hero


def test_date_never_moves_backward():
    src = page(modified="2026-12-10", shown="December 10, 2026")
    out = tu.apply_updated(src, TODAY)
    assert "Latest addition: December 10, 2026" in out
    assert '"dateModified": "2026-12-10"' in out


def test_no_recent_block_keeps_the_editorial_date():
    src = page(recent=(), meta="")
    assert tu.apply_updated(src, TODAY) == src


def test_it_is_not_just_todays_date():
    out = tu.apply_updated(page(), TODAY)
    assert "December 13, 2026" not in out


def test_a_date_after_today_is_ignored():
    out = tu.apply_updated(page(recent=("January 5, 2027", "December 1, 2026")), TODAY)
    assert "Latest addition: December 1, 2026" in out
    assert "2027" not in out.split("CC-RECENT-ARTICLES:START")[0]


def test_visible_line_and_json_ld_are_brought_into_agreement():
    out = tu.apply_updated(page(modified="2026-11-14", shown="April 17, 2026", recent=()), TODAY)
    assert "Latest addition: November 14, 2026" in out
    assert '"dateModified": "2026-11-14"' in out


def test_stale_month_only_hero_line_is_removed_and_body_copy_is_kept():
    out = tu.apply_updated(page(), TODAY)
    assert '<div class="cc-topic-meta">' not in out
    assert "Updated April 2026 is only a hero line." in out


def test_other_hero_meta_lines_are_kept():
    meta = '<div class="cc-topic-meta">Curated by Christian Curator · Updated regularly</div>\n'
    assert meta in tu.apply_updated(page(meta=meta), TODAY)


def test_missing_line_is_added_under_the_deck():
    src = page().replace('<p class="cc-last-updated">Latest addition: April 17, 2026</p>', "")
    out = tu.apply_updated(src, TODAY)
    assert ('<p class="cc-topic-deck">Who should be baptized, and how?</p>\n'
            '<p class="cc-last-updated">Latest addition: December 3, 2026</p>') in out


def test_idempotent_and_only_the_dates_change():
    src = page(meta="")
    out = tu.apply_updated(src, TODAY)
    assert tu.apply_updated(out, TODAY) == out
    assert out.replace("December 3, 2026</p></div>", "X").replace("2026-12-03", "Y") == \
        src.replace("April 17, 2026</p></div>", "X").replace("2026-04-17", "Y")


def test_no_dashes_in_the_line():
    line = re.search(r'<p class="cc-last-updated">[^<]*</p>', tu.apply_updated(page(), TODAY)).group(0)
    assert not re.search("[\u2013\u2014]", line)


def test_update_topic_dates_writes_only_stale_pages(tmp_path):
    for slug, src in (("baptism", page()), ("prayer", page(modified="2026-12-10", shown="December 10, 2026", meta=""))):
        (tmp_path / slug).mkdir()
        (tmp_path / slug / "index.html").write_text(src, encoding="utf-8")
    assert tu.update_topic_dates(tmp_path, today=TODAY, write=False) == ["baptism"]
    assert "April 17, 2026" in (tmp_path / "baptism" / "index.html").read_text(encoding="utf-8")
    assert tu.update_topic_dates(tmp_path, today=TODAY) == ["baptism"]
    assert tu.update_topic_dates(tmp_path, today=TODAY) == []


def test_daily_builder_runs_the_rule():
    import build_recent_articles
    assert build_recent_articles.update_topic_dates is tu.update_topic_dates
    src = (REPO_ROOT / "scripts" / "build_recent_articles.py").read_text(encoding="utf-8")
    main = src[src.index("def main()"):]
    assert main.index("update_topics()") < main.index("update_topic_dates(TOPICS_DIR)")


def test_cli_check_reports_stale_pages(tmp_path, monkeypatch, capsys):
    import build_topic_updated
    (tmp_path / "baptism").mkdir()
    (tmp_path / "baptism" / "index.html").write_text(page(), encoding="utf-8")
    monkeypatch.setattr(build_topic_updated, "TOPICS_DIR", tmp_path)
    assert build_topic_updated.main(["--check", "--date", "2026-12-13"]) == 1
    assert "stale: baptism" in capsys.readouterr().out
    assert build_topic_updated.main(["--date", "2026-12-13"]) == 0
    assert build_topic_updated.main(["--check", "--date", "2026-12-13"]) == 0


# ---------------------------------------------------------------- builders that share the date

def test_survey_tracker_follows_the_page_date(tmp_path):
    """biblical-literacy prints the page date in its tracker; it moves with the line."""
    import build_biblical_literacy_viz as viz
    src = (TOPICS_DIR / "biblical-literacy" / "index.html").read_text(encoding="utf-8")
    newest = max(tu.listed_dates(src))
    later = date(2027, 1, 4)
    assert newest < later
    src = src.replace(f" · {tu.long_date(newest)}</div>", f" · {tu.long_date(later)}</div>", 1)
    (tmp_path / "biblical-literacy").mkdir()
    (tmp_path / "biblical-literacy" / "index.html").write_text(src, encoding="utf-8")
    today = date(2027, 1, 5)
    assert tu.update_topic_dates(tmp_path, today=today) == ["biblical-literacy"]
    out = (tmp_path / "biblical-literacy" / "index.html").read_text(encoding="utf-8")
    assert "Latest addition: January 4, 2027</p>" in out
    assert "last updated January 4, 2027." in out
    assert viz.build_page(out, viz.load_data(), today) == out  # its own check stays green
    assert tu.update_topic_dates(tmp_path, today=today) == []


def test_page_is_left_alone_when_its_block_builder_fails(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(tu, "DATE_FOLLOWERS", {"baptism": "no_such_builder_module"})
    (tmp_path / "baptism").mkdir()
    (tmp_path / "baptism" / "index.html").write_text(page(), encoding="utf-8")
    assert tu.update_topic_dates(tmp_path, today=TODAY) == []
    assert (tmp_path / "baptism" / "index.html").read_text(encoding="utf-8") == page()
    assert "::warning::" in capsys.readouterr().out


def test_reference_builder_never_moves_the_date_back():
    import json
    import build_topic_reference as btr
    path = sorted((REPO_ROOT / "data" / "topic_reference").glob("*.json"))[0]
    data = json.loads(path.read_text(encoding="utf-8"))
    src = (TOPICS_DIR / path.stem / "index.html").read_text(encoding="utf-8")
    later = tu.apply_updated(
        tu.ARTICLE_MODIFIED_RE.sub(lambda m: m.group(1) + "2027-02-01" + m.group(3), src, count=1),
        date(2027, 2, 2))
    out = btr.build_page(later, data)
    assert '"dateModified": "2027-02-01"' in out
    assert "Latest addition: February 1, 2027</p>" in out


# ---------------------------------------------------------------- the label

OLD_LINE = '<p class="cc-last-updated">Last updated: April 17, 2026</p>'
NEW_LINE = '<p class="cc-last-updated">Latest addition: April 17, 2026</p>'


def old_label_page(**kw):
    src = page(**kw)
    assert NEW_LINE in src
    return src.replace(NEW_LINE, OLD_LINE)


def test_old_label_is_read_and_rewritten_even_when_the_date_stays():
    src = old_label_page(recent=())
    assert tu.shown_date(src) == date(2026, 4, 17)
    out = tu.apply_updated(src, TODAY)
    assert NEW_LINE in out and "Last updated" not in out
    assert out.count('class="cc-last-updated"') == 1
    assert '"dateModified": "2026-04-17"' in out  # the JSON-LD date is untouched


def test_every_builder_that_moves_the_date_reads_either_label_and_writes_the_new_one():
    import build_biblical_literacy_viz as viz
    import build_topic_reference as btr
    from curator import data_watch as dw

    for src in (old_label_page(), page()):
        out = dw.bump_page_dates(src, date(2026, 12, 5))
        assert '<p class="cc-last-updated">Latest addition: December 5, 2026</p>' in out
        assert "Last updated" not in out

        assert viz.page_last_updated(src) == date(2026, 4, 17)
        out = viz.set_dates(src, date(2026, 12, 6))
        assert '<p class="cc-last-updated">Latest addition: December 6, 2026</p>' in out
        assert "Last updated" not in out and '"dateModified": "2026-12-06"' in out

        out = btr.LAST_UPDATED_RE.sub(
            lambda m: f"{m.group(1)}{btr.DATE_LABEL}: December 7, 2026{m.group(2)}", src, count=1)
        assert '<p class="cc-last-updated">Latest addition: December 7, 2026</p>' in out
        assert "Last updated" not in out


def test_no_committed_topic_page_still_prints_the_old_label():
    for path in sorted(TOPICS_DIR.glob("*/index.html")):
        html = path.read_text(encoding="utf-8")
        assert 'class="cc-last-updated">Last updated' not in html, path.parent.name


# ---------------------------------------------------------------- committed pages

@pytest.mark.parametrize("slug", BIG_HUBS)
def test_big_hub_shows_one_dated_line_that_matches_its_json_ld(slug):
    html = (TOPICS_DIR / slug / "index.html").read_text(encoding="utf-8")
    assert html.count('class="cc-last-updated"') == 1
    shown = tu.shown_date(html)
    assert shown is not None, "no dated Latest addition line"
    assert shown == tu.date_modified(html)
    listed = [d for d in tu.listed_dates(html) if d <= date.today()]
    assert not listed or shown >= max(listed)
    hero = html[html.index('class="cc-topic-hero"'):html.index('id="tldr"')]
    assert 'class="cc-last-updated"' in hero
    assert not re.search(r'cc-topic-meta">\s*Updated [A-Z][a-z]+ \d{4}\s*<', html)


def test_every_committed_topic_page_is_current():
    assert tu.update_topic_dates(TOPICS_DIR, write=False) == []
