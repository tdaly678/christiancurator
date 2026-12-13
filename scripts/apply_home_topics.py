"""
apply_home_topics.py: refresh the "All topics" list on the published homepage.

The homepage template prints the list on every daily run
(frontend/hub_links.all_topics_html(), between CC-ALL-TOPICS markers at the
end of <main>). This script writes the same block into docs/index.html
without a pipeline run. Use it after adding, renaming or retiring a topic, or
after editing the block in frontend/hub_links.py. Idempotent.

    python scripts/apply_home_topics.py            # dry run
    python scripts/apply_home_topics.py --apply    # write
    python scripts/apply_home_topics.py --check    # exit 1 if the homepage is stale
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
HOMEPAGE = REPO_ROOT / "docs" / "index.html"
sys.path.insert(0, str(REPO_ROOT))

from frontend.hub_links import apply_all_topics  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true", help="write the change")
    ap.add_argument("--check", action="store_true", help="exit 1 if the homepage is stale")
    args = ap.parse_args(argv)

    html = HOMEPAGE.read_text(encoding="utf-8")
    new = apply_all_topics(html)
    if new == html:
        print("Homepage All topics list: already current.")
        return 0
    if args.apply:
        HOMEPAGE.write_text(new, encoding="utf-8")
        print("Homepage All topics list: updated.")
        return 0
    print("Homepage All topics list: would update.")
    return 1 if args.check else 0


if __name__ == "__main__":
    raise SystemExit(main())
