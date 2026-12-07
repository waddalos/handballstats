"""Liest einen Handball4all-Spielbericht (PresseInfoLang-PDF) ein."""
import difflib
import os
import re
import sys

import pdfplumber

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from common import norm_name

TIME_RE = re.compile(r"^\d{1,2}:\d{2}(:\d{2})?$")
PLAYER_REF = r"(?P<name>.+?) \((?P<nr>[^,()]+), (?P<team>.+)\)$"
ANON_REF = r"Spieler(?:in)? (?P<nr>[^,()]+), (?P<team>.+)$"   # Spielerin ohne Namen
RE_GOAL = re.compile(r"^(?P<kind>7m-Tor|Tor) durch " + PLAYER_REF)
RE_GOAL_ANON = re.compile(r"^(?P<kind>7m-Tor|Tor) durch " + ANON_REF)
RE_SM_MISS = re.compile(r"^7m,? KEIN Tor durch " + PLAYER_REF, re.I)
RE_SM_MISS_ANON = re.compile(r"^7m,? KEIN Tor durch " + ANON_REF, re.I)
RE_JERSEY = re.compile(r"^Trikotwechsel " + r"(?P<name>.+?) \((?P<nr>[^,()]+), (?P<team>.+)\) von (?P<old>\S+) nach (?P<new>\S+)$")
RE_OFFICIAL = re.compile(r"^(?P<what>.+?) für Offizielle[rn]? (?P<nr>[A-E]), (?P<team>.+)$")
RE_PENALTY = re.compile(r"^(?P<what>.+?) für " + PLAYER_REF)
RE_TIMEOUT = re.compile(r"^Auszeit (?P<team>.+)$")


def _clean(cell):
    if cell is None:
        return ""
    return re.sub(r"\s+", " ", str(cell)).strip()


def _int(s, default=0):
    s = _clean(s)
    m = re.match(r"^\d+", s)
    return int(m.group()) if m else default


def _mmss(s):
    m = re.match(r"^(\d+):(\d{2})$", _clean(s))
    return int(m.group(1)) * 60 + int(m.group(2)) if m else None


def _penalty_type(what):
    w = what.lower()
    if "verwarn" in w or "gelb" in w:
        return "WARNING"
    if "2-min" in w or "2 min" in w or "zeitstrafe" in w:
        return "TWOMIN"
    if "disq" in w or "rot" in w or "blau" in w:
        return "DISQ"
    return "OTHER"


def _parse_roster(table):
    """Mannschaftsliste -> Liste von Spielerinnen (Offizielle A-E werden uebersprungen)."""
    players = []
    for row in table[2:]:
        row = [_clean(c) for c in row] + [""] * 14
        nr, name = row[0], row[1]
        # Trikotwechsel im Spiel steht als "Name (32->11)" in der Liste
        name = re.sub(r"\s*\(\s*\S+\s*->\s*\S+\s*\)\s*$", "", name)
        if not nr or not name or re.fullmatch(r"[A-E]", nr):
            continue
        if norm_name(name) in ("n.n. n.n.", "n.n."):
            continue
        sm = row[6]
        sm_att = sm_goals = 0
        m = re.match(r"^(\d+)\s*/\s*(\d+)$", sm)
        if m:
            sm_att, sm_goals = int(m.group(1)), int(m.group(2))
        players.append({
            "number": nr,
            "name": name,
            "goals": _int(row[5]),
            "sm_att": sm_att,
            "sm_goals": sm_goals,
            "warnings": 1 if row[7] else 0,
            "twomin": sum(1 for c in row[8:11] if c),
            "disq": 1 if row[11] else 0,
            "disq_report": 1 if row[12] else 0,
        })
    return players


def parse_report(pdf_path, home_names=(), guest_names=()):
    """Gibt ein dict mit Kopfdaten, Mannschaftslisten und Spielverlauf zurueck.

    home_names/guest_names: bekannte Schreibweisen der Teams (Kurzname aus dem Spielplan),
    damit die Teamangaben im Spielverlauf Heim/Gast zugeordnet werden koennen.
    """
    result = {"home_long": None, "guest_long": None, "final": None, "ht": None,
              "spectators": None, "game_no": None,
              "rosters": {"home": [], "guest": []}, "events": [], "warnings": []}
    roster_tables = []
    event_rows = []

    with pdfplumber.open(pdf_path) as pdf:
        full_text = ""
        for page in pdf.pages:
            full_text += (page.extract_text() or "") + "\n"
            for table in page.extract_tables():
                if not table or not table[0]:
                    continue
                head = [_clean(c) for c in table[0]]
                if head[0] == "Nr." and len(head) >= 8:
                    roster_tables.append(table)
                elif head[0] == "Zeit" and "Aktion" in head:
                    event_rows.extend(table[1:])
                elif len(head) == 4 and TIME_RE.match(head[0]):
                    event_rows.extend(table)
                elif head[0] in ("Spielklasse",) or any(_clean(r[0]) == "Endstand" for r in table if r):
                    for r in table:
                        r = [_clean(c) for c in r]
                        if r[0] == "Endstand":
                            m = re.search(r"(\d+):(\d+)\s*\((\d+):(\d+)\)", r[1])
                            if m:
                                result["final"] = (int(m.group(1)), int(m.group(2)))
                                result["ht"] = (int(m.group(3)), int(m.group(4)))
                            elif re.search(r"(\d+):(\d+)", r[1]):
                                m = re.search(r"(\d+):(\d+)", r[1])
                                result["final"] = (int(m.group(1)), int(m.group(2)))
                            if len(r) > 2 and r[2].isdigit():
                                result["spectators"] = int(r[2])
                        elif r[0] == "Spiel/Datum":
                            m = re.match(r"(\d+)", r[1])
                            if m:
                                result["game_no"] = m.group(1)

    m = re.search(r"^Heim: (.+)$", full_text, re.M)
    if m:
        result["home_long"] = m.group(1).strip()
    m = re.search(r"^Gast: (.+)$", full_text, re.M)
    if m:
        result["guest_long"] = m.group(1).strip()

    if len(roster_tables) >= 2:
        result["rosters"]["home"] = _parse_roster(roster_tables[0])
        result["rosters"]["guest"] = _parse_roster(roster_tables[1])
    else:
        result["warnings"].append("Mannschaftslisten nicht gefunden")

    home_c = [norm_name(n) for n in list(home_names) + [result["home_long"]] if n]
    guest_c = [norm_name(n) for n in list(guest_names) + [result["guest_long"]] if n]

    def side_of(team):
        t = norm_name(team)
        if t in home_c:
            return "home"
        if t in guest_c:
            return "guest"
        best_h = max([difflib.SequenceMatcher(None, t, c).ratio() for c in home_c] or [0])
        best_g = max([difflib.SequenceMatcher(None, t, c).ratio() for c in guest_c] or [0])
        if best_h == best_g:
            result["warnings"].append(f"Team nicht zuordenbar: {team}")
            return None
        return "home" if best_h > best_g else "guest"

    seq = 0
    for row in event_rows:
        row = [_clean(c) for c in row] + ["", "", "", ""]
        clock, gtime, score, text = row[0], row[1], row[2], row[3]
        if not TIME_RE.match(clock) or not text:
            continue
        seq += 1
        ev = {"seq": seq, "clock": clock, "game_sec": _mmss(gtime), "home_score": None,
              "guest_score": None, "type": "OTHER", "side": None, "number": None,
              "name": None, "is_official": 0, "text": text}
        ms = re.match(r"^(\d+):(\d+)$", score)
        if ms:
            ev["home_score"], ev["guest_score"] = int(ms.group(1)), int(ms.group(2))

        m = RE_GOAL.match(text) or RE_GOAL_ANON.match(text)
        if m:
            ev["type"] = "SM_GOAL" if m.group("kind") == "7m-Tor" else "GOAL"
        else:
            m = RE_SM_MISS.match(text) or RE_SM_MISS_ANON.match(text) or RE_JERSEY.match(text)
            if m:
                ev["type"] = "JERSEY" if text.startswith("Trikotwechsel") else "SM_MISS"
            else:
                m = RE_OFFICIAL.match(text)
                if m:
                    ev["type"] = _penalty_type(m.group("what"))
                    ev["is_official"] = 1
                    ev["number"] = m.group("nr")
                    ev["side"] = side_of(m.group("team"))
                    m = None
                else:
                    m = RE_PENALTY.match(text)
                    if m:
                        ev["type"] = _penalty_type(m.group("what"))
                    else:
                        mt = RE_TIMEOUT.match(text)
                        if mt:
                            ev["type"] = "TIMEOUT"
                            ev["side"] = side_of(mt.group("team"))
        if m:
            ev["name"] = (m.groupdict().get("name") or "").strip() or None
            ev["number"] = m.group("nr").strip()
            ev["side"] = side_of(m.group("team"))
        result["events"].append(ev)

    # Plausibilitaetspruefungen
    if result["final"] and result["rosters"]["home"]:
        gh = sum(p["goals"] for p in result["rosters"]["home"])
        gg = sum(p["goals"] for p in result["rosters"]["guest"])
        if (gh, gg) != result["final"]:
            result["warnings"].append(
                f"Tore Mannschaftsliste {gh}:{gg} != Endstand {result['final'][0]}:{result['final'][1]}")
    return result


if __name__ == "__main__":
    import json
    import sys
    r = parse_report(sys.argv[1], sys.argv[2:3], sys.argv[3:4])
    print(json.dumps({k: v for k, v in r.items() if k != "events"}, ensure_ascii=False, indent=1))
    for e in r["events"][:8]:
        print(e)
    print(len(r["events"]), "Ereignisse")
