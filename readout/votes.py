"""UN Security Council resolutions and how each member voted, from the Corpus of Resolutions: UN Security Council
(CR-UNSC) on Zenodo, by Seán Fobbe, Luca Gasbarri and Niccolò Ridi.

    https://zenodo.org/api/records/15154519/versions/latest   (the newest version's record, JSON)
    .../files/CR-UNSC_<version>_ALL_CSV_META.zip/content       (one CSV, one row per resolution)

Terms: the corpus's data is released under the Creative Commons CC0 1.0 Universal public domain dedication (the
record's licence field and each row's "license" column, read 7 Dec 2026). The corpus compiles its vote records from
the UN Digital Library; Readout reads the corpus, never the Library, whose terms ask for approval before automated
downloads.

Readout keeps, per resolution: the symbol, the vote date, the counts (in favour, against, abstaining, not voting),
how each member voted, the countries the corpus tags, and links to the UN Digital Library record and the corpus.
No resolution text and no title is kept.

The corpus is versioned and lags the Council: a version holds only resolutions adopted before it was compiled
(version 2026-08-19 runs to resolution 2815 of 30 January 2026). Each item says which version it came from. Only
adopted resolutions carry vote records, so drafts that failed or were vetoed are not in this lane.
"""
from __future__ import annotations

import csv
import io
import json
import re
import zipfile

from . import places

CONCEPT = "15154519"
LATEST = f"https://zenodo.org/api/records/{CONCEPT}/versions/latest"
RECORD_PAGE = "https://zenodo.org/records/{id}"
META_FILE = re.compile(r"^CR-UNSC_[0-9-]+_ALL_CSV_META\.zip$")
KEEP = 100          # newest resolutions kept
ISSUER = "UN"
VOTE = {"Y": "yes", "N": "no", "A": "abstain"}
SYMBOL = re.compile(r"^S/RES/\d{1,5} \(\d{4}\)$")
LOWER_WORDS = {"of", "the", "and"}


def latest(body: bytes) -> dict:
    """The newest version: its record id, version label, licence and the META zip's download URL."""
    d = json.loads(body)
    md = d.get("metadata") or {}
    lic = ((md.get("license") or {}).get("id") or "").lower()
    if lic != "cc-zero":
        raise ValueError(f"CR-UNSC licence is {lic or 'missing'}, not cc-zero: not read until its terms are checked")
    f = next((f for f in d.get("files") or [] if META_FILE.match(f.get("key") or "")), None)
    if not f:
        raise ValueError("CR-UNSC record lists no ALL_CSV_META zip (file names changed?)")
    rid = str(d["id"])
    url = (f.get("links") or {}).get("self") or f"https://zenodo.org/api/records/{rid}/files/{f['key']}/content"
    return {"id": rid, "version": md.get("version") or "", "published": md.get("publication_date") or "",
            "url": url, "page": RECORD_PAGE.format(id=rid)}


def member_name(raw: str) -> str:
    words = raw.strip().lower().split()
    return " ".join(w if (i and w in LOWER_WORDS) else w.capitalize() for i, w in enumerate(words))


def parse_votes(detail: str) -> dict[str, str]:
    out = {}
    for line in (detail or "").splitlines():
        m = re.match(r"^\s*([YNA])\s+(.+?)\s*$", line)
        if m:
            out[member_name(m.group(2))] = VOTE[m.group(1)]
        elif line.strip():
            out[member_name(line)] = "not voting"
    return out


def _int(v) -> int | None:
    try:
        return int(str(v).strip())
    except ValueError:
        return None


def parse(body: bytes) -> list[dict]:
    z = zipfile.ZipFile(io.BytesIO(body))
    name = next((n for n in z.namelist() if n.endswith(".csv")), None)
    if not name:
        raise ValueError("CR-UNSC META zip holds no CSV")
    rows = list(csv.DictReader(io.TextIOWrapper(z.open(name), encoding="utf-8")))
    need = {"symbol", "res_no", "vote_date", "vote_detail", "vote_yes", "vote_no", "vote_abstention", "iso_name"}
    if not rows or need - set(rows[0]):
        raise ValueError(f"CR-UNSC CSV lacks columns: {sorted(need - set(rows[0] if rows else {}))}")
    return rows


def record(row: dict, ver: dict) -> dict | None:
    sym = (row.get("symbol") or "").strip()
    day = (row.get("vote_date") or row.get("date") or "").strip()
    if not SYMBOL.match(sym) or not re.match(r"^\d{4}-\d{2}-\d{2}$", day):
        return None
    members = parse_votes(row.get("vote_detail") or "")
    named = " | ".join(n for n in (row.get("iso_name") or "").split("|") if n.strip())
    ccs, _, _ = places.countries_in(named) if named else ([], [], "")
    counts = {"yes": _int(row.get("vote_yes")), "no": _int(row.get("vote_no")),
              "abstain": _int(row.get("vote_abstention")), "not_voting": _int(row.get("vote_nonvote")),
              "total": _int(row.get("vote_total"))}
    rec_url = (row.get("url_record") or "").strip()
    if not rec_url.startswith("https://digitallibrary.un.org/record/"):
        rec_url = ver["page"]
    return {
        "key": f"votes:{sym}",
        "lane": "votes",
        "issuer": ISSUER,
        "issuer_name": "UN Security Council",
        "doc_type": "resolution",
        "doc": sym,
        "res_no": _int(row.get("res_no")),
        "title": None,  # no resolution title or text is kept
        "url": rec_url,
        "published_at": f"{day}T00:00:00Z",
        "time_precision": "day",
        "countries_mentioned": ccs,
        "votes": {**counts, "unanimous": bool(counts["yes"]) and counts["yes"] == counts["total"],
                  "against": sorted(n for n, v in members.items() if v == "no"),
                  "abstained": sorted(n for n, v in members.items() if v == "abstain"),
                  "members": members},
        "corpus": {"version": ver["version"], "record": ver["page"]},
        "excerpt": None,
        "quotes": [],
        "claims": {},
        "claim": "none",
    }


def build(rows: list[dict], ver: dict, keep: int = KEEP) -> list[dict]:
    recs, seen = [], set()
    for row in rows:
        r = record(row, ver)
        if r and r["key"] not in seen:
            seen.add(r["key"])
            recs.append(r)
    recs.sort(key=lambda r: (r["published_at"], r["res_no"] or 0), reverse=True)
    return recs[:keep]
