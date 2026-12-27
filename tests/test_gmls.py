"""Tests for gmls.py. Each rule has a case where the result would be wrong without it."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import gmls  # noqa: E402

CFG = gmls.load_config(str(ROOT / "config.example.json"))
LISTS = json.loads((ROOT / "examples" / "lists.example.json").read_text(encoding="utf-8"))


def L(id, name, **kw):
    return {"id": id, "name": name, "places": kw.pop("places", 2), "icon": kw.pop("icon", "📸"),
            "description": kw.pop("description", "PL: x. EN: y."), **kw}


def test_similar_typo_abbreviation_country_language():
    lists = [L("1", "Lizbona atrakcje | Lisbon To See"), L("2", "PT_LIS_Sights"), L("3", "Lizbna atrakcje"),
             L("4", "Lizbona jedzenie | Lisbon Food"), L("5", "Warszawa kebab"), L("6", "WAW Indian")]
    s = gmls.similar(lists, CFG)
    assert {"2", "3"} <= s["1"]                  # abbreviation + country code, and a typo
    assert "4" not in s.get("1", set())         # sights ≠ food
    assert "6" not in s.get("5", set())         # kebab ≠ indian, same city


def test_unknown_abbreviation():
    assert gmls.unknown_abbreviations("XYZ food", CFG) == ["XYZ"]
    assert gmls.unknown_abbreviations("WAW food | WAW Food", CFG) == []
    assert gmls.unknown_abbreviations("WAW VR arcades", CFG) == []   # not a place
    assert gmls.unknown_abbreviations("XYZ XYZ", CFG) == ["XYZ"]      # deduplicated


def test_merge_actions_empty_deleted_smaller_moved():
    m = gmls.merge_actions(LISTS)
    assert m["a1"].startswith("keep")
    assert m["a2"].startswith("save 3 places")
    assert m["a3"].startswith("delete: empty")
    assert m["a4"].startswith("keep")


def test_audit_negative_cases():
    lists = [L("1", "Warszawa kawa i ciasto | Warsaw Coffee & Cake"),        # 45 chars
             L("2", "US sights | US To See", places=0),
             L("3", "Krakow cafés", description="Call +48 600 100 200"),
             L("4", "Gozo sights", icon="🦄", description=""),
             L("5", "Want to go", places=0),
             L("6", "Doctor", private=True, description="", icon=""),
             L("7", "Old", deleted=True, places=0)]
    a = gmls.audit(lists, CFG)
    assert "name too long (45)" in a["1"]
    assert "country code at start" in a["2"] and "empty" in a["2"]
    assert "description contains contact data" in a["3"] and "description missing language markers" in a["3"]
    assert "icon not in legend" in a["4"] and "no description" in a["4"]
    assert a["5"] == []                        # system list: empty is fine
    assert a["6"] == []                        # private: no description/icon checks
    assert a["7"] == []                        # deleted: skipped


def test_plan_order_and_skip_no():
    lists = [dict(l) for l in LISTS]
    lists[4]["decision"] = "no"
    rows = gmls.plan(lists, CFG)
    ids = [r["id"] for r in rows]
    assert ids[:2] == ["a2", "a3"] or set(ids[:2]) == {"a2", "a3"}   # deletions/merges first
    assert "a5" not in ids                                           # decision "no"
    assert "a1" not in ids and "a4" not in ids                       # merge targets with nothing else to do


def test_log_status_decisions_roundtrip(tmp_path):
    lp = tmp_path / "lists.json"
    lp.write_text(json.dumps(LISTS, ensure_ascii=False), encoding="utf-8")
    assert gmls.status(lp, "a2") == "to do"
    gmls.log(lp, "a2", "deleted after saving 3 places")
    assert gmls.status(lp, "a2").startswith("done")
    csvp = tmp_path / "review.csv"
    gmls.export_csv(LISTS, CFG, lp, csvp)
    text = csvp.read_text(encoding="utf-8-sig").replace(",,Lisbon", ",Lizbona sights,Lisbon")
    rows = text.splitlines()
    rows[1] = rows[1].rstrip() .rsplit(",", 2)[0] + ",Lizbona top | Lisbon Top,done"
    csvp.write_text("\n".join(rows) + "\n", encoding="utf-8-sig")
    assert gmls.decisions(lp, csvp) == 1
    after = json.loads(lp.read_text(encoding="utf-8"))[0]
    assert after["proposed"]["name"] == "Lizbona top | Lisbon Top"
    assert (tmp_path / "archive").exists()     # backup made before writing


def test_cli_audit_exit_codes(tmp_path):
    ok = tmp_path / "ok.json"
    ok.write_text(json.dumps([L("1", "Lizbona atrakcje | Lisbon To See")]), encoding="utf-8")
    assert gmls.main(["audit", "--lists", str(ok), "--config", str(ROOT / "config.example.json")]) == 0
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps([L("1", "US sights", places=0)]), encoding="utf-8")
    assert gmls.main(["audit", "--lists", str(bad), "--config", str(ROOT / "config.example.json")]) == 1
