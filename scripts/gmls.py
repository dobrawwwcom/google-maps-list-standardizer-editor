"""Google Maps list standardizer: audit, similar lists, unknown abbreviations, merge actions, batch plan, change log.

Works on a local JSON snapshot of your saved lists (read from Maps with scripts/maps_snippets.js).
It never touches Google Maps itself: it tells you (or an agent driving the browser) what to change, in what order,
and records what was done.

    python gmls.py audit     --lists lists.json --config config.json
    python gmls.py similar   --lists lists.json --config config.json
    python gmls.py plan      --lists lists.json --config config.json
    python gmls.py export    --lists lists.json --config config.json --csv review.csv
    python gmls.py decisions --lists lists.json --csv review.csv
    python gmls.py log       --lists lists.json --id LIST_ID --did "renamed" [--result ok]
"""
from __future__ import annotations

import argparse
import csv
import difflib
import json
import re
import shutil
import sys
import time
import unicodedata
from pathlib import Path

DEFAULTS = {
    "name_limit": 40,            # Google Maps list name maxlength (measured in the web UI, Dec 2026)
    "description_limit": 400,    # list description maxlength
    "batch_size": 20,
    "separator": " | ",          # between language parts of a bilingual name
    "description_markers": ["PL:", "EN:"],  # required markers in a bilingual description; [] = no check
    "country_codes": {"US": "usa", "CY": "cyprus", "PL": "poland", "ES": "spain", "IT": "italy", "PT": "portugal",
                      "GR": "greece", "MT": "malta", "HR": "croatia", "UK": "united kingdom", "DE": "germany"},
    "stopwords": ["to", "and", "the", "of", "i", "w", "na", "do", "z", "best", "top", "near", "area", "check"],
    "types": {"see": "sights", "sights": "sights", "attractions": "sights", "places": "sights", "atrakcje": "sights",
              "food": "food", "restaurants": "food", "jedzenie": "food", "restauracje": "food",
              "coffee": "coffee", "cafes": "coffee", "kawa": "coffee", "kawiarnie": "coffee"},
    "generic_types": ["sights", "food"],
    "not_places": ["VR", "BBQ", "SPA", "AI", "DIY", "TV", "SUP", "WC", "ATM"],
    "system_lists": ["Saved places", "Want to go", "Favorites", "Starred places", "Travel plans",
                     "Zapisane miejsca", "Chcę tam pojechać", "Ulubione", "Plany podróży"],
    "abbreviations": [],         # [{"abbr": "WAW", "place": "Warszawa", "place_en": "Warsaw", "variants": ["Wawa"]}]
    "legend": [],                # [{"icon": "📸", "type": "sights"}, ...] one icon = one type
}

_CONTACT = re.compile(r"(\+?\d[\d \-]{7,}\d)|https?://|www\.|@\w+\.\w+")


def load_config(path: str | None) -> dict:
    cfg = dict(DEFAULTS)
    if path:
        cfg.update(json.loads(Path(path).read_text(encoding="utf-8")))
    return cfg


def fold(t: str) -> str:
    """Lowercase ASCII without diacritics (ł → l handled explicitly)."""
    t = t.replace("ł", "l").replace("Ł", "L")
    return unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().lower()


def tokens(name: str) -> list[str]:
    name = re.sub(r"(?<=[a-zà-ž])(?=[A-Z])", " ", name)  # ToSee → To See
    return [t for t in re.split(r"[\W_]+", name) if t and not t.isdigit()]


def aliases(cfg: dict) -> dict:
    """ABBR / English name / variants (upper case) → folded place name."""
    a = {}
    for s in cfg["abbreviations"]:
        for k in [s.get("abbr", ""), s.get("place_en", ""), *s.get("variants", [])]:
            if k:
                a[k.upper()] = fold(s.get("place", ""))
    return a


def known_places(lists: list, al: dict) -> set:
    """Places from the first part of proposed names (capitalised words) plus abbreviation targets."""
    z = set(al.values())
    for l in lists:
        first = ((l.get("proposed") or {}).get("name") or "").split("|")[0]
        z |= {fold(w) for w in first.split() if w[:1].isupper() and len(w) >= 3 and not w.isupper()}
    return z


def key(name: str, cfg: dict, al: dict, known: set) -> tuple[frozenset, frozenset]:
    """(places, types and other words) — compares lists regardless of spelling, language, codes."""
    stop, cc = set(cfg["stopwords"]), cfg["country_codes"]
    places, rest, country = set(), set(), set()
    for tok in tokens(name):
        t = fold(tok)
        if t in stop:
            continue
        if tok.upper() in al:
            places.add(al[tok.upper()])
        elif tok.upper() in cc and (tok.isupper() or len(tok) == 2):
            country.add(cc[tok.upper()])
        elif t in cfg["types"]:
            rest.add(cfg["types"][t])
        else:
            m = difflib.get_close_matches(t, known, 1, 0.85)  # typo → known place
            (places.add(m[0]) if m else rest.add(t))
    return frozenset(places or country), frozenset(rest)


def _same(a, b, generic: set) -> bool:
    (pa, ra), (pb, rb) = a, b
    if not pa or pa != pb:
        return False
    ga, gb = ra & generic, rb & generic
    if ga and gb and ga != gb:   # sights ≠ food even when the other words match
        return False
    sa, sb = ra - generic, rb - generic
    return sa == sb and (bool(sa) or ra == rb)


def similar(lists: list, cfg: dict) -> dict:
    """id → set of ids describing the same place and type (typos, abbreviations, country codes, languages)."""
    al = aliases(cfg)
    known = known_places(lists, al)
    gen = set(cfg["generic_types"])
    k = {l["id"]: key(l["name"], cfg, al, known) for l in lists if l.get("name") and not l.get("deleted")}
    out: dict = {}
    ids = sorted(k)
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            if _same(k[a], k[b], gen):
                out.setdefault(a, set()).add(b)
                out.setdefault(b, set()).add(a)
    return out


def unknown_abbreviations(name: str, cfg: dict) -> list[str]:
    al = aliases(cfg)
    skip = set(cfg["country_codes"]) | set(cfg["not_places"])
    out = []
    for t in tokens(name):
        if t.isupper() and 2 <= len(t) <= 5 and t not in al and t not in skip and fold(t) not in cfg["stopwords"] \
                and t not in out:
            out.append(t)
    return out


def merge_actions(lists: list) -> dict:
    """Same proposed name = duplicate. Empty → delete. Smaller → save its places, delete it, add places to bigger."""
    groups: dict = {}
    for l in lists:
        n = ((l.get("proposed") or {}).get("name") or l.get("name") or "").strip().lower()  # no proposal = already OK
        if n and not l.get("deleted"):
            groups.setdefault(n, []).append(l)
    out = {}
    for g in groups.values():
        if len(g) < 2:
            continue
        g = sorted(g, key=lambda l: (-(l.get("places") or 0), l["id"]))
        target = g[0]
        out[target["id"]] = f"keep: merge target ({target.get('places') or 0} places)"
        for l in g[1:]:
            if not l.get("places"):
                out[l["id"]] = f"delete: empty duplicate of {target['name']!r}"
            else:
                out[l["id"]] = f"save {l['places']} places to file, delete, add them to {target['name']!r}"
    return out


def audit(lists: list, cfg: dict) -> dict:
    """id → list of problems. Private lists: only length and emptiness. Deleted lists: skipped."""
    legend = {x["icon"] for x in cfg["legend"]}
    merges = merge_actions(lists)
    sim = similar(lists, cfg)
    names = {l["id"]: l["name"] for l in lists}
    out = {}
    for l in lists:
        if l.get("deleted"):
            out[l["id"]] = []
            continue
        p = l.get("proposed") or {}
        name, desc = p.get("name") or l["name"], p.get("description", l.get("description"))
        icon = p.get("icon") or l.get("icon") or ""
        prob = []
        if len(name) > cfg["name_limit"]:
            prob.append(f"name too long ({len(name)})")
        if l.get("places") == 0 and l["name"] not in cfg["system_lists"]:
            prob.append("empty")
        if not l.get("private") and l["name"] not in cfg["system_lists"]:
            first = (tokens(name) or [""])[0]
            if first in cfg["country_codes"] and first.isupper():
                prob.append("country code at start")
            if desc is None:
                prob.append("description not read")
            elif not desc:
                prob.append("no description")
            else:
                if len(desc) > cfg["description_limit"]:
                    prob.append(f"description too long ({len(desc)})")
                if cfg["description_markers"] and not all(m in desc for m in cfg["description_markers"]):
                    prob.append("description missing language markers")
                if _CONTACT.search(desc):
                    prob.append("description contains contact data")
            if not icon:
                prob.append("no icon")
            elif legend and icon not in legend:
                prob.append("icon not in legend")
            prob += [f"unknown abbreviation: {a}" for a in unknown_abbreviations(name, cfg)]
        if l["id"] in merges and not merges[l["id"]].startswith("keep"):
            prob.append(f"duplicate: {merges[l['id']]}")
        for j in sorted(sim.get(l["id"], ())):
            if j not in merges or l["id"] not in merges:
                prob.append(f"similar to {names[j]!r}")
        out[l["id"]] = prob
    return out


def action(l: dict, merges: dict) -> str:
    if l.get("deleted"):
        return "deleted"
    if l["id"] in merges and not merges[l["id"]].startswith("keep"):
        return merges[l["id"]]
    p, parts = l.get("proposed") or {}, []
    if p.get("name") and p["name"] != l["name"]:
        parts.append("rename")
    if p.get("description") and p["description"] != l.get("description"):
        parts.append("set description")
    if p.get("icon") and p["icon"] != l.get("icon"):
        parts.append("set icon")
    return ", ".join(parts) or "keep"


def _priority(a: str) -> int:
    return 0 if a.startswith(("delete", "save")) else 1 if "rename" in a else 2 if "description" in a else 3


def plan(lists: list, cfg: dict) -> list[dict]:
    """Batches: deletions and merges → names → descriptions → icons. Skips 'keep' and decision 'no'."""
    merges = merge_actions(lists)
    rows = [{"id": l["id"], "list": l["name"], "action": action(l, merges)} for l in lists
            if (l.get("decision") or "").lower() != "no"]
    rows = [r for r in rows if r["action"] not in ("keep", "deleted") and not r["action"].startswith("keep")]
    rows.sort(key=lambda r: (_priority(r["action"]), r["list"].lower()))
    for i, r in enumerate(rows):
        r["batch"] = i // cfg["batch_size"] + 1
    return rows


def backup(path: Path, label: str) -> Path:
    arch = path.parent / "archive"
    arch.mkdir(exist_ok=True)
    dst = arch / f"{path.stem}_{label}_{time.strftime('%Y-%m-%d_%H%M%S')}{path.suffix}"
    shutil.copy2(path, dst)
    return dst


def log(lists_path: Path, list_id: str, did: str, result: str = "ok") -> None:
    lists = json.loads(lists_path.read_text(encoding="utf-8"))
    l = next((x for x in lists if x["id"] == list_id), {"name": "?"})
    row = {"time": time.strftime("%Y-%m-%d %H:%M"), "id": list_id, "list": l["name"], "did": did, "result": result}
    with open(lists_path.parent / "changes.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def status(lists_path: Path, list_id: str) -> str:
    f = lists_path.parent / "changes.jsonl"
    last = None
    if f.exists():
        for line in f.read_text(encoding="utf-8").splitlines():
            if line.strip() and json.loads(line)["id"] == list_id:
                last = json.loads(line)
    if not last:
        return "to do"
    return f"done {last['time']}: {last['did']}" if last["result"] == "ok" else f"error {last['time']}: {last['result']}"


COLUMNS = ["id", "name", "places", "private", "icon", "description", "new name", "chars", "new icon",
           "new description", "check", "action", "decision", "status"]


def export_csv(lists: list, cfg: dict, lists_path: Path, out: Path) -> None:
    au, merges = audit(lists, cfg), merge_actions(lists)
    with open(out, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(COLUMNS)
        for l in lists:
            p = l.get("proposed") or {}
            n = p.get("name") or ""
            w.writerow([l["id"], l["name"], l.get("places", ""), l.get("private", ""), l.get("icon", ""),
                        l.get("description") or "", n, len(n) or "", p.get("icon", ""), p.get("description", ""),
                        "; ".join(au[l["id"]]) or "OK", action(l, merges), l.get("decision", ""),
                        status(lists_path, l["id"])])


def decisions(lists_path: Path, csv_path: Path) -> int:
    """'decision' column: yes / no / your own name (replaces the proposed name, old one kept)."""
    lists = json.loads(lists_path.read_text(encoding="utf-8"))
    by_id = {l["id"]: l for l in lists}
    changed = 0
    with open(csv_path, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            l, d = by_id.get(row["id"]), (row.get("decision") or "").strip()
            if not l or not d or l.get("decision") == d:
                continue
            l["decision"] = d
            p = l.setdefault("proposed", {})
            if d.lower() not in ("yes", "no", "tak", "nie") and p.get("name") != d:
                p["name_before"], p["name"] = p.get("name", ""), d
            changed += 1
    if changed:
        backup(lists_path, "before_decisions")
        lists_path.write_text(json.dumps(lists, ensure_ascii=False, indent=1), encoding="utf-8")
    return changed


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for c in ("audit", "similar", "plan", "export", "decisions", "log"):
        s = sub.add_parser(c)
        s.add_argument("--lists", required=True)
        s.add_argument("--config")
        if c in ("export", "decisions"):
            s.add_argument("--csv", required=True)
        if c == "log":
            s.add_argument("--id", required=True)
            s.add_argument("--did", required=True)
            s.add_argument("--result", default="ok")
    a = ap.parse_args(argv)
    lp, cfg = Path(a.lists), load_config(a.config)
    if a.cmd == "log":
        log(lp, a.id, a.did, a.result)
        print(f"{a.id}: {status(lp, a.id)}")
        return 0
    if a.cmd == "decisions":
        print(f"changed: {decisions(lp, Path(a.csv))}")
        return 0
    lists = json.loads(lp.read_text(encoding="utf-8"))
    if a.cmd == "audit":
        au = audit(lists, cfg)
        count: dict = {}
        for probs in au.values():
            for x in probs:
                k = re.sub(r" \(.*|: .*| to '.*", "", x)
                count[k] = count.get(k, 0) + 1
        for k, v in sorted(count.items(), key=lambda x: -x[1]):
            print(f"{v:4}  {k}")
        errors = sum(1 for p in au.values() for x in p if x != "description not read")
        print(f"lists with problems: {sum(1 for p in au.values() if p)} of {len(au)}; errors: {errors}")
        return 1 if errors else 0
    if a.cmd == "similar":
        names = {l["id"]: l["name"] for l in lists}
        sim = similar(lists, cfg)
        for x in sorted(sim):
            for y in sorted(sim[x]):
                if x < y:
                    print(f"{names[x]}  ~  {names[y]}")
        return 0
    if a.cmd == "plan":
        rows = plan(lists, cfg)
        for r in rows:
            print(f"batch {r['batch']:2}  {r['list'][:40]:40}  {r['action']}")
        print(f"lists to change: {len(rows)}")
        return 0
    if a.cmd == "export":
        export_csv(lists, cfg, lp, Path(a.csv))
        print(f"written: {a.csv}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
