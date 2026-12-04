"""
sources.py — seed list of Christian RSS feeds.

Add or remove sources here. Each entry is a dict with:
  - name:     human-readable source name
  - url:      RSS feed URL
  - category: broad topic tag (e.g. "theology", "culture", "missions")

Optional keys:
  - source_type:     "christian" (default) or "world_news"
  - independent:     True for individual writers (floor + frequency boost)
  - creates_voices:  False to stop bylines from spawning /voices/ pages
  - role:            "primary" (default) or "discovery". Discovery items are
                     fetched and health-logged but never ranked onto the
                     homepage, digest, or email (aggregators and roundups).
  - discovery_title_pattern: regex; matching titles from an otherwise
                     primary source are treated as discovery (e.g. link roundups)
  - harvest_links / discovery_harvest_pattern: discovery items from this
                     source (all, or titles matching the regex) have their
                     outbound links queued in docs/discovery_queue.json and
                     scored as ordinary candidates (fetcher/discovery.py)
  - role "media":    video and podcast feeds (see MEDIA SOURCES at the end of
                     SOURCES). Fetched and health-logged, never scored or
                     ranked; they only feed the Watch and Listen lane
                     (curator/lanes.py select_watch_and_listen). Media sources
                     also set media_format: "video" or "podcast". YouTube
                     Shorts are dropped at fetch time.
  - apple_podcast_id: for podcast feeds whose items have no episode page (no
                     link, or every item links the show homepage). The fetcher
                     maps each episode guid to its Apple Podcasts episode URL.

Feed health is logged every run to docs/feed_health.json (see
fetcher/rss_fetcher.py). Check it before adding or pruning sources.
"""

SOURCES = [
    {
        "name": "The Gospel Coalition",
        "url": "https://www.thegospelcoalition.org/feed/",
        "category": "theology",
    },
    {
        "name": "Christianity Today",
        "url": "https://www.christianitytoday.com/feed",
        "category": "culture",
        # The feed creator (and Yoast's JSON-LD author) is the editing account
        # (point_editor), not the writer. page_byline() reads the visible
        # byline (ga4ArticleContext.byline) from each article page.
        "byline_from_page": True,
    },
    {
        "name": "Desiring God",
        "url": "https://feed.desiringgod.org/articles-by-desiring-god.rss",
        "category": "theology",
    },
    {
        "name": "World Magazine",
        "url": "https://wng.org/feeds/rss/topics.rss",
        "category": "news",
        # The feed creator is a posting account (Keegan Martin on every podcast
        # episode, Arla Eicher on roundups). Bylines come from the page;
        # podcast episodes are media items, never bylines.
        "byline_from_page": True,
        # When the page cannot be read (the GitHub runner is refused on most
        # mornings), the feed author is kept unless it is one of these: the
        # editors who post other writers' pieces. In the archive every wrong
        # feed credit but one (Dec 3 and 4 2026 sweeps, 662 pieces) was one of
        # these names. They may write too; a later page read restores those.
        "posting_accounts": [
            "Keegan Martin", "Arla Eicher", "Travis Kircher", "Stephen Kloosterman",
            "Daniel Devine", "Dan Perkins", "Bekah McCallum", "Bekah Bernhardt",
        ],
        # WORLD now publishes Elizabeth Black; older feed items and some
        # pages still say Elizabeth Russell. Applied after the page or feed
        # author is chosen, so stored bylines use the current name.
        "byline_aliases": {
            "Elizabeth Russell": "Elizabeth Black",
        },
        "media_url_pattern": r"wng\.org/podcasts/",
        "media_format": "podcast",
    },
    {
        "name": "Relevant Magazine",
        "url": "https://relevantmagazine.com/feed/",
        "category": "culture",
    },

    # ── Religion newsrooms (added 2026-10-30, all verified live that day) ──
    # Replace the retired AP / NYT / WaPo / BBC religion feeds.
    {
        "name": "Religion News Service",
        "url": "https://religionnews.com/feed/",
        "category": "news",
        "creates_voices": False,  # wire reporters, not voices
    },
    {
        "name": "The Roys Report",
        "url": "https://julieroys.com/feed/",
        "category": "church life",
    },
    {
        # News wire, not opinion; held at a lower tier in curator/scorer.py.
        "name": "The Christian Post",
        "url": "https://www.christianpost.com/rss",
        "category": "news",
        "creates_voices": False,
    },
    {
        "name": "ERLC",
        "url": "https://erlc.com/feed/",
        "category": "culture",
        # The feed creator is the staff member who posted the piece; the writer
        # is in the page's post_authors block (erlc_visible_byline).
        "byline_from_page": True,
    },
    # TODO(baptist-press): https://www.baptistpress.com/feed/ returns 200 with an
    # empty channel, and every other feed path (/feed/atom/, /feed/rss2/,
    # /category/news/feed/, wp-json) is 403 behind their WAF as of 2026-10-30.
    # Add Baptist Press once a feed URL with items is found.

    # ── Theology & Ministry ──
    {
        "name": "Ligonier Ministries",
        "url": "https://www.ligonier.org/feed/",
        "category": "theology",
    },
    {
        "name": "9Marks",
        "url": "https://www.9marks.org/feed/",
        "category": "church life",
        # The feed credits the posting account (Jeri Choi) on every item.
        "byline_from_page": True,
    },
    {
        "name": "Crossway",
        "url": "https://www.crossway.org/articles/rss/",
        "category": "theology",
    },

    # ── Culture & Public Theology ──
    {
        "name": "American Reformer",
        "url": "https://americanreformer.org/feed/",
        "category": "culture",
    },
    {
        "name": "First Things",
        "url": "https://www.firstthings.com/rss",
        "category": "culture",
        # dc:creator is the WordPress posting account (Abby Silva, Chloe Hoyle,
        # Paul Howard ...), not the writer. Read the byline from each article page.
        "byline_from_page": True,
    },
    {
        "name": "Mere Orthodoxy",
        "url": "https://mereorthodoxy.com/feed/",
        "category": "culture",
        # dc:creator is "Mere Orthodoxy" and the page metadata names a posting
        # account (often Jake Meador, the editor). page_byline() reads the
        # visible byline: the post's author-* tags in the Ghost byline block.
        "byline_from_page": True,
    },
    {
        "name": "Reformation21",
        "url": "https://www.reformation21.org/feed/",
        "category": "theology",
    },

    # ── World News (mainstream outlets — religion + general top news) ──
    {
        "name": "BBC News",
        "url": "https://feeds.bbci.co.uk/news/world/rss.xml",
        "category": "news",
        "source_type": "world_news",
    },
    {
        "name": "The New York Times",
        "url": "https://rss.nytimes.com/services/xml/rss/nyt/World.xml",
        "category": "news",
        "source_type": "world_news",
    },
    {
        "name": "Wall Street Journal",
        "url": "https://feeds.content.dowjones.io/public/rss/RSSWorldNews",
        "category": "news",
        "source_type": "world_news",
    },
    {
        "name": "The Guardian",
        "url": "https://www.theguardian.com/world/religion/rss",
        "category": "news",
        "source_type": "world_news",
    },

    # ── Evangelical Author Substacks — Tier 2 ──
    {
        "name": "Kyle Worley",
        "url": "https://sacredslang.substack.com/feed",
        "category": "theology",
        "independent": True,
    },
    {
        "name": "Phylicia Masonheimer",
        "url": "https://phyliciamasonheimer.substack.com/feed",
        "category": "theology",
        "independent": True,
    },
    {
        "name": "Laura Wifler",
        "url": "https://laurawifler.substack.com/feed",
        "category": "family",
        "independent": True,
    },

    # ── Evangelical Author Substacks — Tier 3 ──
    {
        "name": "Karen Swallow Prior",
        "url": "https://karenswallowprior.substack.com/feed",
        "category": "culture",
        "independent": True,
    },
    {
        "name": "Samuel James",
        # Canonical home per author's own site (Challies 2026 roundup)
        "url": "https://www.digitalliturgies.net/feed",
        "category": "culture",
        "independent": True,
    },
    {
        "name": "Carey Nieuwhof",
        "url": "https://careynieuwhof.com/feed/",
        "category": "church life",
        "independent": True,
    },

    # ── Independent Substacks — Tier 3 (from network discovery) ──
    # Major evangelical scholars and thinkers
    {
        "name": "Russell Moore",
        # Substack went quiet in 2020; his own site is current (verified 2026-10-30)
        "url": "https://www.russellmoore.com/feed/",
        "category": "culture",
        "independent": True,
    },
    {
        "name": "Scot McKnight",
        "url": "https://scotmcknight.substack.com/feed",
        "category": "theology",
        "independent": True,
    },
    {
        "name": "Matthew Lee Anderson",
        "url": "https://matthewleeanderson.substack.com/feed",
        "category": "theology",
        "independent": True,
    },
    {
        "name": "O. Alan Noble",
        # Canonical feed per author's site (Challies 2026 roundup)
        "url": "https://newsletter.oalannoble.com/feed",
        "category": "culture",
        "independent": True,
    },
    {
        "name": "Ryan Burge",
        "url": "https://www.graphsaboutreligion.com/feed",
        "category": "culture",
        "independent": True,
        # Highlighted (Tom, Nov 23 2026): each new post gets a reserved
        # sublead, keeps its own headline and skips the Catholic, mainline
        # and off-mission caps (curator/highlight.py).
        "highlight": "research",
    },
    {
        "name": "Pew Research",
        "url": "https://www.pewresearch.org/religion/feed/",
        "category": "culture",
        "independent": False,
        "creates_voices": False,  # research staff bylines, not voices
        # Feed creators are producer and newsletter accounts.
        "byline_from_page": True,
        # Newsletters (/newsletter/ pages and ?prc_newsletter= links) are not research.
        "drop_url_pattern": r"/newsletter/|[?&]prc_newsletter=",
    },
    {
        "name": "Lifeway Research",
        "url": "https://lifewayresearch.com/feed/",
        "category": "culture",
        "independent": False,
        "creates_voices": False,  # research staff bylines, not voices
    },
    # Evangelical authors and voices
    {
        "name": "Joy Clarkson",
        "url": "https://joyclarkson.substack.com/feed",
        "category": "culture",
        "independent": True,
    },
    {
        "name": "Mike Cosper",
        "url": "https://mikecosper.substack.com/feed",
        "category": "church life",
        "independent": True,
    },
    {
        "name": "Bethel McGrew",
        # Canonical feed "Further Up" per author's own site (Challies 2026)
        "url": "https://www.furtherup.net/feed",
        "category": "culture",
        "independent": True,
    },
    {
        "name": "Bonnie Kristian",
        "url": "https://bonniekristian.substack.com/feed",
        "category": "culture",
        "independent": True,
    },
    {
        "name": "Aimee Byrd",
        "url": "https://aimeebyrd.substack.com/feed",
        "category": "theology",
        "independent": True,
    },
    {
        "name": "Nadya Williams",
        "url": "https://nadyawilliams.substack.com/feed",
        "category": "culture",
        "independent": True,
    },
    {
        "name": "Daniel K. Williams",
        "url": "https://danielkwilliams.substack.com/feed",
        "category": "culture",
        "independent": True,
    },
    {
        "name": "Tsh Oxenreider",
        # "The Commonplace" (tsh.substack.com redirects here; verified 2026-10-30)
        "url": "https://thecommon.place/feed",
        "category": "culture",
        "independent": True,
    },
    {
        "name": "Gary Thomas",
        # Substack dormant since 2021; his own site is current (verified 2026-10-30)
        "url": "https://garythomas.com/feed/",
        "category": "devotional",
        "independent": True,
    },
    {
        "name": "Timothy Paul Jones",
        "url": "https://timothypauljones.substack.com/feed",
        "category": "theology",
        "independent": True,
    },
    {
        "name": "Kate Shellnutt",
        "url": "https://kateshellnutt.substack.com/feed",
        "category": "culture",
        "independent": True,
    },

    # ── New Additions: Institutional Ministries ──
    {
        "name": "Albert Mohler",
        "url": "https://albertmohler.com/feed",
        "category": "culture",
    },
    {
        "name": "The Aquila Report",
        "url": "https://theaquilareport.com/feed/",
        "category": "theology",
        # Repost aggregator: credit belongs to the original publisher. Its item
        # pages sit behind a Cloudflare challenge, so originals can't be
        # resolved automatically yet. Kept for discovery, never ranked.
        "role": "discovery",
    },

    # ── New Additions: Black Evangelical Voices ──
    {
        "name": "Jemar Tisby",
        "url": "https://jemartisby.substack.com/feed",
        "category": "culture",
        "independent": True,
    },
    {
        "name": "Faithfully Magazine",
        "url": "https://faithfullymagazine.com/feed/",
        "category": "culture",
    },

    # ── New Additions: Apologetics ──
    {
        "name": "Sean McDowell",
        "url": "https://seanmcdowell.org/feed/",
        "category": "theology",
        "independent": True,
    },


    # ── New Additions: Young Evangelical Voices ──
    {
        "name": "Hannah Anderson",
        # "The Occasional Writings"; old sometimesalight feed ended 2023 (verified 2026-10-30)
        "url": "https://hannahanderson.substack.com/feed",
        "category": "theology",
        "independent": True,
    },

    # ── April 2026: Tier A Independent Expansion ──
    # Anchored in Tim Challies' 30 Christian Substacks (Feb 2026) + wider scan
    # of prominent evangelical scholars, pastors, and journalists publishing
    # independently. All marked independent: True so they feed the floor
    # guarantee + publishing-frequency boost in scorer.py.

    # Cultural commentary & public theology
    {
        "name": "Aaron Renn",
        # "Life in the Negative World" author; posts several times a week
        "url": "https://www.aaronrenn.com/feed",
        "category": "culture",
        "independent": True,
    },
    {
        "name": "Stephen McAlpine",
        # Australian public theologian ("Being the Bad Guys")
        "url": "https://stephenmcalpine.substack.com/feed",
        "category": "culture",
        "independent": True,
    },
    {
        "name": "Chris Martin",
        # Moody Publishers creative director; tech & digital discipleship
        "url": "https://www.chrismartin.fyi/feed",
        "category": "culture",
        "independent": True,
    },
    {
        "name": "Daniel Darling",
        # Director, Southwestern Baptist Land Center for Cultural Engagement
        "url": "https://dandarling.substack.com/feed",
        "category": "culture",
        "independent": True,
    },
    {
        "name": "Katelyn Beaty",
        # Former CT managing editor; author of "Celebrities for Jesus"
        "url": "https://katelynbeaty.substack.com/feed",
        "category": "culture",
        "independent": True,
    },

    # Longest-running evangelical blogger
    {
        "name": "Tim Challies",
        # 22+ years of daily Christian blogging — canonical hub
        "url": "https://www.challies.com/feed/",
        "category": "theology",
        "independent": True,
        # Daily link roundups and Kindle deal lists are discovery material;
        # only his original essays may rank.
        "discovery_title_pattern": (
            r"A La Carte|Kindle|Deals|Free Stuff Fridays|This Week in Christian Books|New and Notable Christian Books"
        ),
        # A La Carte links out to the day's best pieces: harvest those links
        # into the discovery queue (Kindle deals and giveaways are skipped).
        "discovery_harvest_pattern": r"A La Carte",
    },

    # Pastors & pastoral theology
    {
        "name": "Wyatt Graham",
        # Canadian pastor-theologian; engages primary sources
        "url": "https://www.wyattgraham.com/feed",
        "category": "theology",
        "independent": True,
    },
    {
        "name": "Tom Sugimura",
        # Pastor & biblical counselor ("Counsel the Word")
        "url": "https://tomsugi.substack.com/feed",
        "category": "church life",
        "independent": True,
    },
    {
        "name": "J.A. Medders",
        # Pastor-author; "Spiritual Theology" (Spurgeon-adjacent)
        "url": "https://www.spiritualtheology.net/feed",
        "category": "theology",
        "independent": True,
    },

    # Biblical scholarship
    {
        "name": "Mitchell Chase",
        # SBTS biblical theology prof ("Biblical Theology")
        "url": "https://mitchchase.substack.com/feed",
        "category": "theology",
        "independent": True,
    },
    {
        "name": "Michael Bird",
        # Australian NT scholar ("Word from the Bird")
        "url": "https://michaelfbird.substack.com/feed",
        "category": "theology",
        "independent": True,
    },
    {
        "name": "Nijay Gupta",
        # Northern Seminary NT scholar
        "url": "https://nijaykgupta.substack.com/feed",
        "category": "theology",
        "independent": True,
    },
    {
        "name": "Carmen Joy Imes",
        # Biola OT scholar ("Being God's Image")
        "url": "https://carmenjoyimes.substack.com/feed",
        "category": "theology",
        "independent": True,
    },
    {
        "name": "Beth Felker Jones",
        # Theologian; "Church Blogmatics"
        "url": "https://bethfelkerjones.substack.com/feed",
        "category": "theology",
        "independent": True,
    },

    # Historians
    {
        "name": "Thomas Kidd",
        # Midwestern Baptist Theological Seminary church historian
        "url": "https://thomaskidd.substack.com/feed",
        "category": "theology",
        "independent": True,
    },
    {
        "name": "Chris Gehrz",
        # "The Pietist Schoolman"; Bethel University historian
        "url": "https://chrisgehrz.substack.com/feed",
        "category": "culture",
        "independent": True,
    },

    # Devotional / formation / creative
    {
        "name": "Emily P. Freeman",
        # NYT bestselling author; discernment & vocation
        "url": "https://emilypfreeman.substack.com/feed",
        "category": "devotional",
        "independent": True,
    },
    {
        "name": "A.J. Swoboda",
        # Theologian, Bushnell University; consistent weekly publishing
        "url": "https://ajswoboda.substack.com/feed",
        "category": "theology",
        "independent": True,
    },
    {
        "name": "Nicholas McDonald",
        # "The Bard Owl" — deconstruction-survivor voice, arts & faith
        "url": "https://thebardowl.substack.com/feed",
        "category": "culture",
        "independent": True,
    },

    # ── MEDIA SOURCES: Watch and Listen lane only (P1 Wave 3, 2026-10-30) ──
    # role "media": never scored, never on the board. Order is editorial
    # priority (earlier wins ties in select_watch_and_listen). Every feed was
    # verified live on 2026-10-30 with a post inside the last 60 days.
    # YouTube channel feeds: youtube.com/feeds/videos.xml?channel_id=<UC id>.
    {
        "name": "Truth Unites (Gavin Ortlund)",
        "url": "https://www.youtube.com/feeds/videos.xml?channel_id=UCtWDnUokOD--s2aFxLT5uVA",
        "category": "theology",
        "role": "media",
        "media_format": "video",
        "creates_voices": False,
    },
    {
        "name": "The Gospel Coalition (Video)",
        "url": "https://www.youtube.com/feeds/videos.xml?channel_id=UCQMwm-DeHyFK5VPp6KySR5Q",
        "category": "theology",
        "role": "media",
        "media_format": "video",
        "creates_voices": False,
    },
    {
        "name": "Mere Fidelity",
        # Mere Orthodoxy's podcast (Derek Rishmawy, Alastair Roberts, et al.)
        "url": "https://rss.buzzsprout.com/2612792.rss",
        "category": "theology",
        "role": "media",
        "media_format": "podcast",
        "apple_podcast_id": "885758537",
        "creates_voices": False,
    },
    {
        "name": "The Russell Moore Show",
        # Christianity Today
        "url": "https://feeds.megaphone.fm/CHRTDY1120709803",
        "category": "culture",
        "role": "media",
        "media_format": "podcast",
        "apple_podcast_id": "1074011166",
        "creates_voices": False,
    },
    {
        "name": "BibleProject Podcast",
        "url": "https://feeds.simplecast.com/3NVmUWZO",
        "category": "theology",
        "role": "media",
        "media_format": "podcast",
        "apple_podcast_id": "1050832450",
        "creates_voices": False,
    },
    {
        "name": "Gospelbound",
        # The Gospel Coalition (Collin Hansen)
        "url": "https://feeds.simplecast.com/FSKZVjpz",
        "category": "culture",
        "role": "media",
        "media_format": "podcast",
        "apple_podcast_id": "1499898207",
        "creates_voices": False,
    },
    {
        "name": "The Holy Post",
        # Phil Vischer and Skye Jethani
        "url": "https://rss.libsyn.com/shows/40819/destinations/121777.xml",
        "category": "culture",
        "role": "media",
        "media_format": "podcast",
        "creates_voices": False,
    },
    {
        "name": "Ask Pastor John",
        # Desiring God (John Piper), short weekday episodes
        "url": "https://feed.desiringgod.org/ask-pastor-john.rss",
        "category": "devotional",
        "role": "media",
        "media_format": "podcast",
        "creates_voices": False,
    },
]

# ── Voices watchlist (NOT fetched) ──
# Removed from SOURCES on 2026-10-30 because the feed was empty, dead, or
# dormant (too stale for a daily product). Keep these names for topic-page
# curation, and re-add one here if a live feed turns up.
#
#   Tish Harrison Warren   tishharrisonwarren.substack.com: publication has no posts
#   Jake Meador            jakemeador.substack.com: no posts; his writing comes in via the Mere Orthodoxy source
#   Alan Jacobs            blog.ayjay.org closed 2026-09-14 ("the last post"); social.ayjay.org is untitled microposts
#   Ed Stetzer             edstetzer.substack.com: no posts; edstetzer.com/feed returns 403
#   Sam Allberry           samallberry.substack.com 404; no site feed found
#   Trillia Newbell        substack redirects to a profile page (no publication); trillianewbell.com/feed 404
#   Spencer Klavan         substack redirects to a profile page (no publication)
#   Diane Langberg         substack has no posts; dianelangberg.com/feed last post 2024-04
#   Jonathon Seidl         substack 404; personal site unreachable
#   Patrick Miller         patrickkmiller.substack.com 404; patrickmiller.substack.com last post 2021
#   Jen Wilkin             jenwilkin.net/blog last post 2021-12; jenwilkin.substack.com has no posts
#   Gavin Ortlund          truthunites.org/feed only 2 posts in 2026 (last 2026-05-26). His YouTube
#                          channel is now a media source ("Truth Unites (Gavin Ortlund)") above.
#
# ── Media candidates rejected on 2026-10-30 ──
#   Mere Orthodoxy YouTube (UC7OSRV3__GWWMMyhmXh8Ihg)  feed returns 0 entries
#   BibleProject YouTube (UCVfwlh9XpX2Y_tQfjeln9QA)    nearly all Shorts; the podcast is used instead
#   Truth Unites podcast (anchor.fm/s/7378ad98)       audio of the same YouTube videos
#   Desiring God / Ligonier / Crossway YouTube         high-volume clips; their articles are already sources
#   Renewing Your Mind (Ligonier)                     daily, mostly rebroadcast teaching series
#   The Bulletin (CT)                                 weekly news recap; CT is already a source and
#                                                     The Russell Moore Show covers CT audio
