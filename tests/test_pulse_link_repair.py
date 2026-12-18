"""The Pulse writer retypes article URLs and has misspelled a host
(thegospelcoalcion.org on six editions). repair_pulse_links() puts the
candidate article URL back before the paragraphs become HTML."""
from curator import daily_summary as ds
from curator import email_sender as es

GOOD = "https://www.thegospelcoalition.org/article/quit-sports-betting-help/"
BAD = "https://www.thegospelcoalcion.org/article/quit-sports-betting-help/"
CANDIDATES = [
    GOOD,
    "https://www.desiringgod.org/articles/a-new-serpent-in-the-garden-of-africa",
    "https://gentlereformation.com/2026/12/15/you-dont-need-miracles/",
]


def test_valid_candidate_url_is_untouched(capsys):
    text = f"A piece at [The Gospel Coalition]({GOOD}) and [Desiring God]({CANDIDATES[1]})."
    assert ds.repair_pulse_links(text, CANDIDATES) == text
    assert capsys.readouterr().out == ""


def test_misspelled_host_becomes_the_candidate_url_and_is_logged(capsys):
    text = f"Julia Higgins argues at [The Gospel Coalition]({BAD}) that it matters."
    out = ds.repair_pulse_links(text, CANDIDATES)
    assert out == f"Julia Higgins argues at [The Gospel Coalition]({GOOD}) that it matters."
    assert "repaired link" in capsys.readouterr().out


def test_every_misspelling_seen_on_the_archive_is_repaired():
    for host in ("thegospelcoalcion", "thegospelcoalicion", "thegospelcoalicon", "thegospelcoalion"):
        bad = f"https://www.{host}.org/article/quit-sports-betting-help/"
        assert ds.repair_pulse_url(bad, CANDIDATES) == GOOD
        assert ds.repair_pulse_url(bad, []) == GOOD  # known misspelling, no candidate needed


def test_candidate_match_ignores_www_trailing_slash_and_query():
    assert ds.repair_pulse_url(
        "https://thegospelcoalcion.org/article/quit-sports-betting-help?utm_source=x", CANDIDATES) == GOOD


def test_host_typo_on_any_outlet_is_repaired_from_the_candidates():
    bad = "https://www.desiringod.org/articles/a-new-serpent-in-the-garden-of-africa"
    assert ds.repair_pulse_url(bad, CANDIDATES) == CANDIDATES[1]


def test_known_misspelling_is_fixed_without_a_candidate_and_keeps_the_rest():
    url = "https://www.thegospelcoalcion.org/podcasts/everyday-pastor/some-episode/?x=1#top"
    assert ds.repair_pulse_url(url, CANDIDATES) == \
        "https://www.thegospelcoalition.org/podcasts/everyday-pastor/some-episode/?x=1#top"
    assert ds.repair_pulse_url("https://ca.thegospelcoalcion.org/a/", []) == \
        "https://ca.thegospelcoalition.org/a/"


def test_other_links_are_left_alone():
    for url in (
        "https://www.christiancurator.com/archive/2026-12-01/#daily-pulse",   # earlier edition
        "https://www.thegospelcoalition.org/article/another-piece/",         # right host, not a candidate
        "https://www.example.org/article/quit-sports-betting-help/",         # same path, unrelated host
        "https://www.desiringgod.org/",                                       # bare homepage
    ):
        assert ds.repair_pulse_url(url, CANDIDATES) == url


def test_ambiguous_match_is_not_guessed():
    candidates = ["https://aaa.org/post/one", "https://aab.org/post/one"]
    assert ds.repair_pulse_url("https://aac.org/post/one", candidates) == "https://aac.org/post/one"


def test_link_text_and_prose_never_change():
    text = f"Before [thegospelcoalcion.org says so]({BAD}), after thegospelcoalcion.org."
    out = ds.repair_pulse_links(text, CANDIDATES)
    assert out == f"Before [thegospelcoalcion.org says so]({GOOD}), after thegospelcoalcion.org."


def test_empty_input():
    assert ds.repair_pulse_links("", CANDIDATES) == ""
    assert ds.repair_pulse_links(None, CANDIDATES) == ""


def test_repaired_paragraph_reaches_the_html_and_the_email():
    para = ds.repair_pulse_links(f"See [this piece]({BAD}).", CANDIDATES)
    html = ds._markdown_links_to_html(para)
    assert f'href="{GOOD}"' in html and "coalcion" not in html
    # The email builds its Pulse from paragraphs_html.
    block = es._render_pulse({"paragraphs_html": [html], "slug": "2026-12-18"})
    assert "thegospelcoalition.org/article/quit-sports-betting-help/" in block
    assert "coalcion" not in block


def test_forward_link_subject_has_no_em_dash():
    import inspect
    src = inspect.getsource(es)
    assert "mailto:?subject=Christian%20Curator%3A%20Daily%20Digest" in src
    assert "%E2%80%94" not in src
