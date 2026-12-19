"""Every VideoObject uploadDate must be an ISO 8601 datetime with an explicit timezone.

Google Search Console flagged christiancurator.com for two Video structured data
issues: 'Datetime property "uploadDate" is missing a timezone' and 'Invalid datetime
value for "uploadDate"'. A date-only value such as 2026-11-19 triggers both.
This checks every committed page under docs/ and the blocks the builder renders.
"""
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import build_topic_video as btv  # noqa: E402

DOCS = ROOT / "docs"
LD_RE = re.compile(
    r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', re.S | re.I
)
UPLOAD_TZ_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:\d{2})$"
)


def _walk(node, out):
    if isinstance(node, dict):
        t = node.get("@type")
        types = t if isinstance(t, list) else [t]
        if "VideoObject" in types:
            out.append(node)
        for v in node.values():
            _walk(v, out)
    elif isinstance(node, list):
        for v in node:
            _walk(v, out)


def video_objects(html_text):
    found = []
    for raw in LD_RE.findall(html_text):
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            if "VideoObject" in raw:
                found.append({"@type": "VideoObject", "uploadDate": None, "_parse_error": True})
            continue
        _walk(data, found)
    return found


def problems(objs, where):
    bad = []
    for o in objs:
        val = o.get("uploadDate")
        if not isinstance(val, str) or not UPLOAD_TZ_RE.match(val) or not btv.is_upload_datetime(val):
            bad.append(f"{where}: {o.get('name', '?')!r} uploadDate={val!r}")
    return bad


def test_every_committed_video_object_has_timezone_upload_date():
    total = 0
    bad = []
    for page in sorted(DOCS.rglob("*.html")):
        text = page.read_text(encoding="utf-8")
        if "VideoObject" not in text:
            continue
        objs = video_objects(text)
        total += len(objs)
        bad += problems(objs, str(page.relative_to(ROOT)))
    assert total >= 5, f"expected the eschatology VideoObject blocks, found {total}"
    assert not bad, "\n".join(bad)


def test_builder_output_has_timezone_upload_dates():
    for path in sorted(btv.DATA_DIR.glob("*.json")):
        data = btv.load(path.stem)
        assert btv.validate(data) == [], btv.validate(data)
        parts = [btv.schema(data["video"])]
        parts += [btv.schema(sh, "CC-SHORT-SCHEMA") for sh in (data.get("shorts") or {}).values()]
        objs = video_objects(chr(10).join(parts))
        assert len(objs) == 1 + len(data.get("shorts") or {})
        assert not problems(objs, path.name)


def test_builder_rejects_date_only_upload_date():
    import copy
    data = copy.deepcopy(btv.load("eschatology"))
    data["video"]["upload_date"] = "2026-11-19"
    assert any("timezone" in e for e in btv.validate(data))
    data = copy.deepcopy(btv.load("eschatology"))
    key = next(iter(data["shorts"]))
    data["shorts"][key]["upload_date"] = "2026-11-23T06:19:38"
    assert any("timezone" in e for e in btv.validate(data))


def test_is_upload_datetime():
    for ok in ("2026-11-19T01:58:07-08:00", "2026-11-19T06:58:07Z", "2026-11-19T06:58+00:00"):
        assert btv.is_upload_datetime(ok), ok
    for bad in ("2026-11-19", "", "2026", "Nov 19, 2026", "2026-11-19T01:58:07",
                "2026-13-01T00:00:00Z", "2026-02-30T00:00:00Z", "2026-11-19T25:00:00Z", None):
        assert not btv.is_upload_datetime(bad), bad
