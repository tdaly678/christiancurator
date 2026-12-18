# Christian Curator — Project Reference

## Purpose
Curate evangelical Christian content from across the web and become the #1 authority on the internet for the best Christian articles, information, books, etc. Rank globally, built for strong SEO, and eventually generate revenue.

## Site
- **URL:** https://www.christiancurator.com
- **GitHub repo:** https://github.com/tdaly678/christiancurator
- **Stack:** Static GitHub Pages site with a Python pipeline
- **Hosting:** GitHub Pages, served from `docs/` directory

## Architecture
- `docs/` — all static HTML served by GitHub Pages
  - `docs/index.html` — homepage (featured topic cards + curated headlines + browse grid)
  - `docs/digest/index.html` — Daily Digest page (featured topic cards + today's top 10 + yesterday's top 10, re-rendered daily)
  - `docs/archive/index.html`: "Past editions" index listing every day (rows with a Pulse are marked)
  - `docs/archive/YYYY-MM-DD/index.html`: the day's single edition page: the full Daily Pulse (when there was one) at `#daily-pulse`, then the board (see "One page per day" below)
  - `docs/topics/[slug]/index.html` — 70 topic pages
  - `docs/daily/[date]/index.html`: redirect stubs to `/archive/[date]/` (the Pulse lived here until Dec 3 2026); `docs/daily/index.html` redirects to `/archive/`
  - `docs/sitemap.xml` — SEO sitemap (auto-generated daily)
- `frontend/` — Jinja2 templates + rendering code
  - `frontend/template.html` — homepage template
  - `frontend/digest_template.html` — Daily Digest template (mirrors homepage layout)
  - `frontend/archive_template.html` — per-day archive template
  - `frontend/topics_data.py` — canonical 70-topic taxonomy (slug, name, category, hook, summary, keywords)
  - `frontend/__init__.py` — render functions: render_html(), render_digest_page(), render_archive_page(), render_archive_index()
- `curator/` — scoring, classification, email
  - `curator/topic_classifier.py` — keyword classifier mapping articles → topic slugs
  - `curator/email_sender.py` — Brevo email builder
- `fetcher/` — RSS/web fetching
- `main.py` — main pipeline entry point
- `regenerate_daily.py` — re-render pages from cached articles (requires Claude API for daily summary)
- `/tmp/rerender_only.py` — minimal re-render script (no Claude API needed; recreate each session from session notes)

## Working copy and pushing

**Never keep this repo inside OneDrive, iCloud Drive, or any other syncing folder.** A copy previously lived under
`~/Library/CloudStorage/OneDrive-Personal/Personal/Claude/Projects/Christian Curator/christiancurator`
(reached through a symlink at `~/Documents/Claude/Projects/Christian Curator`). OneDrive renamed git's temporary
object files mid write, which left hundreds of `.git/objects/xx/moved_tmp_obj_*` entries, broke `git fetch`
with `pack has 4720 unresolved deltas`, and stranded HEAD two months behind origin. That copy is an archive only.

**The working copy is `~/Projects/christiancurator`** (created 2026-09-25 by a fresh clone). It is a normal local
path, `git fsck` is clean, and it is the folder connected to Cowork.

Push credentials are stored in the macOS keychain, not in the remote URL and not in any file:

```bash
git config credential.helper osxkeychain
printf 'protocol=https\nhost=github.com\nusername=tdaly678\npassword=<TOKEN>\n\n' | git credential approve
```

`git remote -v` must show a clean `https://github.com/tdaly678/christiancurator.git` with no credentials in it.

**Always pull before pushing.** GitHub Actions commits to `main` on the Eastern morning run (target 5:00 AM America/New_York; see `.github/morning-trigger.md`), so a local run
that skips the pull will be rejected as non fast forward:

```bash
cd ~/Projects/christiancurator
git pull --no-rebase origin main
# ... make changes ...
git add <files> && git commit -m "..." && git push origin main
```

**Pre-push checks** (run all of them, with `set -o pipefail` so a piped failure is not hidden; never push a red one):

```bash
set -o pipefail
.venv/bin/python -m pytest -q
python scripts/check_conflict_markers.py    # no <<<<<<< / ======= / >>>>>>> in any tracked file
python scripts/check_topic_quality.py
python scripts/check_nav_consistency.py
python scripts/check_voices.py
```

Conflict markers (Nov 13 2026): the daily run's `git pull --rebase --autostash` hit a conflicted stash pop when our
overnight commit landed mid-run, and pushed `<<<<<<< Updated upstream` into the live homepage News column. The commit
step is now `scripts/commit_daily_run.sh`: it commits first, rebases with no autostash, falls back to a merge where
the run's generated output wins the conflicting hunks (with a `::warning` naming the files), leaves uncommitted
leftovers in a stash, runs `check_conflict_markers.py` before every push, and pushes nothing when it fails. Tests:
`tests/test_commit_daily_run.py`. Report: `.christian-orchestrator/conflict-marker-fix-report.md`.


## Daily Pipeline (GitHub Actions)
Runs automatically around **5:00 AM America/New_York** all year (the workflow `timezone` field follows DST; catch-up slots and a same-morning no-op guard are in `.github/workflows/daily_run.yml`). A punctual 5:00 AM Cloudflare ping lives in `worker/morning/` and is not live until it is deployed. Operator notes: `.github/morning-trigger.md`.

Email send and dedupe (Nov 15 2026): the workflow runs `main.py --defer-email`, which builds the email into
`output/email_pending.json`; `scripts/send_daily_email.py` sends it only after "Commit output files", so a failed gate
or commit holds the email and a catch-up slot publishes and sends the day. Every send (`send_campaign()` in
`curator/email_sender.py`, also used by `main.py` and `send_email.py`) first asks Brevo for a campaign already sent to
the list on that Eastern date and refuses if one exists or Brevo cannot answer. `force_email` (and `send_email.py
--force`) skips the check; `no_email` builds nothing. Tests: `tests/test_email_dedupe.py`. Report:
`.christian-orchestrator/fixes/email-dedupe-report.md`.

Robustness (Nov 15 2026): after the email, `scripts/verify_live.py` waits for today's archive page and homepage date
on the live site, requests one Pages rebuild after 10 minutes, and fails the run after 20 (IndexNow runs only once
live). `commit_daily_run.sh` retries a rejected push or failed fetch after 5, 15, 30 and 60 seconds. Feeds answering
429/5xx are retried after a pause (`RETRY_STATUSES` in `fetcher/rss_fetcher.py`). `check_feed_health.py` fails only
on an outage (half the feeds empty, or every Substack feed empty). Every workflow job that runs repo Python installs
`requirements.txt` (`tests/test_workflow_dependencies.py`); Pagefind is pinned (`pagefind@1.6.0`); the pipeline job
has `timeout-minutes: 60`. Report: `.christian-orchestrator/audit/robustness-report.md`.

What it commits: `docs/index.html`, `docs/topics/`, `docs/digest/`, `docs/yesterday.json`, `docs/email_draft.html`,
`docs/article_history.json`, `docs/research_articles.json`, all five sitemaps (`sitemap.xml`, `sitemap-core.xml`,
`sitemap-topics.xml`, `sitemap-voices.xml`, `sitemap-archive.xml`), `docs/archive/`, `docs/daily/` (redirect stubs),
`docs/_pagefind/`, `docs/voices/`, `docs/voices_data.json`, `docs/spotlight_topic_log.json`, `docs/feed_health.json`,
`docs/data_watch.json`, `data/` (topic data files updated by the data watch).

### Feed health and source roles (added 2026-10-30)
`fetcher/rss_fetcher.py` fetches feeds with `requests` (15s timeout, browser UA with a feed-reader UA retry, 8 threads)
and writes `docs/feed_health.json` every run: per-source `http_status`, `n_entries`, `newest_date`, `bozo`, `stale`,
`error`, plus `zero_streaks` (consecutive run days with 0 items). `scripts/check_feed_health.py` runs after the commit
and, since 2026-11-09, only warns: any source at 7+ days with 0 items becomes a `::warning` annotation and is listed in
the job summary's Feed health section, split into "Blocked on runner" (HTTP 401/403/429) and "Empty". It exits 1 only
on an outage (`docs/feed_health.json` missing, half or more feeds empty this run, or every Substack feed empty), or
with `--strict`. Fix the URL in `fetcher/sources.py`; removing a source is
Tom's call. Tests: `tests/test_feed_health_check.py`.

Known runner block (2026-11-09): all 30 `*.substack.com` author feeds return HTTP 403 on GitHub Actions every day since
the first runner run on 2026-10-31, while the same URL and headers return 200 from a home connection and from other
datacenters. Headers are not the cause; Substack's Cloudflare refuses GitHub/Azure IP ranges. None of these authors
uses a custom domain. Pew Research (`/religion/feed/`) 403s from any datacenter IP and is still unfixed.

Substack fix (2026-11-09): the `cc-feed-proxy` Worker (`worker/feed-proxy/`, https://cc-feed-proxy.tdaly678.workers.dev)
fetches only `https://<name>.substack.com/feed` (allowlist, redirects checked per hop), requires the `X-CC-Proxy-Key`
header (Worker secret `FEED_PROXY_KEY`), and caches 10 minutes. `fetch_feed()` routes Substack feeds through it when the
`CC_FEED_PROXY_URL` and `CC_FEED_PROXY_KEY` env vars are set (GitHub secrets, wired into the Run pipeline step), else
fetches directly; a Worker refusal or outage also falls back to direct. Health rows show `via: "proxy"` or
`proxy_error`. Runner proof on 2026-11-09: direct 0 of 30, through the Worker 30 of 30. The fetch-only check workflow
`substack_proxy_check.yml` is disabled; re-enable it to debug. To rotate the key: generate a new value, then
`npx wrangler secret put FEED_PROXY_KEY` in `worker/feed-proxy/` and `gh secret set CC_FEED_PROXY_KEY` with the same
value. Tests: `tests/test_feed_proxy.py`, `node --test` in `worker/feed-proxy/`.

Sources can set `role: "discovery"` (fetched and health-logged, never ranked: The Aquila Report) or a
`discovery_title_pattern` (Tim Challies' A La Carte / Kindle deals / book roundups). `score_articles()` drops discovery
items before Claude scoring.

Sponsored posts (Nov 12 2026): `fetcher/sponsored.py` drops, at ingest in `fetch_feed()`, any item whose body opens
with a paid disclosure ("This post is in partnership with ...", "sponsored by", "This is a sponsored post") or a vendor
guest post ("This is a guest post by X, Founder/CEO of Y" with no pastor/chaplain/minister role). Health rows list
`sponsored_dropped`. Carey Nieuwhof is the main case. Tests: `tests/test_sponsored_posts.py`.

Sources can also set `role: "media"` (video and podcast feeds for the Watch and Listen lane, below). Media items are
health-logged like any feed but never scored, never deduped against articles, and never placed on the board.

`docs/article_history.json` rows carry `base_score` (Claude's editorial score before boosts), `boosts` (actual delta per
mechanism), and `scored_by` (`claude` / `fallback`). Rows from 2026-09-06 to 2026-10-25 (Anthropic credit outage) are
marked `scored_by: "fallback"`, `scored_by_backfilled: true` by `scripts/backfill_scored_by.py`; exclude them when tuning.

Steps after the pipeline itself: backfill orphan voice pages, rebuild the `/topics/` hub index, rebuild the `/voices/`
category hubs, run the topic data watch, refresh recent-articles sections, inject the Featured deep dives block, regenerate the sitemaps,
build the Pagefind index, commit, then ping IndexNow.

### Editorial scoring: two axes (P1 Wave 1, 2026-10-30)
Product thesis (masthead tagline since Dec 2 2026: "Christian debates from every side", on every page, and since Dec 3 2026 also in the homepage `<title>`, meta descriptions, the About page and the email masthead; the earlier "in one place" tagline is retired everywhere; "The range of views, fairly told. Curated every day." is the footer line): one place for the whole Christian conversation and its range of views, like RealClear. The front page ranks by importance; formative depth goes
to a separate Worth Your Time lane.

- `curator/scorer.py` asks Claude for `importance` (news value, evangelical significance, debate heat) and
  `depth` (theological and formative quality), each 1 to 10. News and data are no longer capped below devotionals.
- `final_score` = importance after boosts and penalties, so every existing sort by `final_score` ranks by importance.
  `importance` mirrors it. `depth` gets penalties only (half the age penalty, previously shown, Catholic cap), no boosts.
  `base_importance`, `base_depth` are Claude's raw values; `score` and `base_score` equal base importance for old callers.
- Boost cap: the combined upward movement from mechanical boosts (`BOOST_KEYS`: tier, recency, frequency, response,
  trending, stale_source, opposing_views, independent_floor) is capped at `MAX_TOTAL_BOOST = 2.0` per article.
  Penalties are uncapped. `INDEPENDENT_FLOOR_BOOST` dropped from 2.0 to 1.0. The used budget is `boost_total`.
- `curator/lanes.py` `select_worth_your_time()` returns the top 5 by depth (min depth 6, one per source; when fewer
  than 3 qualify it drops to depth 5, deeper picks first, since Nov 22 2026), excluding
  URLs already placed in the importance lane. Rendered on the homepage and email since Wave 2, and the picks are
  written to `article_history.json` so the depth lane does not repeat.

### Evangelical focus: mainline polity cap (Tom, 2026-10-31)
Baptist and Presbyterian news is core coverage; mainline internal polity (UMC bishops and appointments, annual
conference process, routine TEC / ELCA / PC(USA) / UCC business) is not. The scorer prompt scores it 3 or below unless
it clearly matters to evangelicals (disaffiliation waves, Asbury/seminary doctrine fights, religious liberty).
`is_mainline_polity()` in `curator/scorer.py` is the title backstop: mainline body AND polity term, minus exemptions
(Asbury, Global/Free Methodist, seminary, religious liberty, the Supreme Court or a civil court, "N churches"; a
Methodist court or the Judicial Council is polity and capped since Nov 22 2026). Matches are capped at 3.0, flagged
`mainline_capped`, and kept out of the lead, board, Worth Your Time and The Debate. Never drop RNS, Christian Post or
WORLD to fix this. Tests: `tests/test_mainline_focus.py`. Notes: `.christian-orchestrator/evangelical-focus-and-schedule-2026-10-31.md`.

### Off-mission caps, briefs, audio cap, News routing (S2, Nov 22 2026)
`off_mission_kind()` in `curator/scorer.py` (with a matching scorer prompt rule) caps partisan horse-race politics,
celebrity and entertainment with an incidental faith mention, lifestyle newsletters and Catholic-internal items
(trads, Latin Mass) at 3.0 (`off_mission_capped`); `curator/editorial.py` keeps them out of the lead and at the bottom
of their board column. WORLD Sift and Christian Post `/news/` briefs (`is_news_brief()` in `curator/mission.py`) must
pass `has_faith_hook()` or the brief-only beat terms (`BRIEF_HOOK_RE`). `is_audio_video()` uses
`curator/media_kind.py` (`/erlc-podcast/`, `/episode-N`, `/p/epN`, "Ep." and "Join me as I talk with" openers).
`board_column()` sends only news reports to News; politics/data tags no longer route essays there. Tests:
`tests/test_mission_fit.py`.

### Highlighted sources: Ryan Burge (Tom, Nov 23 2026)
A source with `"highlight": "research"` in `fetcher/sources.py` (only Ryan Burge / Graphs About Religion today) gets,
via `curator/highlight.py`: a reserved sublead for each new post (published in the last 4 days, never shown before;
`reserve_highlight()` in `frontend/layout.py`, right after the Lead or the dominant story, never the Lead itself), no
Catholic, mainline polity or off-mission cap in the scorer (data on any American religious group is on mission), and
the publisher's headline instead of a Claude rewrite (`KEEP_HIGHLIGHT`). Burge posts at 7:30 AM ET Mon/Thu, so each
post first shows on the next morning's run. Tests: `tests/test_highlight_sources.py`. Report:
`.christian-orchestrator/site/S5-report.md`.

### Evangelical focus: world-news mission gate (Tom, 2026-10-31)
BBC, NYT and WSJ world feeds (`source_type: "world_news"`) carried wars, disasters, foreign politics and markets onto
the News board (Iran bases, Spain rail, Tigray, a Russian newspaper). Cause: the Haiku world-news filter had to keep one
"top story" per batch of 10 regardless of faith angle, and it kept every item when the API call failed. Both are gone.
`curator/mission.py` `has_faith_hook()` is a keyword gate (Christianity, church, clergy, religion, persecution,
religious liberty, abortion and life issues) on title + summary. In `filter_world_news_batch()` an item must pass the
gate AND be marked relevant by Claude; on an API error the gate alone decides. `build_homepage_layout()` drops any
world_news item failing the gate (`is_off_mission()`) from every lane, so cached re-renders are covered too. Christian
outlets are never gated. Tests: `tests/test_world_news_mission.py`.

### Headline voice: hard rejects (2026-10-31)
RealClear headlines (1,423 sampled, 2012 to 2026) never carry emoji, issue numbers or launch promos.
`curator/headline_voice.py` `hard_reject(title)` returns `HARD_REJECT_EMOJI`, `HARD_REJECT_ISSUE_NUMBER` (#432, Issue 12,
Vol. 3, Ep. 7, No. 45), `HARD_REJECT_PROMO` (promo collocates such as `"X" is HERE`, out now, now available, pre-order,
giveaway, book launch; never bare "launch" or "sale") or `HARD_REJECT_ROUNDUP` (Quick Things, Weekly Roundup, Things I'm
Reading, Friday Five, Open Thread, a leading "Links"), else None. `score_articles()` drops matches right after the age
cutoff, before Claude scoring, and logs each title plus a count by reason. Curly quotes are normalized first. The
patterns are documented at the top of the module. Tests: `tests/test_headline_voice.py`. Spec:
`.christian-orchestrator/realclear-headline-voice-2026-10-31.md`.

Slice 2 (2026-10-31), same module:
- `voice_score(title)` returns a net int: caps shout -30 (acronym allow-list `ACRONYMS`, quoted text ignored), `!` outside
  quotes -25, newsletter meta voice -20 ("My Week", "What I'm Reading"; not "Why I Left the PCA"), under 3 or over 14
  words -10, subject + news verb +10 (`NEWS_VERBS`), issue question opener +5. `score_articles()` adds `voice_score / 10`
  to `final_score` under the `voice` key (in `BOOST_KEYS`, so lifts share the 2.0 cap; demotions are uncapped) and stores
  `voice_score` and `voice_rules` on the article.
- `display_title(title, source)` is conservative cleanup, never new words: strips emoji, em/en dashes (comma for clause
  breaks, hyphen for ranges), ` | Outlet` tails, ` - Outlet` when it matches the source, and service tails ("here's why",
  "what you need to know", "read more"); Title Cases only an ALL CAPS shout. `apply_display_title()` runs on every
  article that passes the hard rejects (and on media items in `main.py`); when it changes something it sets
  `display_title` and fills `rewritten_title`. Claude rewriting is ON for the daily run (see Headlines under Homepage v2).
- `display_byline(author, source)` returns "Author, Outlet".
- Pulse: no em dashes. The `curator/daily_summary.py` prompt bans them and `sanitize_pulse()` (via `strip_dashes()`)
  cleans every generated paragraph. Tests: `tests/test_pulse_sanitizer.py`.
- Site-only republish: run the Daily Curator Run workflow with `no_email: true` (runs `main.py --no-email`, overrides
  `force_email`).

Slice 3 (Nov 1, Jarvis-greenlit), same module:
- `hard_reject(title, source)` also returns `HARD_REJECT_DATED_COLUMN` (title ends in a date set off by `(`, `:`, a dash
  or comma, or is only a weekday date: Works & Wonders, A La Carte, WORLD "morning news", Pew weekly updates) and
  `HARD_REJECT_REVIEW_META` ("lives up to its title / the hype / ..."). Allow-list `DATED_ALLOW`: World Magazine
  `^The World and Everything in It: ` and Albert Mohler weekday-date Briefing titles. `is_dated_briefing()` lets those
  sit on the board or in Watch and Listen but never the lead.
- `voice_adjustments()` adds `REVIEW_SOFT` -20 (`^review:`, "a review of", "new and notable") and
  `DEMOTE_CLAIMLESS_SHORT` -15 (`is_claimless_short()`: 2 to 5 words, no `:`/`?`, no verb, no `CLAIM_NOUNS`, starts
  with "The" or "Noun of Noun"; "tyranny" is deliberately not a claim noun). Claimless titles are board/lane fill only:
  never lead, sublead or any email slot.

Slice 4 (S2, Nov 22 2026): `hard_reject()` also catches day-month-year dated columns ("Meanderings, 21 November
2026"), "Join me for/at/on", "New Podcast:", "notes for the weekend", "books I read", "My Nine Books", "Monthly(ish)
Newsletter"; `hard_reject_description()` checks the description's opening. `is_claimless_short()` covers any 2 to 5
word title with no verb. `curator/title_rewriter.py` keeps the publisher title for podcasts, roundups and newsletters
(`keep_publisher_title()`), and `fact_rejection()` refuses a rewrite that turns a question into a statement, adds an
uncredited should/must, adds an `INVENTED_NOUNS` word (white paper, report, study, groups) or names anything absent
from the title, summary, byline or outlet. Tests: `tests/test_headline_voice.py`, `tests/test_title_rewriter_facts.py`.

### Cross-day repeats (Nov 1)
- `output.load_yesterday_shown()` returns the latest `date_shown` before today and its URLs (url + canonical_url).
  `score_articles(..., yesterday_urls, yesterday_date)` flags matches `shown_yesterday`; every earlier-shown match
  gets the soft `PREVIOUSLY_SHOWN_PENALTY` (-4.0). Both are logged as "Cross-day exclude: ..." and
  "Previously-shown penalty ... applied to M older articles."
- `build_homepage_layout()` no longer drops `previously_shown` from the pool. `shown_yesterday` items are barred from
  the lead, subleads and debate; `email_sender._email_layout()` filters every email slot with `email_eligible()`.
  They may still appear on the page board. Worth Your Time and Watch and Listen still skip all previously shown items.
- `save_article_history(outbound_articles(layout))` in `main.py` replaces the old top-20 + lane-picks saves.
- `scripts/backfill_history.py` (dry run by default, `--write`) appends rows (`scored_by: "backfill"`) for editions
  read from git (`EDITIONS`); Oct 31 and Nov 1 were backfilled on 2026-11-01. Exclude those rows when tuning.
  Tests: `tests/test_cross_day_and_voice.py`.

### Homepage v2 (P1 Wave 2, 2026-10-30)
`frontend/layout.py` `build_homepage_layout()` decides every homepage placement; `render_html()` renders it, returns
it, and `main.py` passes it to `send_email()` so page and email agree. Each URL appears once. Order on the page:
1. Masthead strip: date, `Updated H:MM AM ET` (actual render time), one-line Pulse (first sentence, max 20 words)
2. Lead + 3 subleads: 4 picks, one per source, not previously shown, ordered by the Pulse and content kind
   (see Ideas over scandal, below)
3. Board: three columns (Church & Theology / Commentary & Debate / News, in that order since 2026-11-12), 22 each,
   max 3 per source per column; a non-dominant scandal story sinks to the bottom of its column.
   `board_column()` routes by world_news source, perspective `news`, or tags news/data/politics, then
   theology/church life/missions/devotional/prayer/apologetics tags or a theology/devotional source; else commentary
4. The Debate: Claude point/counterpoint pairings, else scorer `opposing_pair` supportive vs. critical; omitted when none
   (`curator/point_counterpoint.py`, tightened 2026-10-30). Claude sees title, source, perspective, cluster/tags and a
   snippet, must state thesis A and thesis B, and every pair (Claude, cached or fallback) must pass `validate_pair()`:
   different sources, not both news/neutral, not the same stance, not the same story (shared distinctive proper nouns
   unless one is supportive and the other critical). Tests: `tests/test_point_counterpoint.py`
   Revived Nov 22 2026 (nothing had rendered since Oct 31): candidates are `max(importance, base importance, depth)
   >= 6`, argued pieces first (`debate_candidates()`); shared names are allowed when Claude stated two different
   theses and neither side is a news report; the layout pairs after the lead block is chosen, so a pair may take a
   sublead (the next pick fills the slot) and only a pair touching the Lead is dropped. Every rejection (Claude stage
   and layout, `layout["debate_notes"]`) is logged and written to the job summary by `write_debate_summary()` in
   `main.py`. History rows carry `perspective` and `opposing_pair`. Tests: `tests/test_debate_revival.py`
5. Worth Your Time (depth lane), 6. Watch and Listen (media lane, below), 7. Research & Data
   (`docs/research_articles.json`), then signup, then a compact topic row (the 70-topic grid left the homepage
   in the Dec 2 2026 calm redesign: two columns, five headlines per section, each with a More link)
Headline clicks are tracked by one delegated gtag listener reading `data-pos` / `data-src`. Sample render: ~78 outbound
article links. Since 2026-11-01 every rendered article (`outbound_articles(layout)`: lead, subleads, board, debate,
lanes, research) is logged to history with url + canonical_url, one row per article per day (see Cross-day repeats).
- Audio/video cap: at most `MAIN_LANE_MAX_AUDIO_VIDEO = 2` podcast or video items (`is_audio_video()`: a `/podcast`
  URL path, a YouTube/Vimeo host, a "Podcast:"/"Video:" title prefix) in the lead block plus board combined.
- Tags and personas are validated against `curator/vocab.py` allowlists (with an alias map); unknowns are dropped
  and logged once per run.
- `curator/dedup.py` collapses cross-feed duplicates before ranking: canonical URL (https, no www, no tracking params,
  no trailing slash), then normalized title (25+ chars). Survivor preference: primary over discovery, the source whose
  domain matches the link, christian over world_news, then sources.py order. Losers are listed in `also_from`.
- Headlines: `curator/title_rewriter.py` rewrites titles in RealClear voice whenever `CC_REWRITE_TITLES=1`, and the
  daily workflow sets it (`.github/workflows/daily_run.yml`, since commit b329bb936, Nov 4 2026). The rewrite is for
  the front page and the email only (Tom). Anywhere a headline sits under a writer's byline (voice pages, Recent
  Articles blocks on voice and topic pages, archive and digest pages, topic curated entries) shows the publisher's
  own headline: `original_title` is set at ingest and stored in archive `meta.json`, `article_history.json` and
  `yesterday.json`; templates use the `pub_title` filter (`curator/original_titles.py` `byline_title()`), which only
  trims a site tail, whitespace and dashes. Rows saved before Nov 12 2026 use headlines recovered from the article
  pages into `data/original_titles.json` by `scripts/backfill_original_titles.py`; an item with no known publisher
  headline is left off voice and topic Recent Articles. Tests: `tests/test_original_titles.py`.
- Rewrite health (Dec 5 2026): rewriting never stopped, but after the Nov 22 fact guards the share of sent titles
  that came back as an accepted rewrite fell from about 78% to about 43% (Dec 5: 113 sent, 57 accepted, 56
  rejected), and nothing reported it. Three fixes in `curator/title_rewriter.py`, with every guard rule kept:
  (1) The entity guard's common vocabulary now includes a shipped word list, `curator/data/common_words.txt.gz`
  (loader, `EXTRA_WORDS` for demonyms and contractions, and `NAME_WORDS` for words that are also names, in
  `curator/common_vocab.py`), so an ordinary Title Case word (Felonies, Revenue, Surpass) is not read as a name.
  Regenerate it with `python3 scripts/build_common_vocab.py --write` on a machine with `/usr/share/dict/words`
  (the runner only reads the committed file): lowercase dictionary words plus words the repo's prose writes in
  lowercase, minus words the site nearly always capitalizes (Piper, Moody, Pew). Initials are matched by letter
  ("C.S." equals "C. S." and "CS") and a possessive is read as its noun. (2) A first rewrite rejected for
  `RETRY_REASONS` (modality, uncredited opinion, invented noun, unknown entity) gets one more Haiku call with
  the reason in plain words (`retry_feedback()`); a second rejection shows the cleaned publisher title. (3) Every
  rejection is logged with its reason (a `META_REPLY` used to be silent, and a reply with a note under the
  headline is now read by its first line), the summary line adds retries and reasons, `main.py` writes
  `docs/title_rewrite_health.json` (`sent`, `skipped`, `accepted`, `rejected`, `errors`, `retried`,
  `retry_accepted`, `rejected_by_reason`, `accepted_rate`; committed by the daily run), and an `accepted_rate`
  under `WARN_ACCEPTED_RATE` (0.60 of sent) prints a `::warning` annotation without failing the job. History rows
  carry `rewrite_rejected` when the publisher title was shown for that reason. Tests:
  `tests/test_title_rewrite_health.py`.
- No "Writer Argues" (Tom, Dec 6 2026): 12 of that day's 41 rewrites ended in "Writer Argues", "Author Argues" or
  "Pastor Argues", because the prompt told Claude to credit an opinion to the writer. RealClear never does: a study
  of 599 headlines from 12 RealClear sites that day found none, and no use of argues, contends or insists; opinion
  is stated as a claim, a Why / How headline, a noun phrase or a colon title, and the byline names the writer. The
  style guide is `curator/data/realclear_voice.md` (sample: `curator/data/realclear_headlines_sample.json`). The
  rewriter prompt is driven by it: `build_prompt()` loads the guide's `PROMPT-RULES` and `PROMPT-EXAMPLES` blocks,
  so edit voice rules and examples there, not in the Python. `attribution_scaffold_rejection()` returns
  `REWRITE_ATTRIBUTION_SCAFFOLD` for a generic figure plus a saying verb ("Author Says", "Pastor Warns", "Critics
  Say"), any trailing ", Name Argues" tag, and argues / contends / insists / opines unless the publisher's title uses
  the verb. News attribution passes ("Mohler Says ...", "Court Rules ...", "Mohler: ..."). The reason is in
  `RETRY_REASONS` (one retry, then the cleaned publisher title) and in `rejected_by_reason`. The fact guards are
  unchanged and run first; a rewrite that adds should or must is still rejected, and the retry now says to drop
  the word, never to add a credit. Tests: `tests/test_title_rewriter_attribution.py`.
- Visible headlines (Tom, Dec 10 2026: rewriting "broke again"): it had not. The rewriter accepted 81% of sent
  titles that morning, but the Lead was the raw publisher label "On Passing Through" (its rewrite was rejected
  `DEMOTE_CLAIMLESS_SHORT` and the fallback still won the Lead) and the first sublead was a sentence case question.
  It recurred because the Dec 5 and Dec 6 fixes measured the rewriter's accepted share of sent titles, and the lead
  gate read the publisher title, checked before the rewrite. Nothing looked at the slots the reader judges by, so
  the top of the page looked rewritten only when the right kind of article won the Lead. Now
  `curator/title_health.py` (no API client) holds the rule and the metric. `lead_title_problem(article)` judges the
  displayed title (`rewritten_title or title`): a rejected rewrite's fallback label (`META_REPLY`,
  `DEMOTE_CLAIMLESS_SHORT`), a fallback that fails the voice gate, a numbered, dated, newsletter or claimless
  title stays out of the Lead and subleads (`lead_block_eligible()`; `is_claimless()` reads the shown title too)
  and sits below the other headlines of its board column. Nothing is removed from the page. In the rewriter: a
  claimless rewrite gets the one retry ("state what the piece claims, with a verb"), `display_title()` strips a
  leading serial number ("800. "), every title shown without a rewrite goes through `headline_case()` (a sentence
  case title becomes Title Case, capitals only), a refusal is matched by whole words ("AI Cannot Replace ..." was
  being read as "i cannot"), and a reply equal to the publisher title counts as `unchanged`, not `accepted`
  (so `accepted_rate` reads a few points lower than before Dec 10). Each article and history row carries
  `rewrite_status` (accepted, unchanged, kept, rejected, error, no_summary). `main.py` prints one "Visible
  headlines" line and stores the counts under `visible` in `docs/title_rewrite_health.json` (lead, subleads and
  the first 5 of each board column: rewritten, kept, unchanged, fallback, raw, `ok_share`, `lead_is_fallback`,
  `not_rewritten`). `scripts/check_title_health.py` runs after the commit ("Fail run if title rewriting stalled")
  and fails the job when the health file is missing or not from this run, nothing was sent, `accepted_rate` is
  under `FAIL_ACCEPTED_RATE` (0.60), or calls failed and none was accepted; it only warns when the Lead is a raw
  fallback or under `WARN_VISIBLE_OK_SHARE` (0.50) of the visible slots show a rewrite or a kept title.
  Questions, podcasts and highlighted sources still keep the publisher title by design. Tests:
  `tests/test_visible_title_health.py`.
- `article_history.json` rows now also carry `importance`, `depth`, `base_importance`, `base_depth`, `canonical_url`.
  Rows before 2026-10-31 are single-axis; do not mix them with two-axis rows when tuning.

### Ideas over scandal: the lead block follows the Pulse (Tom, 2026-11-12)
Thinking, philosophy, theology and praxis lead; news is second; scandal is last. `curator/editorial.py`
(no API client) decides the lead block order and `build_homepage_layout(..., daily_summary=...)` applies it, so page
and email agree.
- `content_kind(a)`: `scandal` (any `SCANDAL_RE` word in the title; "crisis" / "investigation" alone only on a news
  report; plagiarism was added to `SCANDAL_RE`), `news` (`is_news_report()`), `ideas` (a theology, apologetics, church
  life, missions, devotional, prayer, family, suffering or work tag), else `commentary`.
- Tiers, one per source: 0 Pulse-cited (any kind but scandal, `final_score >= 3`, in the Pulse's mention order);
  1 ideas on a Pulse theme; 2 other ideas; 3 commentary (tiers 1 to 3 need `final_score >= 5`); 4 news, filler only.
  Scandal never fills. Tiers 1 to 4 sort by 0.5 importance + 0.5 depth.
- Pulse-cited (`pulse_cited_urls()`): the Pulse's own `sources` list (Claude returns it; stored as `source_urls`,
  validated against `candidate_urls`), then links and named writers / outlets by position. A named author beats an
  outlet of the same name; outlet names inside a link's anchor text belong to that link.
- Dominant story (the high bar): news or scandal with `final_score >= 8.5` carried by 4+ distinct outlets (cluster
  plus dedup `also_from`). It gets one reserved slot, the first sublead, and takes the Lead only when nothing else
  qualifies.
- Replay: `.venv/bin/python scripts/replay_lead_block.py 2026-11-12 2026-11-11` prints before/after Lead and email top
  8 from `article_history.json` rows (writes nothing). Tests: `tests/test_ideas_over_scandal.py`. Report:
  `.christian-orchestrator/ideas-over-scandal-report.md`.

### Watch and Listen media lane (P1 Wave 3, 2026-10-30)
A compact homepage and email section of 3 to 5 videos and podcast episodes from trusted evangelical voices.
- Sources: the `MEDIA SOURCES` block at the end of `SOURCES` in `fetcher/sources.py`, each with `role: "media"` and
  `media_format` (`video` / `podcast`). Their order is editorial priority. Current list: Truth Unites (Gavin Ortlund,
  YouTube), The Gospel Coalition (Video) (YouTube), Mere Fidelity, The Russell Moore Show, BibleProject Podcast,
  Gospelbound, The Holy Post, Ask Pastor John. Rejected candidates and the reason are listed under the watchlist at the
  bottom of `sources.py`. Before adding one, confirm the feed returns items with a post in the last 60 days.
- Fetching (`fetcher/rss_fetcher.py`): YouTube Shorts (`/shorts/` links) are dropped. Podcast items carry
  `duration_seconds` from `itunes:duration`. Feeds whose episodes have no page of their own (no link, or every item
  links the show homepage) set `apple_podcast_id`; the fetcher maps each episode guid to its Apple Podcasts episode URL
  with one lookup call. Items that still have no episode URL are never shown.
- `main.py` splits media items off right after the fetch (they skip scoring, the title rewriter, pairings and voices),
  marks `previously_shown` from `article_history.json`, stores them under `"media"` in `output/articles.json` (so
  `regenerate_daily.py` keeps the lane) and passes them to `render_html(media_items=...)`. `score_articles()` also drops
  `role: "media"` as a backstop.
- Selection: `curator/lanes.py` `select_watch_and_listen()`: published in the last 7 days, not previously shown, not
  placed elsewhere on the page (canonical URL), newest item per source, one per source. Items from the last 2 days
  first, then source priority, then recency. Keeps at least one video and one podcast when both qualify. Returns []
  (section omitted on page and in email) when fewer than 2 qualify (3 until Nov 22 2026). No Claude call.
  All eight media feeds answer 200 with an episode in the last week (feed_health, Nov 1 to 21); the gaps come from
  rotation: about 8 to 10 new episodes a week against 3 to 5 picks on each day the lane shows.
- `build_homepage_layout()` picks the lane after Worth Your Time and before the board, adds it to the placed set and
  `outbound_urls()`. The page shows format, duration when known, original title and source; links open in a new tab.
- Picks shown are written to `article_history.json` with `scored_by: "media"`, so the lane rotates. Exclude those rows
  when tuning the scorer.

### Sitemaps: there are five files, not one
`docs/sitemap.xml` is an **index** that points at three children: `sitemap-core.xml` (6 URLs), `sitemap-topics.xml` (70),
`sitemap-voices.xml` (204 since the Nov 12 2026 voices cleanup). `sitemap-archive.xml` (every `/archive/YYYY-MM-DD/` edition page) is still written by `regenerate_sitemap()` but,
since 2026-10-26, is deliberately **not listed** in the index (crawl budget goes to topics and voices).
`sitemap-daily.xml` is gone (Dec 3 2026): `/daily/` pages are noindex redirect stubs and are never listed;
`regenerate_sitemap()` deletes a leftover copy. Anything that
suppresses a page must also remove it from the relevant child sitemap, or the signals conflict.

**Voice indexing rule (Nov 12 2026).** `curator/voice_pilot.py` `needs_noindex(entry, credited_urls)` is the rule for
every voice page: indexable only when `"reviewed": true`, or with 2+ of the writer's own verified pieces (Start here
picks plus archive pieces under the publisher headline) and a sourced bio (`bio_sources`). New pages from
`voice_generator.generate_new_voice_pages()` are written noindex and added to `voices_noindex.json`. The 994 pages
the voices audit marked noindex (`data/voices/noindex-2026-11-12.txt`) were noindexed and dropped from the sitemap by
`scripts/apply_voice_noindex.py`; the pages and links stay. `scripts/check_voices.py` (daily workflow, before the
commit) fails on an indexable page below the bar (ratchet: `scripts/voices_check_baseline.json`, empty since the
Nov 12 overnight run), a noindex mismatch, any em or en dash on a voice page or in `voices_data.json`, a retired slug
that is linked or has data, a Recent Articles headline that is not the publisher's, or a deceased writer's Recent
Articles listing a piece curated after the death. `--report` lists all, `--update-baseline` locks in improvements.
Tests: `tests/test_check_voices.py`.
Sourced bios for legacy pages (overnight Nov 12 2026): `scripts/apply_voice_bios.py` (dry run by default, `--apply`)
takes research rows (`decision` bio / journalist / noindex, `bio`, `role`, `affiliation`, `website`, verified `books`,
`deceased`, `died`, `bio_sources`), rewrites the `voices_data.json` record, removes unsourced education, FAQs and quick
facts, refreshes the page in place and its /voices/ card, and noindexes the noindex rows. It never changes a display
name. The 160 rows used (identity check and notes per writer) are in `data/voices/bio-research-2026-11-13.json`.
Tests: `tests/test_apply_voice_bios.py`.
Deceased writers: `deceased: true` plus `died` (ISO date or year) in `voices_data.json` or `pilot.json`.
`build_recent_articles.before_death()` keeps only pieces curated on or before the death (none when no date is
recorded), on the daily refresh and in `build_voice_pilot.py`. Tests: `tests/test_deceased_recent.py`.
Voice pages listed in `frontend/voices_noindex.json` are skipped by the sitemap generator. Voices cleanup step 4 (Nov 12 2026): 13 more
duplicates merged (`PAIRS` in `scripts/merge_duplicate_voices.py`; andy-davis and mary-hannah were confirmed from the
publishers' pages first) and seven non-person pages retired through `retire_posting_accounts.py` (outlets Lifeway
Research and Mere Orthodoxy, the FM AI byline, credit strings, an email slug). Ingest guards: `clean_author()` keeps
the name from "Words by X", returns "" for photo, presenter, producer and machine ("FM AI") credits, and strips email
and domain tokens; `name_junk_reason()` rejects credit lines, machine bylines and outlet names (non-independent
sources). Merged duplicate voices are
recorded in `frontend/voices_redirects.json` (loser → survivor); the loser's page is a noindex meta-refresh stub, and
`scripts/merge_duplicate_voices.py` holds the pair list.

Voices cleanup (Tom, Dec 4 2026): two WORLD writers were merged under the name WORLD uses now (elizabeth-russell into
elizabeth-black, bekah-mccallum into bekah-bernhardt; both in `PAIRS`), dan-perkins was retired (wrong person; its one
piece, WORLD's "Is the West breaking up?", is Lauren Smyth's), r-albert-mohler displays "R. Albert Mohler Jr." (slug
unchanged) and michael-brown has a website. `scripts/voices_cleanup_2026_12_04.py` (dry run by default, `--apply`,
idempotent) did the hand steps: old-name bylines in archive pages and `meta.json`, the reattribution, the survivors'
sourced records, the display name and the website; run it before the merge and retire scripts. A page named with a
suffix also answers to the bare name: `load_voices_by_name()` indexes `base_name()`, so "R. Albert Mohler" still links.
`extract_new_authors()` skips any slug or byline name in `voices_redirects.json`, so a merged or retired voice never
gets a new page, even with its stub directory gone. Reruns of the merge and retire scripts leave old stubs unchanged
(stubs are written with the favicon block). Tests: `tests/test_voices_cleanup_dec4.py`.

### Voices pilot (live Nov 12 2026; Tom approved all five drafts)
- Voice page titles are `Name: Articles and Bio | Christian Curator` (shortened Nov 22 2026) (`voice_page_title()` in
  `curator/voice_generator.py`; `scripts/fix_voice_titles.py` applied it to existing pages). No em dashes in Voices templates.
- Five pilot pages (dawn-sherillporter, alex-harris, brandon-corley, chandler-vannoy, david-powlison) are
  rendered from `data/voices/pilot.json` by `scripts/build_voice_pilot.py` (renderer `curator/voice_pilot.py`): dek, sourced
  bio with Last updated, where they write, Start here picks, recent pieces (static `CC-RECENT-ARTICLES` block), topics,
  related voices, ProfilePage + Person schema. Every bio fact needs a source link. Drafts stay `"reviewed": false` until
  Tom approves; an unreviewed page with no bio and no picks is noindexed, added to `voices_noindex.json` and dropped from
  `sitemap-voices.xml`. Topic hubs get a `<!-- CC-TOPIC-VOICES:START --> ... END -->` "Writers on this topic" block before
  `AEO-RELATED-TOPICS`. `update_voice_backlinks.py` skips pilot slugs. Rerun the builder after editing the data file.
- `build_recent_articles.py` replaces its block in place (the old remove-and-reinsert added a blank line per day) and
  lists up to 10 pieces on voice pages. Tests: `tests/test_voice_pilot.py`.
- One bad item can be kept off a writer's Recent Articles block without dropping the block:
  `data/voices/recent_exclusions.json` (slug -> rules naming a piece by `url` or publisher `title`, with a reason).
  `collect_by_voice()` applies it, so the daily refresh, the pilot builder and `check_voices.py` agree. First rule
  (Nov 13 2026): Ferguson's "What Were the Ninety-Five Theses?" (`feeds.ligonier.org`). Tests: `tests/test_recent_exclusions.py`.
- Voices cleanup step 3 (Nov 12): sourced corrections in `voices_data.json` (each corrected record carries
  `bio_sources`): John MacArthur in the past tense (died July 14, 2025; gty.org/memorial, CT), the identity mixes
  (michael-g-brown, william-barcley, christy-smith, cody-benjamin, emily-brown, elizabeth-russell), unsourced health
  and family details removed, and secular reporters reduced to a neutral line with no faith claims. Pages were
  refreshed with `scripts/apply_voice_enrichment.py <slugs>` (needs `beautifulsoup4`) plus the meta box, book list and
  /voices/ card. Tests: `tests/test_voice_facts.py`.
- Bios and FAQs on all voice pages and in `voices_data.json` are em dash free (Nov 12); `generate_bio_data()` tells
  Claude not to use dashes and runs `strip_dashes()` on bio, role and affiliation.

### First Things bylines and posting accounts (Nov 12 2026)
First Things' feed `dc:creator` (and the page's `pagePostAuthor`) is the WordPress posting account, not the writer.
Sources with `byline_from_page: True` (First Things only) get each item's author from the article page
(`<meta name="author">`, else JSON-LD author) via `apply_page_bylines()` in `fetcher/rss_fetcher.py`; an unreadable
page or one naming nobody leaves the author empty, never the posting account. Health rows carry `byline_from_page`
counts. `scripts/retire_posting_accounts.py` (dry run by default, `--apply`) retires a posting-account voice page:
reattributes archive bylines and `meta.json` from the article pages, re-renders the archive index, writes a noindex stub
to `/voices/`, and records the slug in `voices_redirects.json` with `"to": ""` (retired: the name is never linked).
Retired: abby-silva, german-saucedo, paul-howard, jillian-parks, stephen-walker, chloe-hoyle (all Nov 12). Four of them
are staff who also byline a few real First Things pieces (German Saucedo writes as "Germán S. Díaz del Castillo"); those
bylines stay as plain text. The script also rewrites the homepage and digest, retries unreadable pages one at a time
(the site rate-limits a big run), and handles the April 2026 byline format. Add a slug to `ACCOUNTS` and rerun to retire.
Mere Orthodoxy (Ghost) bylines (Nov 13 2026): the page metadata (JSON-LD author, `data-post-author`) names "Mere
Orthodoxy" or Jake Meador (the editor) on essays by others. `byline_from_page` is set on the source, and
`page_byline()` runs the outlet readers in `VISIBLE_BYLINE_READERS` before any metadata: CT's `ga4ArticleContext` and
`ghost_visible_byline()` (the post's `author-*` tags in the `data-byline` block; strict, so a block with no author tag
names nobody; "Name, III" keeps one writer; a couple tag "John and Jena Starke" becomes two). Add a reader there for
another outlet. `scripts/reattribute_bylines.py` covers `mereorthodoxy.com` and takes `--domain`, `--since` and
`--report`; the Nov 13 sweep (127 bylines since Aug 15, every page opened) is in
`.christian-orchestrator/reattribution-2026-11-13-mere-orthodoxy.json`. `BYLINE_OVERRIDES` still holds hand checks.
Tests: `tests/test_mere_orthodoxy_bylines.py` (trimmed live pages in `tests/fixtures/mere_orthodoxy/`).
`retire_posting_accounts.py` reruns are idempotent (Nov 13 2026): an account already retired (redirect `"to": ""`)
keeps its archive bylines unless `--recheck`, and `KEEP_BYLINE` ("fm-ai") always keeps the publisher's own byline as
plain text. Tests: `tests/test_retire_posting_accounts.py`.
`scripts/fix_voice_titles.py` never touches pilot pages (`data-cc-voice-pilot`); their titles come from `page_title()`.
Tests: `tests/test_first_things_bylines.py`, `tests/test_voice_redirects.py`.

### Name suffixes stay with the name (Dec 3 2026)
"R. Albert Mohler, Jr." is one writer. `curator/author_names.py` `split_authors()` is the only byline splitter
(homepage, digest and archive author links via `frontend.format_author_links`, archive `meta.json` author lists,
`archive_sections`, `reattribute_bylines.py`, `retire_posting_accounts.py`): generational suffixes join without a
comma ("R. Albert Mohler Jr.", "Henry Jones III"), degrees keep it ("Jemar Tisby, PhD"), and `voice_slug()` looks the
writer up by the bare name. `scripts/fix_split_suffix_bylines.py` (dry run by default, `--apply`, idempotent) repaired
the published pages and meta files and re-rendered the archive index. Tests: `tests/test_author_names.py`.

### Independent writers are credited by name (Dec 4 2026)
`frontend/bylines.py` `byline_parts(article)` is the one rule for who a byline credits (homepage `source_line`,
archive and digest templates through the `byline_author` / `byline_outlet` filters, `archive_sections._byline`,
archive `meta.json`). An `independent: True` source is named after its writer (Ryan Burge), so the writer is
always shown and linked: the feed byline when there is one, else the source name, and the outlet is not repeated
when the two match. Outlets are unchanged (no author, or author equal to the outlet, prints the outlet alone).
Any hand-built Jinja `Environment` that loads those templates must call `bylines.register_filters(env)`.
Archive pages rendered before this still print the bare source name; `build_recent_articles.block_voice_slugs()`
credits such a block (no author printed at all) to the writer's voice slug, so no archive page was rewritten.
Ryan Burge's page has a sourced bio (`bio_sources` in `voices_data.json`, source links on the page) and is
indexable under `needs_noindex()`, not `reviewed`. Tests: `tests/test_eponymous_bylines.py`.

### More posting accounts: CT, 9Marks, WORLD, Pew (voices cleanup, Nov 12 2026)
`byline_from_page` is also set on Christianity Today, 9Marks, World Magazine and Pew Research. On CT pages
`page_byline()` reads the visible byline (`ga4ArticleContext.byline`, cleaned by `clean_visible_byline()` of "Interview
by", "in <Place>" and "- Outlet" decorations), never Yoast's JSON-LD author, which is the editing account
(`point_editor`). A source's `media_url_pattern` turns matching items into media with no byline (WORLD
`/podcasts/`); `drop_url_pattern` drops items at ingest (Pew `/newsletter/` and `?prc_newsletter=`), logged as
`url_dropped` in the health row. `scripts/reattribute_bylines.py` (dry run by default, `--apply`, `--no-fetch` to use
only the page cache) re-read every archived piece on those four domains and rewrote 1,206 archive bylines (CT editors
credited with pieces they only edited, posting accounts); an unreadable page keeps its byline unless it is a known
posting account. Retired with stubs (ACCOUNTS in `retire_posting_accounts.py`): jeri-choi, keegan-martin,
arla-eicher, anna-jackson, beshay-sakla, reem-nadeem, sara-atske. Tests: `tests/test_posting_accounts.py`.

WORLD bylines on the runner (Dec 4 2026): wng.org page reads fail on GitHub Actions most mornings (`feed_health.json`:
every page `failed` on 16 of 22 runs, Nov 13 to Dec 4) while the feed itself answers 200, so WORLD pieces arrived with
no writer. `_get_page()` in `fetcher/rss_fetcher.py` now sends browser headers, retries a timeout / 429 / 5xx once, then
asks the `cc-feed-proxy` Worker for pages matching `_PROXY_PAGE_RE` (wng.org `/sift|roundups|articles|opinions/<slug>`;
`allowedPageUrl()` in `worker/feed-proxy/proxy.js`, live only after `npx wrangler deploy` there). When the page still
cannot be read, a source that lists `posting_accounts` (WORLD only: the editors who post other writers' pieces) keeps
the feed item's `<author>` unless it is one of them; everyone else stays empty as before. The health row's
`byline_from_page` gains `from_feed` and `errors` (reason -> count), which is where to look for the runner's actual
failure. WORLD's feed author is the poster, not always the writer, so the page stays the first source. Tests:
`tests/test_world_bylines.py` (fixtures in `tests/fixtures/world/`).

## P2: engagement and sourcing (2026-10-30)

### P2.1 Click tracking (GA4, no second analytics stack)
- Recording: homepage headlines (`data-pos` / `data-src`) fire one delegated GA4 `article_click` event with
  `link_url` = the publisher URL (beacon transport). Digest and archive pages send the same event inline. GA4
  enhanced measurement also logs every outbound link as `click` with the same built-in Link URL dimension.
- Storing: `scripts/fetch_click_counts.py` (daily step after the pipeline, `continue-on-error`) asks the GA4 Data API
  for eventCount by date, eventName and linkUrl over the last 7 days, takes the larger of `article_click` and `click`
  per day and URL (same physical click, never summed), keys by `canonical_url`, and writes `docs/click_counts.json`
  (`urls[canonical] = {url, total, by_day}`, every clicked outbound link including board items) plus the `clicks`
  field on matching `article_history.json` rows. Backfill with `--days 90`.
- Reading: `python scripts/fetch_click_counts.py --top 20` prints the most clicked URLs from the stored file.
  Clicks are stored only; they do not feed scoring yet.
- Needs Tom: GitHub secrets `GA4_PROPERTY_ID` and `GA4_SERVICE_ACCOUNT_JSON` (a Google Cloud service account key with
  the Analytics Data API enabled, added as Viewer on the GA4 property). Without them the step prints a skip notice.
- Email clicks are not included; Brevo's own click stats cover the email.

### P2.2 Story clustering
- `curator/clusters.py` `build_story_clusters()` groups the ranked fresh pool by story identity (since Nov 22 2026;
  `topic_cluster` names themes and only adds weight): `same_story()` needs weight 2 from shared distinctive names
  (capitalised words the day's pool never writes in lower case, minus `STOP`; 1 in both headlines, 0.5 snippet only),
  shared 3+ digit numbers or percentages other than the current year (1.5), a publisher named by the other article
  or by both (1 each), or a shared `story_id`. Stories are connected groups. It folds in dedup copies (`also_from`,
  plus `also_links` = [{source_name, url, title}], which `curator/dedup.py` now records for each collapsed copy). A
  story with 3+ distinct outlets (`MIN_OUTLETS`), or 3+ copies from two outlets, shows once, at its best-ranked
  article, with an `also: World · RNS` line (max 4 links, one per source). The other copies
  are removed from the lead pool, board and Worth Your Time. Under threshold nothing changes.
- `build_homepage_layout()` returns `siblings` (representative URL -> links); `also_line()` in `frontend/template.html`
  renders it under the lead, subleads and board items with `data-pos="also"` so the clicks are tracked. The email
  ignores `siblings`, so the CTR trims are unchanged. Tests: `tests/test_clusters.py`.

### P2.3 Discovery queue
- `fetcher/discovery.py` `run_discovery_queue()` runs in `main.py` right after the fetch (wrapped in try/except).
  Discovery items from sources that opt in (`harvest_links: True`, or a `discovery_harvest_pattern` title regex; Tim
  Challies sets `r"A La Carte"`) have their outbound links harvested from the feed HTML. Dropped: the roundup's own
  domain, stores, social and video hosts, `store.`/`shop.`/`grow.`/`gift.` subdomains, images, bare homepages,
  sponsor links (`utm_source=challies`), anchors under 3 words, roundups older than 3 days.
- Queue: `docs/discovery_queue.json` (`entries[canonical_url] = {url, anchor, found_via, found_in, found_on, status,
  attempts}`), committed daily. Already-shown URLs are skipped; entries expire after 7 days.
- Graduation: up to 25 pending entries per run are fetched; og:title, description, site name, author and published
  time become a normal article (`role: "primary"`, `discovered_via`, `creates_voices: False` unless the domain belongs
  to a configured source, whose name and category it then takes). They go through `score_articles()` like any feed
  item, and dedup collapses them against feed copies. Status becomes `graduated`; two failed fetches mark `failed`.
- Non-articles never graduate (S2, Nov 22 2026): `blocked_reason()` refuses app stores, Amazon and `amzn.to`,
  affiliate redirectors (`*.sjv.io`), Wikipedia, store and hub paths (`/collections/`, leading `/books/`, ebooks) and
  topic index pages, at harvest, before fetch and on the final URL; `anchor_ok()` refuses junk anchors ("see here",
  "Download"); `clean_url()` strips `gift_*` and `utm_*`. Substack pieces are credited to the writer, not
  "substack.com". Blocked queue entries get `status: "blocked"`.
- The Aquila Report does not harvest: its feed has no original link and its pages are behind a Cloudflare challenge.

### P2.4 Quarterly prune of quiet independents
- `scripts/prune_sources.py` checks every `independent: True` primary source. It moves when it has 0 placements in 90
  days (article_history rows plus `docs/archive/` day pages) AND under 2 posts a month (live feed, items in the last
  90 days / 3). Sources first added under 90 days ago (per `git log -S`) are exempt.
- Default is a dry run that prints a table; `--report PATH` also writes it as markdown. `--apply` removes each mover's
  dict from `SOURCES` and appends a dated line to the "Voices watchlist (NOT fetched)" comment block at the bottom of
  `fetcher/sources.py`, which is for topic-page curation only. Review the diff and commit by hand.
- Run early Jan / Apr / Jul / Oct. First dry run (2026-10-30, not applied): Hannah Anderson, Katelyn Beaty, Aimee Byrd,
  Kate Shellnutt, Thomas Kidd. Report: `.christian-orchestrator/prune-dry-run-2026-10-30.md` (untracked).
  Tests: `tests/test_prune_sources.py`.

## Hand-curated content — do NOT bulk regenerate
The topic pages at `docs/topics/<slug>/index.html` are **hand-curated**. They are edited directly (often by AI assistants at Tom's request) and are **not** regenerated from a template by any script. **This changed:** the daily pipeline now DOES `git add docs/topics/`, because `build_recent_articles.py` refreshes the recent-articles block on topic pages each day. It only edits between the injection markers below, so hand-written editorial survives, but topic pages are no longer outside the pipeline's reach.

**Safe operations on topic pages:**
- Targeted edits to a specific slug (fix a typo, update an article card, tweak copy)
- Cross-cutting transformations that **preserve content** — e.g. the semantic-HTML upgrade that renamed `<div class="cc-*">` to `<header>`/`<main>`/`<section>`/`<article>`/`<footer>`/`<nav>` while keeping every class and every word of body copy
- Scripted changes that are idempotent and reviewed via diff before committing

**Unsafe without explicit confirmation from Tom:**
- Wiping and re-emitting topic pages from `topics_data.py` or any other source
- "Regenerating all topic pages" — the pages contain unique editorial content (editorial paragraphs, 5 key questions, 3-position debate card, synthesis, 10 curated articles with annotations) that is not stored anywhere else
- Bulk find/replace that changes wording rather than structure

If a request sounds like it implies bulk regeneration, stop and confirm scope before doing anything destructive.

### Curated-list quality gate — `scripts/check_topic_quality.py`
Blocks placeholder entries in the "Evangelical Conversation, Curated" lists: `href="#"`/missing URLs, "Article on…" titles,
template titles that paste the topic name in ("The Biblical Basis for On X", "Rethinking On X for a New Generation"), and
boilerplate annotations ("A pastoral reflection on how X connects…"). It runs in `daily_run.yml` **before** the commit
step and in `topic_quality.yml` on every push to `docs/topics/`. It is ratcheted against `scripts/topic_quality_baseline.json`.
A page may not get worse, and a page not in the baseline must stay clean.
Credit checks (Nov 12 2026): `outlet-mismatch` (a known outlet credited on another domain, offline), `author-mismatch`
and `title-mismatch` (against `data/topic_link_metadata.json`, page metadata cached by the opt-in
`--fetch-metadata`, which falls back to `article_history.json` bylines for unreadable pages). The gate reads only the
committed cache. The first full fetch found 48 flags on 23 pages; they are baselined and listed for review in
`.christian-orchestrator/integrity-fixes-report.md`. Tests: `tests/test_topic_credit_check.py`. After cleaning a page, run `python scripts/check_topic_quality.py --update-baseline`. Every new curated
entry needs a real, verified URL, the real author/outlet, and a summary specific to that piece. Never invent a URL or
byline.

### Biblical literacy survey visuals (2026-11-09)
`docs/topics/biblical-literacy/` carries three data pieces (reverence gap chart, "By the Numbers" quiz, survey tracker)
rendered by `scripts/build_biblical_literacy_viz.py` from `data/biblical-literacy/surveys.json` into the
`CC-BL-VIZ-GAP`, `CC-BL-VIZ-QUIZ` and `CC-BL-VIZ-TRACKER` marker blocks (styles in `CC-BL-VIZ-CSS` in the head). Run it
by hand after editing the data; the daily data watch (below) also reruns it after adding a `watch` row. It bumps "Last updated" and `dateModified` only when
the data hash changes, fails on any row without a URL or license status, and refuses to chart rows that are not
`reuse` / `permission-granted` (Barna and ABS are `ask-first`, cited as text). Add a `changelog` entry with each data
change. Spec: `.christian-orchestrator/biblical-literacy-page-visuals.md`. Tests: `tests/test_biblical_literacy_viz.py`.

### Topic data watch (2026-11-09)
`scripts/run_data_watch.py` (logic in `curator/data_watch.py`) is a daily workflow step after the pipeline and before
`build_recent_articles.py`, with `continue-on-error` and exit 0 on any error. It is deterministic (no Claude call) and
fails closed: anything it cannot verify is linked, not written as a number, and nothing it writes is ever charted.
- Input: today's scored pool (`output/articles.json`) plus digest rows from the last 3 days (`article_history.json`).
  Off-mission world news (`is_off_mission()`) is skipped. State lives in `docs/data_watch.json` (`seen`, `fresh`,
  `figures`, `last_run`), committed daily.
- Detection (`detect_signals()`): a named research publisher (`PUBLISHERS`: Lifeway, Pew, Gallup, Barna, ABS / State of
  the Bible, Ryan Burge / Graphs About Religion, YouVersion, Wycliffe, Publishers Weekly, ECPA, Circana, PRRI), a figure
  ("62%", "2 in 3"), or a strong data word (survey, poll, quiz, statistics). Weak words (study, report, data) need the
  scorer's `data` tag; "Bible study" never counts. Trend = `final_score` + 1.5 per extra outlet (dedup `also_from`, shared
  `topic_cluster`) + 1 when on the digest. Digest stories get the fetch budget first (`MAX_FETCH = 8`).
- Topic matching (`match_topic_slugs()`, max 3, only slugs with a page): `WATCH_TOPICS` keywords, `topic_classifier`,
  plural-tolerant title hits on every `topics_data` keyword, and `topic_matcher` curated keywords. `NARROW_TOPICS` keeps the
  `evangelicalism` catch-all to titles that say evangelical / SBC / NAE.
- Figures (`find_figures()`, `verify_figure()`): only for stories on the digest or with `final_score >= 6`. The story page
  is fetched once (a 403 or timeout is a `::warning` and "link only"; one retry next run). A figure is a whole sentence
  found verbatim on the fetched page, 40 to 320 characters, with a number, a topic keyword, a named population (adults,
  churchgoers, pastors...), no first person, no promo words, no dashes, not opening with a connective or pointing back
  ("that 42%"), tied to exactly one known publisher, and the story or sentence must pass `has_faith_hook()`. License
  status comes from `PUBLISHERS`: Pew, Lifeway, Gallup `reuse`; Barna, ABS, Burge `ask-first`; the rest `cite-only`.
- Writes, in order:
  1. Digest stories matched to a topic go to `fresh[slug]`; `build_recent_articles.py` merges them into that page's
     Fresh From the Digest block (any topic page, not only the `topic_matcher` list; `biblical-literacy` was added to it).
  2. Topics with a `data_file` in `WATCH_TOPICS` (today: biblical-literacy) get a row in the file's `watch` list plus a
     changelog line, then their builder reruns. The builder shows `watch` rows as a cited text table ("New figures from
     the data watch") and never charts them. If the builder fails, the data file and page are restored.
  3. Every other topic page gets a `<!-- CC-LATEST-FIGURES:START --> ... END -->` block (quoted sentence, publisher,
     source link, max 5, kept 365 days; Pew adds its disclaimer). It is inserted once before `AEO-RELATED-TOPICS:START`
     (after the synthesis, never inside the curated list) and refreshed in place. "Last updated" and the Article
     `dateModified` move only when the block's content changes.
- Job summary: "Topic data to review" lists every data story with source, signals, topics, trend and the action taken
  (Fresh link, figure verified, fetch failed, no verifiable figure, watching only, already cited). No email is sent.
- Promoting a `watch` row into a chart is a hand step: confirm question wording, sample, field dates and license, then add
  it to the data file's `studies` / `rows`.
- Add a topic to the watch: every topic page is already eligible for Fresh links and Latest Figures. Add a
  `WATCH_TOPICS[slug]` entry for extra `keywords` (story matching) or `sentence_keywords` (sentence relevance). For charts,
  create `data/<slug>/...json` and a builder in `scripts/` with `PAGE_PATH`, `main(argv) -> int` (accepting `--date`)
  and support for a `watch` list, then set `data_file` and `builder` on the entry. Add a publisher to `PUBLISHERS` with
  its license status before its figures can be quoted.
- Local dry run (writes nothing): `python scripts/run_data_watch.py --dry-run`. Tests: `tests/test_data_watch.py`.

### Idempotent injection markers
Cross-cutting scripts inject content-additive blocks using HTML-comment markers so re-runs replace the block in place instead of duplicating it. When extending any of these, update between the markers rather than editing around them:

- `<!-- CC-LATEST-FIGURES:START --> ... END -->`: "Latest Figures" block on topic pages, written by the data watch (above)
- `CC-TOPIC-ASSETS`, `CC-TOPIC-TOP` (with `CC-TOPIC-LATEST` inside), `CC-CHART:<id>`, `CC-CHART-SECTION:<id>`: see
  "Topic pages: top block, shared assets, click tracking, charts" below
- `<!-- AEO-RELATED-TOPICS:START --> ... END -->`: "Keep reading: related debates" block on each topic page (it read "Related Deep-Dive Topics" until Dec 18 2026; inserted by `scripts/add_related_topics.py`, positioned between the synthesis `</section>` and the curated article list)
- `<!-- AEO-TOPIC-BACKLINKS:START --> ... END -->` — "Featured in Deep-Dive Topics" block on voice pages (inserted by `scripts/update_voice_backlinks.py`, which is also invoked by `main.py` after `render_html` each day)
- `/* AEO-FAQPAGE-SCHEMA */` — marker comment inside the FAQ JSON-LD script block; `verify_aeo.py` strips this before parsing

All three scripts are safe to re-run standalone. The breadcrumb insert (`scripts/add_breadcrumbs.py`) uses a `.cc-breadcrumb` class presence check and a `"@type": "BreadcrumbList"` substring check for idempotency rather than markers.

## Topic pages: top block, shared assets, click tracking, charts (Nov 14 2026)
Plan: `.christian-orchestrator/topic-visuals-retention-report.md` (Parts 3 and 4). Foundation report with the exact
schemas: `.christian-orchestrator/team/A-foundation-report.md`.

- **Shared assets:** `docs/assets/topic.css` and `docs/assets/topic.js` (no framework), linked in every topic page's
  `<head>` between `<!-- CC-TOPIC-ASSETS:START/END -->` with a `?v=<content hash>`. After editing either file, rerun
  `scripts/build_topic_top.py` so the hash (and the browser cache) moves.
- **Click tracking:** `topic.js` sends the homepage's GA4 `article_click` event (`link_url`, `position`, `topic`,
  `article_source`) for every `a[data-pos]`. Existing blocks get `data-pos` at load: `.cc-article-entry` →
  `topic-curated`, `.cc-topic-voices` and `.cc-debate-thinkers` → `topic-voices`, `.cc-recent` → `topic-latest`,
  `.cc-debate-reads` → `topic-debate`, `.cc-related-topics` → `topic-related`, `.cc-latest-figures` → `topic-figures`.
  Blocks written by the builders carry it in HTML (`topic-jump`, `topic-glance`, `topic-start`, `topic-latest`,
  `topic-keynumber`, `topic-voices`, `topic-related`). Also `share` {`method`: native / copy_link / copy_summary /
  copy_stat / print, `item`} and `signup` {`method`, `source`}. `scripts/fetch_click_counts.py` is unchanged and
  already skips internal links. No tracking parameters are ever added to copied or shared links.
- **Section ids** (added once to existing tags, no copy changed): `definition`, `tldr`, `key-questions`, `debate`,
  `position-1`..`4`, `synthesis`, `reading` (curated list heading), `recent` (Recent Articles, written by
  `build_recent_articles.py`), plus `faq` / `by-the-numbers` where they exist. `topic.js` puts a "Copy link" button
  beside every heading whose section has an id.
- **Top block:** `scripts/build_topic_top.py` writes `<!-- CC-TOPIC-TOP:START/END -->` right after the TL;DR on all
  70 pages. Every page gets the "On this page" jump nav plus a Share button. A page with
  `data/topic_top/<slug>.json` also gets What changed, "Where evangelicals disagree" (with Share), related debates,
  Start here (picks must already be in the page's curated list), the Latest line and one key number (Copy with source).
  The signup box after the block is written by `site_skin.apply_chrome()` since Dec 13 2026 (see Signup placement),
  not by this builder. Schema and rules are in the script docstring;
  `--check` validates, `--slug` limits, `--dry-run` writes nothing. Names in `data/topic_top/flagged_names.json`
  are refused in the top block until Tom reviews them. Voices link only to existing, unretired, indexable pages.
  The builder is not in the daily workflow: rerun it after a data file changes or when a page gains a new section.
- **Latest line:** `<!-- CC-TOPIC-LATEST:START/END -->` inside the top block. `build_recent_articles.py` refreshes it
  daily from the same items as the Recent Articles block (`topic_items()`: `frontend/topic_matcher.py` keywords plus
  data-watch `fresh`). `faith-deconstruction` was added to the topic matcher.
- **Charts:** `data/topic_charts/<slug>/<chart-id>.json` (types `hbar`, `column` with optional reference line,
  `line`, `table`) plus an optional `section.json` that groups them; `scripts/build_topic_charts.py` renders
  accessible inline SVG (title, population line, source with publisher and year and a small christiancurator.com mark
  drawn on the image; `<title>`/`<desc>`; a data table) between `<!-- CC-CHART:<id>:START/END -->` and
  `<!-- CC-CHART-SECTION:<id>:START/END -->`. Every row cites a source with URL, study, year, `fetched` date and
  license `reuse` / `own-chart-cite` / `credit` (Barna and PRRI: drawn from published figures and credited clearly,
  Tom Nov 14 2026); `as_published` must match each value. biblical-literacy keeps its own builder.
- **Link previews (Nov 14 2026):** `scripts/build_topic_og.py` renders a 1200 x 630 card per topic (category,
  the question, the debate card's position names in green/brown/blue, `christiancurator.com`) to
  `docs/og/topics/<slug>-<hash>.png` and writes `og:title` (the `<title>` minus the site suffix), `og:description`,
  `og:image` (+ width, height, type, alt) and `twitter:card` `summary_large_image` (+ title, description, image,
  alt) between `<!-- CC-OG:START/END -->` in `<head>`, removing those tags elsewhere in the head. Card text and
  optional `og_description` overrides: `data/topic_og/cards.json` (no dashes; position count must match the page).
  The hash in the file name moves when the card text changes, so social caches refetch. Needs Pillow (not in
  `requirements.txt`; not in the daily workflow); fonts are in `data/fonts` (OFL). `--check` fails on stale tags or
  a missing image; `--site-image` redraws `docs/og-image.png`. Rerun it after editing a page's title, description or
  debate positions, and after any run of `scripts/apply_aeo_upgrades.py` (which resets og:title and descriptions).
  Tests: `tests/test_build_topic_og.py`.
  Each chart renders twice: a 640-unit SVG and a 360-unit phone SVG (`cc-chart-wide` / `cc-chart-narrow`, swapped
  below 560px in `topic.css`; column charts draw as horizontal bars on the phone image). A reference line is named in
  the legend, never on the plot. Table charts stack into one card per row below 560px (`data-label` on each cell).
- **Parallel timelines (concept visuals, Nov 14 2026):** `data/topic_timelines/<slug>.json` +
  `scripts/build_topic_timeline.py` render one lane per view across shared stations (wide SVG, phone SVG with
  lanes as columns, table version, common ground, "Where they differ", one sourced voice per view) between
  `<!-- CC-TIMELINE:<id>:START/END -->`, styles inline in the block (shared assets untouched). Every source needs a
  URL, `fetched` date and a quote found on the page; voices link only when linkable. `--check` fails on a stale
  page; `--png` writes the share image to `docs/og/charts/<slug>-<id>.png` (needs Chrome; 1200 wide and 630 to 675
  tall, a taller drawing is scaled down to fit so X does not crop it). First use: eschatology
  (`#timelines`, added to the jump nav in `build_topic_top.py`). Run `build_topic_top.py --slug <slug>` after it.
  Two more types in the same builder (`"type"` in the data file): `spectrum` (one axis with numbered dots
  and cards, or two axes with `axis_y` as a plot) and `matrix` (views across, questions down, optional
  yes / in part / no marks; each question becomes a block on phones). A view with `"outside": true` is drawn
  dashed and labelled "Shown for contrast". Several data files may target one page, each with its own id;
  the jump nav knows the ids `spectrum`, `matrix` and `translations`. Schema in the script docstring.
  Also `orgchart` (2 to 4 side-by-side org diagrams by level: solid authority arrows, dashed elect or consent
  arrows, dotted cooperation lines; church-governance `#governance-diagrams`) and `chronology` (3 to 8 dated
  cards alternating above and below one line; atonement `#atonement-models`). Baptism (`#baptism-matrix`) and
  predestination-free-will (`#five-points-matrix`) use `matrix`; all four ids are in the jump nav.
  A `tree` type (`scripts/topic_tree.py`) draws a family tree of movements on a year axis (church-history).
  `"also": [{"slug", "place"}]` repeats one visual on more pages (the covenant continuity matrix sits on
  covenant-theology and israel-and-prophecy); the share PNG is written once, from the primary slug. The jump
  nav also links `family-tree`, `continuity`, `views-of-hell` and `worship-spectrum`.
  Tests: `tests/test_build_topic_timeline.py`.
- **Definition box and FAQ** (with matching FAQPage schema): `data/topic_reference/<slug>.json` +
  `scripts/build_topic_reference.py`; run before `build_topic_top.py`. It owns that page's `AEO-FAQPAGE-SCHEMA` block,
  so rerun it after `apply_aeo_upgrades.py` touches the slug. Rebuild order after editing any topic data file or
  `topic.css` / `topic.js`: `build_topic_charts.py`, then `build_topic_reference.py`, then `build_topic_top.py`.
- **Tracking parameters:** `build_recent_articles.strip_tracking()` drops `utm_*` from every Recent Articles and
  Latest link (and `topic_items()`); `check_voices.py` matches links the same way.
- **Print:** `@media print` in `topic.css` turns a page with a top block into a one-page small-group handout
  (definition, TL;DR, positions at a glance, key questions, Start here with URLs, page address).
- **Glossary** (optional, same data file): a `glossary` key in `data/topic_reference/<slug>.json` renders
  `<!-- CC-GLOSSARY:START/END -->` (`id="glossary"`, a `<dl>` with `term-*` ids, its own small style block) plus a
  `DefinedTermSet` JSON-LD (`data-cc-marker="CC-GLOSSARY-SCHEMA"`). The jump nav links `#glossary` and
  `#key-documents` when a page has them.
- **TL;DR and meta description source:** `output/aeo_enrichment.json` (`tldr`, `meta_description` per slug), applied by
  `scripts/apply_aeo_upgrades.py`. Edit it together with the page (eschatology names all four millennial views since
  Dec 3 2026), then run `build_topic_top.py --slug <slug>` so the Share text follows the TL;DR.
- Tests: `tests/test_build_topic_top.py`, `tests/test_build_topic_charts.py`.

## Search quick wins: titles, related links, Latest addition (Dec 13 2026)
- **Search titles and descriptions.** `seo_title` and `seo_description` in `frontend/topics_data.py` are the source
  for a topic page's `<title>` (plus ` | Christian Curator`), meta description and Article JSON-LD `headline` /
  `description`. `scripts/sync_topic_head.py` (dry run by default, `--apply`, `--check`, `--slug`) writes them and
  refreshes the og and twitter tags through `build_topic_og.build_page()`; it changes nothing else, so use it
  instead of `apply_aeo_upgrades.py` for a title change. Limits: full title 60 characters, description 155. Set this
  pass: atonement, prayer, creation-care, and a shorter discipleship description. The `/voices/` index head is
  `VOICES_INDEX_TITLE` / `VOICES_INDEX_DESCRIPTION` in `curator/voice_generator.py`; `apply_voices_index_head()`
  writes the `<!-- CC-VOICES-HEAD:START/END -->` block on every render. Tests: `tests/test_search_titles.py`.
- **Related links by hand.** They live in `data/topic_related.json`, the file the Related topics generator reads
  (see "Related topics on each hub" below), so a plain `python scripts/add_related_topics.py` keeps them. `pinned`
  lists, per slug, hubs that always get a place in the block right after the three closest neighbours (still 6 links
  in all), each with a `why`; list a pair only when the pages share a real subject. Today: discipleship from
  complementarianism-egalitarianism and artificial-intelligence, prayer from artificial-intelligence and
  predestination-free-will, eschatology from heaven-hell-eternity. `voices_line` names the seven big hubs whose block
  ends with one line linking `/voices/`. The earlier `data/topic_related/extras.json` and the `--extras` flag are
  gone. Tests: `tests/test_related_extras.py`.
- **Latest addition follows the hub.** The visible hub date is labelled "Latest addition:" (it read "Last updated:"
  until Dec 13 2026; the `cc-last-updated` class is unchanged). Every builder that touches the line reads either
  label and writes the new one: `frontend/topic_updated.py`, `curator/data_watch.py`,
  `scripts/build_topic_reference.py`, `scripts/build_biblical_literacy_viz.py`, `scripts/apply_aeo_upgrades.py`.
  Older notes in this file that say "Last updated" on a topic page mean this line. A topic page's visible line and its
  Article `dateModified` (also the sitemap lastmod) are the later of the date already on the page and the newest
  piece in its Recent Articles block. It never moves back and never passes today. `build_recent_articles.py` calls
  `update_topic_dates()` on all 70 pages every day; `scripts/build_topic_updated.py` is the command line (`--check`).
  A bare "Updated April 2026" hero line is removed. `build_topic_reference.py` treats its `date_modified` as a
  floor, and the biblical-literacy tracker (which prints the page date) is redrawn when the date moves
  (`DATE_FOLLOWERS`). Tests: `tests/test_topic_updated.py`.

## Flagship AI page and retired topic slugs (Nov 14 2026)
- `/topics/artificial-intelligence/` replaced `/topics/ai-and-the-church/` (renamed in `topics_data.py`, so the
  count stays 70). Built from agent R's research (`.christian-orchestrator/team2/ai-research-report.md`); build
  report `.christian-orchestrator/team2/AI-build-report.md`. Four positions (`.cc-debate-grid.four-way`, side-d red),
  charts in `data/topic_charts/artificial-intelligence/` (including the `key-documents` timeline table), definition,
  FAQ and glossary in `data/topic_reference/`, top block in `data/topic_top/`, 40 curated pieces grouped by question.
  Every named person on the cards was checked in their own words; the quotes are in the top-block data `notes`.
- **Retired slugs:** `frontend/topics_redirects.json` (`{old: {"to": new, "name": ...}}`) and
  `frontend/topic_redirects.py`. `scripts/retire_topic_slug.py` (dry run by default, `--apply`, idempotent) rewrites
  every internal link and nav label site-wide and writes the old URL as a redirect stub (meta refresh + canonical to
  the new page, robots noindex, follow; the voice-merge pattern). Scripts that walk `docs/topics/` skip retired
  slugs via `live_topic_dirs()` / `retired_topic_slugs()` (sitemap, hub, quality gate, AEO checks, topic builders,
  data watch); `build_recent_articles.load_data_watch_fresh()` files old-slug Fresh stories under the new slug.
- **Matcher:** `frontend/topic_matcher.py` has an `artificial-intelligence` entry; Technology no longer carries
  "ai" / "artificial intelligence". Keywords of 3 characters or fewer match whole words only (`keyword_in()`), so
  "ai" no longer matches "said" or "faith" (this also tightened `crt`).
- Tests: `tests/test_ai_topic_page.py`.

## Internal links for topic hubs (Dec 13 2026)
Search Console had indexed 38 of 76 core and topic URLs. `frontend/hub_links.py` gives every hub more plain links.
- **Homepage All topics list:** `all_topics_html()` renders every live hub, grouped by the six `/topics/` categories,
  between `<!-- CC-ALL-TOPICS:START/END -->` at the end of `<main>` (styles inline in the block, `data-pos`
  `home-all-topics`). `render_html()` passes it to `frontend/template.html` as `all_topics_block`, so the daily run
  keeps it; `scripts/apply_home_topics.py` (dry run by default, `--apply`, `--check`) refreshes `docs/index.html`
  without a pipeline run. `inject_featured_deep_dives.py` places its block right above the list. The shared footer on
  other pages is unchanged (six guides plus All topics, Daily Digest and Past editions).
- **Related topics on each hub:** `scripts/add_related_topics.py` (writes by default; `--dry-run`, `--check`) puts 6
  links in the `AEO-RELATED-TOPICS` block. `related_map()` takes them from `data/topic_related.json`, an editorial
  list of each hub's neighbours, closest first, read both ways: the page's 3 closest, then the neighbours that most
  need links (hubs in `data/topic_link_priority.json`, the ones Google has not indexed, then the hub with the fewest
  inbound links). Hand-picked `pinned` pairs in the same file take a place right after the 3 closest, and the hubs
  under `voices_line` get a closing line linking `/voices/`. Deterministic. Since Dec 18 2026 the block is headed
  "Keep reading: related debates" and each link shows the hub's name with its `hook` question from
  `topics_data.py` under it (`link_html()`; styles travel inside the block as `BLOCK_CSS`); links and order are
  unchanged. The script prints the link total and the inbound count per unindexed hub. It is not
  in the daily workflow (nothing else rewrites the block); rerun it after editing either data file or adding a topic,
  and remove a slug from the priority file once Google indexes it.
- `/topics/` and the sitemaps already listed all 70 live hubs; `ai-and-the-church` is the one redirect stub and is
  listed nowhere. Tests: `tests/test_hub_links.py`.

## Site skin: every page matches the homepage (Dec 3 2026)
The homepage (`frontend/template.html`) carries the approved design inline. Every other page keeps its own inline
styles and loads `docs/assets/site.css` last in `<head>` (between `<!-- CC-SITE-SKIN:START/END -->`, with a `?v=`
content hash). That one file restyles the header, the italic masthead tagline, the ruled nav, section labels (black
tape, 17px, the homepage size), headline lists and the footer, in the cream paper palette.

- `frontend/site_skin.py` `apply_chrome(html)` is idempotent and chrome only: skin link, masthead tagline
  (`TAGLINE` = "Christian debates from every side"), the shared footer (`footer_html()`: About, Daily Digest, Voices,
  Past editions (href `/archive/`), Subscribe, the homepage's footer topic guides, the supporting line), `/#subscribe` to `/#cc-email-box`,
  the top-bar back link ("Today"), and the header nav (added where missing, moved out of the top bar where an old
  backfill nested it). It skips the homepage, redirect stubs and the email draft. Breadcrumbs keep "Home".
- Every generator calls it before writing: `render_archive_page()`, `render_digest_page()`,
  `render_archive_index()`, `voice_generator.render_bio_page()` / `render_voices_index()`,
  `voice_pilot.render_pilot_page()`, `build_voice_hubs.render_hub()`, `build_topics_index.render_page()`.
- `scripts/apply_site_skin.py` (dry run by default, `--apply`, `--check`) sweeps `docs/`. Run it after editing
  `site.css` (the hash moves) or the footer, and after adding a hand-written page. `tests/test_site_refresh.py`
  fails when a committed page is stale. Topic pages keep `topic.css`; `site.css` is separate, so no topic builder
  needs a rerun.
- Tape labels on older pages are mapped by class in `site.css` (`.cc-day-label`, `.cc-vp-label`,
  `.cc-debate-label`, ...). New markup should use `class="cc-tape"` (`alt` tilts it the other way).

### Signup placement (Dec 12 2026)
Every signup form posts to the same Cloudflare Worker (`https://orange-bird-0b93.tdaly678.workers.dev/`) with the
same reCAPTCHA v3 key, honeypot and JSON body (`email`, `token`, `honeypot`; forms off the homepage also send
`source`, which the Worker ignores and GA4 `signup` records). reCAPTCHA loads on first focus or on submit.
- Homepage (`frontend/template.html`): a signup band, `.cc-signup-top` (`id="cc-email-box-top"`, form
  `cc-signup-form-top`, GA4 source `home-top`), sits right after the lead and Daily Pulse on every screen size
  (it was phone only, as `.cc-signup-mobile`, until this date). The dark module `#cc-email-box` stays at the end
  of the sections; the header button and the footer Subscribe link still point at it. One script wires both forms.
- Edition pages (`/archive/YYYY-MM-DD/`), voice pages and hubs (`/voices/<slug>/`) and topic pages
  (`/topics/<slug>/`): `site_skin.apply_chrome()` writes one block at the end of `<main>` between
  `<!-- CC-INLINE-SIGNUP:START/END -->` (`inline_signup_html()`; hidden `source` = `edition:<day>`, `voice:<slug>`
  or `topic:<slug>`, read from the canonical link). Styles are in `site.css`; the wiring is
  `docs/assets/signup.js`, linked with a `?v=` content hash. Index pages, About, the digest page and 404 get none.
  After editing `signup.js`, `site.css` or the block, run `python scripts/apply_site_skin.py --apply`.
  Tests: `tests/test_inline_signup.py`, `tests/test_homepage_layout.py`.
- Topic and Voices boxes (Dec 13 2026): `site_skin.signup_copy(source)` picks the heading. A topic page says
  "Get the Daily Digest. The best Christian writing, including on <topic>." (`TOPIC_HEADING`; reworded in PR 16
  review so no box promises a topic-only email; `topic_phrase()`: the `topics_data.py` name in lower case with
  `PROPER_WORDS` kept, or the `TOPIC_PHRASES` override for a name that reads badly mid-sentence); the Voices index
  and the eight category hubs (`VOICE_HUB_SLUGS`) end "including from these voices."; both carry the sub line
  `SIGNUP_LINE_SAME` ("Every reader gets the same edition."); a writer's own page says "Get the best
  Christian writing in your inbox" and does not name the writer, because every reader gets the same email. Edition
  pages keep "Get the Daily Digest". `apply_chrome()` also writes a compact box between
  `<!-- CC-TOP-SIGNUP:START/END -->` (`top_signup_html()`; styles inline in the block, so `site.css` does not move):
  right after `CC-TOPIC-TOP:END` on every topic page (hidden `source` = `topic-top:<slug>`) and after the intro
  line of the Voices index (`voices-top`, the only box on that page). Both boxes use `form.cc-inline-signup-form`
  and a page carries the `signup.js` tag once. `build_topic_top.py` no longer writes its own signup line
  (`cc-tt-signup`; a `signup` key in a data file is ignored), so no page has two forms in a row. The Worker reads
  only `email`, `token` and `honeypot`. Tests: `tests/test_topic_signup_box.py`.
- Compact box placement and the /topics/ index (Dec 18 2026): the compact box stays right after `CC-TOPIC-TOP:END`
  only on a hub with the richer top block (`has_rich_top()`: the block carries What changed, positions, related
  debates, Start here or a key number, so a page with a `data/topic_top/<slug>.json` file). On every other hub the
  top block is only the jump links, so `_after_overview()` puts the box after the debate overview: past the
  `cc-editorial` section and the key questions (nested in it or the next section; the matching `</section>` is
  counted), right before `id="debate"`. A page without one editorial section after the top block, with an unclosed
  section, or with the debate above the overview keeps the box after the top block. The hidden source is still
  `topic-top:<slug>`, so the GA4 series is unbroken. On anxiety-and-fear the debate sits below the reading list, so
  the box follows the key questions there. The `/topics/` index ends with the end-of-page block
  (`signup_source()` returns `topics-index`; heading "Get the Daily Digest") and carries a "Start with these" row
  of five hubs with their `hook` questions between the category jump links and the categories (`START_SLUGS` and
  `build_start_html()` in `scripts/build_topics_index.py`, `data-pos="topics-hub-start"`, hidden while the filter
  box holds a word). Tests: `tests/test_topic_signup_box.py`, `tests/test_inline_signup.py`,
  `tests/test_topics_hub.py`.

### Header style: one block, three files (Dec 5 2026)
The header design (green band across the top of the page, larger wordmark, tagline between two short green rules,
nav strip under a thin and a heavy rule with uppercase links, separators and a 3px bar for hover and the current
page, small caps dateline and top-bar labels) is one CSS block between `/* CC-HEADER-STYLE:START */` and `END */`.
It lives in `docs/assets/site.css` and is copied into `frontend/template.html` and `docs/index.html` (the homepage
does not load site.css) right before the `CC-A11Y` block. Every selector starts at `.cc-header`, so it beats each
page's own header rules and the A11Y block without changing either. Header markup did not change. To edit: change
the block in `site.css`, then run `python scripts/sync_header_style.py --apply` and
`python scripts/apply_site_skin.py --apply`. Inner pages request Lora only up to 600, so the wordmark stays at 600.
Tests: `tests/test_header_style.py`.

### One page per day: the Pulse lives on the edition page (Dec 3 2026)
`/archive/YYYY-MM-DD/` is the day's single edition page. `/daily/YYYY-MM-DD/`, the old Pulse permalink, only redirects.
- `frontend/pulse_block.py` `render_pulse_block()` builds the block between `<!-- CC-DAILY-PULSE:START/END -->`:
  `id="daily-pulse"`, a "The Daily Pulse" tape label, every paragraph, then the related days and topic guides the old
  Pulse page showed. Its styles are inline in the block. `render_archive_page(..., daily_summary=, matched_topics=)`
  prints it first inside `data-pagefind-body`, above `#top-stories`; `render_html()` passes the same `daily_summary`
  the homepage and email use. No Pulse (or only the email's `fallback` line) means no block. The jump line gets a
  Daily Pulse link (`render_sections(..., pulse=True)`).
- `render_daily_page()` writes `daily_redirect_stub()`: meta refresh to `/archive/<day>/#daily-pulse`, canonical to
  `/archive/<day>/`, robots noindex, follow, and a visible "This edition has moved" link. A day with no Pulse
  (`pulse=False`; only 2026-11-29 among the old pages) lands on `/archive/<day>/` with no anchor. It also keeps
  `docs/daily/index.html` (`daily_index_stub()`), which sends the bare `/daily/` address to `/archive/`. The site is GitHub Pages
  (no `_redirects`, no Cloudflare Pages), so the stub is the redirect. `frontend/daily_template.html` is retired
  and unused.
- Links: homepage "Read the full Pulse", the email's "Read today's Pulse on the site" and the Pulse prompt's links
  to earlier days all go to `/archive/<day>/#daily-pulse`; `retarget_pulse_links()` rewrites an old
  `christiancurator.com/daily/<day>/` link inside Pulse text. Never write a new `/daily/` link.
- "Does this day have a Pulse?" is `frontend.edition_has_pulse(day)` (the marker on the edition page), not a file
  under `docs/daily/`. The Past editions index marks those rows (`cc-day-pulse`). `extract_pulse()` reads the text
  back (used by `scripts/replay_lead_block.py`).
- Backfill: `scripts/merge_pulse_into_editions.py` (dry run by default, `--apply`, idempotent) moved the 162
  published Pulses: 160 into existing edition pages, 2026-03-21 into a new Pulse-only edition page, and 2026-11-29
  nowhere (see next line). It refuses to write when anything outside the block would change.
- Dashes: `pulse_block.pulse_without_dashes()` runs on every paragraph `render_pulse_block()` prints. It is quotation
  aware: a dash inside quotation marks (curly or straight) is a writer's own words and stays exactly as written; tags
  are set aside, so link addresses are untouched. Outside quotes each dash becomes what the sentence needs: a pair
  around an aside becomes parentheses (two commas for a short aside), a dash before a full clause becomes a period
  with a capital (never a comma splice), a dash before an explanation or list becomes a colon, a trailing phrase gets
  a comma, a number range gets a hyphen. Pulses written before the dash ban were rebuilt from the text as first
  published (`git show b8a505457:docs/daily/<day>/index.html`) by `scripts/fix_edition_pages.py` (246 paragraphs on
  128 edition pages; none of them had a dash inside quotation marks); the words are unchanged. `OVERRIDES` in that
  script holds hand corrections by day.
- Title and description (`frontend/edition_head.py` `apply_edition_head()`, called by `render_archive_page()` and
  `merge_pulse_into_editions.pulse_only_page()` on the finished page; the template's own head tags are placeholders).
  Pulse day: `Daily Pulse, <Month D, YYYY>: <topic> | Christian Curator`, description = the Pulse's first complete
  sentence (`pulse_description()`, about 155 characters, "..." only when cut). The topic is `pulse_topic()`: 2 to 6
  words, no AI call, read from the question the Pulse opens with ("What Grace Is"), else an opening clause that names
  the subject, else "On <subject>", else the related-day themes and topic guides on the page that the Pulse mentions
  most; never a cut-off phrase, and "" (date only) when nothing clean is left. Board only day:
  `<Month D, YYYY>: <lead headline> | Christian Curator` and a description naming the lead and the next one or two
  headlines; a roundup or deals post sitting first (`is_roundup()`) is passed over. og and twitter tags repeat both.
  "Daily Digest" never appears in an edition page's head (it is the email and `/digest/`). No two edition pages share
  a title or description. Backfill and check: `scripts/fix_edition_pages.py` (dry run by default, `--apply`,
  `--check`, `--samples N`; idempotent; only the head tags and Pulse paragraphs change).
- String bug: on Apr 15, May 2 and Nov 29 2026 Claude returned `paragraphs` as one string and the page and email
  printed one letter per paragraph. `daily_summary.as_paragraphs()` now coerces it. The first two were rejoined in
  the backfill; Nov 29 kept only one copy of each letter, so that day is board only.
- Tests: `tests/test_merged_editions.py`.

### Archive sections and the homepage More links
The homepage shows five headlines per section; each More link lands on that section of the day's archive page:
`/archive/YYYY-MM-DD/#church-theology`, `#commentary-debate`, `#news`, `#worth-your-time` (also `#watch-listen`,
`#top-stories`, `#yesterday`). `frontend/archive_sections.py` holds the ids (`BOARD_ANCHORS`), builds the sections
from the homepage layout (the full board columns, under the publisher's headline) and renders the
`<!-- CC-ARCHIVE-SECTIONS:START/END -->` block; `render_archive_page(..., layout=layout)` prints it. The ids are
repeated in `frontend/template.html` (`more_anchor`); a test keeps them equal. `scripts/backfill_archive_sections.py`
rebuilt the Dec 3 2026 page from `article_history.json` row order (dry run by default; it stops when the order
cannot be confirmed) and, with `--day-nav`, repairs the previous / next links on every archive page
(`archive_day_nav()`; until Dec 3 2026 the next-day patch looked for a `cc-archive-nav` block the template no longer
wrote, so no page had a next link).

## Navigation Structure: canonical 4-link nav

Every site page has **exactly four** top-level items in its `<nav class="cc-nav">`, in this order:

1. **Today** — `<a href="/">Today</a>` (the label was "Home" until Dec 2 2026; the link target is still `/`)
2. **Topics** — a plain link to the `/topics/` hub, desktop and mobile (Tom, Nov 20 2026: no dropdown, no featured topics)
3. **Voices**: `<a href="/voices/">Voices</a>`
4. **About**: `<a href="/about/">About</a>`

There is no dropdown in the top nav (Tom, Dec 3 2026: the Resources dropdown, which held About, Voices and Archive, was removed). Archive, labelled "Past editions" since Dec 3 2026, is reached from the shared footer (`footer_html()` in `frontend/site_skin.py`), never the top nav. `site_skin.flatten_nav()` turns an old Resources dropdown into the two plain links (it runs inside `apply_chrome()`), and the `.cc-nav-dropdown` CSS left in page styles is unused.

No "Daily Digest" link in the top nav — users reach the digest via the Today link (the homepage is today's digest) or the "Get the Daily Digest" subscribe button. The footer nav does still include a Daily Digest link; that's intentional.

CSS class: `.cc-nav`. The canonical HTML pattern lives in `frontend/archive_template.html` — use this when creating new standalone pages. The Topics link (`<a class="cc-nav-topics" href="/topics/">Topics</a>`) is bracketed by `<!-- CC-TOPICS-DROPDOWN:START -->` / `<!-- CC-TOPICS-DROPDOWN:END -->` markers (old name, kept) in every template and page; `scripts/add_topics_nav.py` rewrites it in place. Topic links on the `/topics/` hub send the GA4 `article_click` event with `position` = `topics-hub`, `topic`, `topic_category` and `hub_filter` (`scripts/build_topics_index.py`).

### Guardrail — `scripts/check_nav_consistency.py`

Run after any change that touches the nav or when adding new standalone pages:

```
python scripts/check_nav_consistency.py                   # full site
python scripts/check_nav_consistency.py --only-standalone # just hand-written pages
```

Exits non-zero if any page's `cc-nav` block is missing the Today, Topics, Voices or About link, or still carries the Resources dropdown. This catches drift like the April 2026 About-page launch (published without the Topics dropdown because it was hand-written rather than rendered from a Jinja template).

> The full-site check passes on every page since the Dec 3 2026 site refresh (the spring 2026 archive pages that used to fail were repaired by `apply_chrome()`). `scripts/backfill_nav.py` and `scripts/backfill_voice_nav.py` follow the same rules as the check; before Dec 3 2026 they still looked for a Topics dropdown button and would have rewritten every page.

## Topic Cards — hook vs. summary
Each topic in `topics_data.py` has two description fields:
- **`hook`** — punchy debate question ("Is hell eternal torment or annihilation?"). Used on **individual topic pages** for SEO/AEO.
- **`summary`** — plain description ("Evangelical views on the afterlife, eternal punishment..."). Used on **homepage cards, digest cards, and email cards** — does not imply today's articles directly answer the question.

Templates use `{{ topic.summary or topic.hook }}`. The `compute_featured_topics()` function in `topic_classifier.py` must include `"summary": topic.get("summary", topic["hook"])` in its output dict.

## Topic Classifier — How It Works
`curator/topic_classifier.py` maps each article to 0–2 topic slugs:

1. **HTML/URL stripping** — removes `<tags>` and `https://...` URLs before matching (prevents CDN image URLs from triggering false keyword matches)
2. **Scoring** — title keyword hits × 3 + body keyword hits
3. **Threshold: score ≥ 2** — requires either 1 title hit OR 2+ body hits (single-keyword noise eliminated)
4. `compute_featured_topics()` — aggregates article counts per topic, returns top 3 for homepage/digest

Keywords removed from topics in April 2026 for being too generic: `media`, `tech` (technology), `race`, `justice` (racial-reconciliation), `justice` (biblical-justice), `fear` (anxiety), `work`, `labor` (vocation), `silence` (spiritual-disciplines + contemplative-prayer), `pain` (suffering), bare `sovereignty` (predestination).

## Daily Digest — Yesterday Section (Added April 6 2026)
The digest page shows "Yesterday's top reads" below today's headlines. `save_yesterday()` in `output/__init__.py` saves the top 10 scored articles daily to `docs/yesterday.json`. `render_digest_page()` in `frontend/__init__.py` accepts `yesterday_articles` and sorts to top 10 before passing to the template. The browse grid ("Explore all topics") was removed from the digest page — it lives on the homepage only.

## Email Design (Updated October 2026)
Daily email via Brevo API, built in `curator/email_sender.py` after `render_html()` (which assigns `debate_topics`).
Structure mirrors homepage v2 (same `layout` dict):
1. Date line + "Forwarded to you? Subscribe Free" banner
2. Masthead + tagline: *"Christian debates from every side"* (the site masthead tagline; in the email since Dec 3 2026) and the supporting line *"The range of views, fairly told. Curated every day."*
3. **The Lead**: lead + 3 subleads
4. **The Daily Pulse**: `daily_summary["paragraphs_html"]` plus a link to the day's edition page, `/archive/YYYY-MM-DD/#daily-pulse`; omitted when the summary is missing or empty
5. **Board**: Church & Theology, Commentary & Debate, News, 3 headlines each
6. **The Debate** (when pairs exist), **Worth Your Time**, **Watch and Listen** (when it has picks)
7. CTA to the homepage, then the **Go Deeper** spotlight topic (rotation logged in `docs/spotlight_topic_log.json`, no repeats for 70 days)
8. Forward nudge + footer

Site links and UTM (Dec 13 2026): every christiancurator.com link in the email carries
`utm_source=cc_email&utm_medium=email&utm_campaign=daily` (`EMAIL_UTM`; the campaign was `daily_<date>` before), plus
`utm_content=<section>` where a section set one. `add_email_utm()` is the final pass over the finished HTML in
`build_email_html()`: it tags any site link a section missed, keeps an existing query and `#fragment`, never tags
twice, and leaves publisher links, `mailto:` links and Brevo merge tags (`{{ unsubscribe }}`) alone. Tests:
`tests/test_email_utm.py`.

Every headline links **directly to the article URL**. (Homepage anchors `/#a<hash>` were dropped in October 2026 because
the next day's re-render removes them; if an article has no URL the link falls back to `/archive/YYYY-MM-DD/`.)
Subject line (Tom, 2026-11-09): follows the Daily Pulse, never the lead headline. `build_subject(daily_summary)` tries,
in order: the Pulse's own `subject` (Claude returns it with the paragraphs), the Pulse's first sentence shortened by whole
clauses with fillers ("today", "this week", "actually") and then the "writers are arguing about" lead-in dropped
(`subject_candidates()`), "Today's conversation: {first theme}", and with no Pulse "Christian Curator · November 9, 2026".
Each line must pass `_subject_ok()`: 25 to 80 characters, never cut with an ellipsis, no emoji/promo (`hard_reject`), no
`!` or dashes, no scandal or crime word (`headline_voice.SCANDAL_RE` plus `_SUBJECT_AVOID_RE`). The preheader is the next
non-scandal Pulse sentence, else `Leading: {lead} | {sublead}` when there is no Pulse. Tests: `tests/test_email_sender.py`.
One-day editor's note: `_render_editor_note()` shows "A note" under the masthead only when `edition_date()` (America/New_York)
equals `EDITOR_NOTE_DATE` (2026-11-11); that day the preheader is the note's first sentence and Go Deeper is skipped if it
would feature `EDITOR_NOTE_TOPIC`. Inert on every other date; safe to remove afterward.

## Topic Pages — Structure (70 topics as of September 2026)

All topic pages have this structure:
1. **Head** — `title: "On [Topic] — Christian Curator"`, meta description ≤160 chars, OG/Twitter tags, Schema.org JSON-LD
2. **Header nav** — back link + site name
3. **Hero** — series label (category), h1 title, deck (italic), meta line
4. **Editorial** — 2 paragraphs framing the conversation
5. **Key Questions** — `.cc-key-questions` box, 5 questions (SEO + AEO)
6. **The Evangelical Debate** — `.cc-controversy` section with `.cc-debate-grid.three-way` containing 3 `.cc-debate-side` cards (side-a/b/c), each with position label, name, thinkers, argument, and key reads
7. **What the Conversation Adds Up To** — `.cc-synthesis` section, 2 paragraphs
8. **The Evangelical Conversation, Curated** — 10 articles, ≥6 unique sources, 3–4 sentence annotations each
9. **Topics nav strip** — all topics in 4 categories
10. **Footer** — Explore all topics | Archive

### CSS Classes (key)
- `.cc-controversy` — debate section wrapper
- `.cc-controversy-label` — red uppercase label "The Evangelical Debate"
- `.cc-debate-grid.three-way` — 3-column grid
- `.cc-debate-side.side-a/b/c` — colored top border (green/brown/blue)
- `.cc-key-questions` — green left-border box
- `.cc-synthesis` — synthesis section
- `.cc-article-entry` — numbered article with annotation

## The 70 Topic Pages

Generated from `frontend/topics_data.py` on 2026-09-25. Page titles are the live `<title>` values (minus the ` — Christian Curator` suffix). The seven `On On` double prefixes and six `| Christian Curator` suffixes were fixed on 2026-10-25; On 2026-10-26 five topics (apologetics, biblical-inerrancy, biblical-literacy, discipleship, faith-deconstruction) moved to search-intent titles; their canonical `seo_title`/`seo_description` live in `topics_data.py` and `scripts/apply_aeo_upgrades.py` honours them.

### Core Theology (17)

| Slug | Page title |
|------|------------|
| apologetics | What Is Christian Apologetics? |
| atonement | Atonement Theories: Why Did Jesus Die? |
| baptism | On Baptism |
| biblical-inerrancy | What Is Biblical Inerrancy? |
| christology | On Christology |
| covenant-theology | On Covenant Theology |
| creation-evolution | On Creation & Science |
| eschatology | On Eschatology & the End Times |
| gender-and-biblical-anthropology | On Gender & Biblical Anthropology |
| heaven-hell-eternity | On Heaven, Hell & Eternity |
| holy-spirit-spiritual-gifts | On the Holy Spirit & Spiritual Gifts |
| israel-and-prophecy | On Israel & Prophecy |
| justification-by-faith | On Justification by Faith |
| lords-supper | On the Lord's Supper |
| predestination-free-will | On Predestination & Free Will |
| suffering-and-providence | On Suffering & Providence |
| the-trinity | On the Trinity |

### Church Life (14)

| Slug | Page title |
|------|------------|
| church-accountability | On Pastoral Accountability |
| church-discipline | On Church Discipline |
| church-governance | On Church Governance |
| church-history | On Church History |
| church-planting | On Church Planting |
| complementarianism-egalitarianism | On Men, Women & the Church |
| local-church | On the Local Church |
| membership | On Church Membership |
| missions-and-evangelism | On Missions & Evangelism |
| pastoral-ministry | On The Pastor's Role |
| preaching | On Preaching |
| small-groups | On Small Groups |
| spiritual-abuse | On Spiritual Abuse |
| worship-and-liturgy | On Worship & Liturgy |

### Spiritual Formation (17)

| Slug | Page title |
|------|------------|
| anxiety-and-fear | On Anxiety & Fear |
| biblical-literacy | Biblical Literacy: How to Read the Bible |
| christian-friendship | On Christian Friendship |
| contemplative-prayer | On Contemplative Prayer |
| death-and-dying | On Death & Dying |
| discipleship | Discipleship: How to Make Disciples |
| faith-deconstruction | What Is Faith Deconstruction? |
| fasting | On Fasting |
| forgiveness | On Forgiveness |
| grief-and-lament | On Grief & Lament |
| mental-health | On Mental Health & the Church |
| pornography | On Pornography & Sexual Purity |
| prayer | Prayer: How to Pray and Why It Matters |
| sanctification | On Sanctification |
| singleness | On Singleness |
| spiritual-disciplines | On the Spiritual Disciplines |
| spiritual-warfare | On Spiritual Warfare |

### Culture & Society (22)

| Slug | Page title |
|------|------------|
| abortion | On Abortion & the Pro-Life Movement |
| addiction-and-recovery | On Addiction & Recovery |
| artificial-intelligence | Christianity and AI: How Evangelicals Think About AI (replaced ai-and-the-church, Nov 14 2026) |
| biblical-justice | On Biblical Justice & the Social Gospel |
| biblical-sexuality | On Biblical Sexuality |
| christian-education | On Christian Education |
| christian-ethics | On Christian Ethics |
| christian-masculinity | On Christian Masculinity |
| christian-nationalism | On Christian Nationalism |
| christian-parenting | On Raising Children in the Faith |
| creation-care | What Is Creation Care? Christian Views |
| evangelicalism | On Evangelicalism |
| marriage-and-family | On Marriage & Family |
| politics-and-the-church | On the Church & Political Life |
| progressive-christianity | On Progressive Christianity |
| prosperity-gospel | On the Prosperity Gospel |
| racial-reconciliation | On Racial Reconciliation |
| religious-liberty | On Religious Liberty |
| stewardship-and-generosity | On Stewardship & Generosity |
| technology | On Technology & the Christian Life |
| technology-and-discipleship | On Technology & Discipleship |
| vocation-and-work | On Vocation & Work |


## SEO Fixes Applied (April 2026)
- Removed `/topics/` index page from sitemap.xml (was a soft 404 signal)
- Unified meta description and og:description across `frontend/template.html`
- Removed "debate" language from topic page meta descriptions (22 pages patched)
- All topic page meta descriptions kept ≤160 characters

## Article Source Pool
Standard evangelical publishers used for curated article lists:
- The Gospel Coalition (thegospelcoalition.org)
- Desiring God (desiringgod.org)
- Crossway (crossway.org)
- Ligonier (ligonier.org)
- 9Marks (9marks.org)
- Christianity Today (christianitytoday.com)
- Tabletalk / Ligonier
- ERLC (erlc.com)
- Mere Orthodoxy (mereorthodoxy.com)
- First Things (firstthings.com)
- Acts 29 (acts29.com)
- CCEF (ccef.org)
- BioLogos (biologos.org)

## Design Tokens
- Primary green: `#2C4A2E`
- Debate red: `#8B1A1A`
- Side-b brown: `#8B4513`
- Side-c blue: `#4A4A8B`
- Background: `#faf9f7`
- Body text: `#1a1a1a`
- Fonts: Lora (serif, headings), Source Sans 3 (sans, body)
