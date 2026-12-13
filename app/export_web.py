"""Exportiert die Datenbank als webapp/data.json fuer die WebApp (Artefakt-Seite).

Aufruf: 4_WebApp_Daten_exportieren.bat   (oder: python app/export_web.py)
Die Seite webapp/index.html liest diese Datei; nach dem Export wird data.json neu veroeffentlicht.
"""
import datetime as dt
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import stats as S  # noqa: E402
from common import ROOT_DIR, connect  # noqa: E402

OUT_DIR = os.path.join(ROOT_DIR, "webapp")
OUT = os.path.join(OUT_DIR, "data.json")


def clean(v):
    """numpy/pandas-Werte in JSON-taugliche Python-Werte umwandeln."""
    if v is None:
        return None
    if hasattr(v, "item"):
        v = v.item()
    if isinstance(v, float):
        if math.isnan(v):
            return None
        return round(v, 2)
    return v


def rows(df, cols):
    return [[clean(r[c]) for c in cols] for _, r in df.iterrows()]


def export_league(con, lg):
    L = int(lg["id"])
    teams = S.teams(con, L)
    ps = S.player_stats(con, L)
    aliases = {}
    for pid, name in con.execute("""SELECT DISTINCT a.player_id, a.name_in_report FROM appearances a
                                    JOIN games g ON g.id=a.game_id WHERE g.league_id=?""", (L,)):
        aliases.setdefault(pid, []).append(name)

    players = []
    for _, r in ps.iterrows():
        pid = int(r.player_id)
        players.append({
            "id": pid, "t": int(r.team_id), "n": r.Name, "nr": r.Nummern, "sp": int(r.Spiele),
            "g": int(r.Tore), "fg": int(r.Feldtore), "sm": int(r["7m Tore"]), "sma": int(r["7m Versuche"]),
            "v": int(r.Verwarnungen), "z": int(r["2-Min"]), "d": int(r.Disq), "mx": int(r["Max. Tore"]),
            "swt": int(r["Spiele mit Tor"]), "ue": int(r["Tore Überzahl"]), "un": int(r["Tore Unterzahl"]),
            "al": sorted(a for a in aliases.get(pid, []) if a != r.Name),
        })

    apps = [list(x) for x in con.execute(
        """SELECT a.player_id, a.game_id, a.number, a.goals, a.sm_goals, a.sm_att, a.warnings, a.twomin,
                  a.disq + a.disq_report FROM appearances a JOIN games g ON g.id=a.game_id
           WHERE g.league_id=?""", (L,))]

    g = S.games(con, L, played_only=False)
    games = [{
        "id": int(r.game_id), "d": r.Datum, "ti": r.Zeit, "no": r["Spiel-Nr"],
        "h": int(r.home_team_id), "a": int(r.guest_team_id),
        "hg": clean(r.home_goals), "ag": clean(r.guest_goals), "hh": clean(r.home_ht), "ah": clean(r.guest_ht),
        "zu": clean(r.Zuschauer), "rep": r.imported_at is not None and r.imported_at == r.imported_at,
        "w": r.Hinweise if isinstance(r.Hinweise, str) else None, "halle": r.Halle,
    } for _, r in g.iterrows()]

    ev = [list(x) for x in con.execute(
        """SELECT e.game_id, e.game_sec, e.home_score, e.guest_score, e.type, e.team_id, e.player_id, e.text,
                  e.man_diff, e.is_official
           FROM events e JOIN games g ON g.id=e.game_id WHERE g.league_id=? ORDER BY e.game_id, e.seq""", (L,))]

    ph = [list(x) for x in con.execute(
        """SELECT p.game_id, p.team_id, p.start_sec, p.end_sec, p.sign, p.max_diff, p.gf, p.ga
           FROM strength_phases p JOIN games g ON g.id=p.game_id WHERE g.league_id=? ORDER BY p.game_id, p.start_sec""",
        (L,))]

    st = S.standings(con, L)
    # Saison-Kennzahlen aus Python (dient der WebApp als Referenz/Pruefung ihrer eigenen Berechnung)
    summary = {}
    for tid in teams.id:
        tid = int(tid)
        sm_, _, _ = S.team_summary(con, L, tid)
        summary[tid] = [[k, clean(v)] for k, v in sm_.items()]

    sma = S.sevenm_against(con, L)
    pen = S.team_penalties(con, L)
    n_rep = sum(1 for x in games if x["rep"])
    return {
        "id": L, "name": lg["name"], "short": lg["short"], "season": lg["season"],
        "updated": lg["last_update"], "nReports": n_rep, "nGames": len(games),
        "teams": [{"id": int(r.id), "n": r["name"], "ln": r.long_name} for _, r in teams.iterrows()],
        "players": players, "apps": apps, "games": games, "ev": ev, "ph": ph,
        "standings": rows(st, ["team_id", "Platz", "Spiele", "S", "U", "N", "Tore", "Diff", "Punkte",
                               "Form (letzte 5)"]),
        "summary": summary,
        "smAgainst": rows(sma, ["team_id", "Spiele", "7m gegen", "7m Gegentore", "gehalten/verworfen",
                                "Abwehrquote %", "7m eigene", "7m eigene Tore", "eigene Quote %"]),
        "penalties": rows(pen, ["team_id", "Spiele", "Verwarnungen Spielerinnen", "2-Min Spielerinnen",
                                "Disq Spielerinnen", "Strafen Offizielle", "Auszeiten", "2-Min/Spiel"]),
    }


def main():
    con = connect()
    lgs = S.leagues(con)
    # Stand = letzte Aktualisierung der Daten (nicht der Exportzeitpunkt): gleiche Daten -> gleiche Datei,
    # dadurch entsteht ohne neue Spiele kein Git-Commit und keine Neuveroeffentlichung
    stamp = con.execute("SELECT value FROM meta WHERE key='last_update'").fetchone()
    data = {"generated": stamp[0] if stamp else dt.datetime.now().isoformat(timespec="seconds"),
            "leagues": [export_league(con, r) for _, r in lgs.iterrows()]}
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    print(f"Exportiert: {OUT} ({os.path.getsize(OUT) / 1024:.0f} KB)")
    if not os.environ.get("GITHUB_ACTIONS"):
        print("Fuer das claude.ai-Artefakt: in Claude \"WebApp-Daten veroeffentlichen\" sagen.")


if __name__ == "__main__":
    main()
