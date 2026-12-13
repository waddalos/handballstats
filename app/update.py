"""Datenbank aktualisieren: Spielplan laden, neue Spielberichte herunterladen, einlesen, PDF loeschen.

Aufruf:  python update.py            -> nur neue Spiele
         python update.py --alle     -> alle Spielberichte neu einlesen
         python update.py --pdf-behalten
"""
import argparse
import datetime as dt
import os
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from common import DB_PATH, PDF_DIR, DATA_DIR, connect, load_leagues, norm_name  # noqa: E402
import h4a  # noqa: E402
from report_parser import parse_report  # noqa: E402


def _to_int(v):
    try:
        return int(str(v).strip())
    except (TypeError, ValueError):
        return None


def _iso_date(d):
    try:
        return dt.datetime.strptime(d.strip(), "%d.%m.%y").date().isoformat()
    except Exception:  # noqa: BLE001
        return None


def get_team(con, league_id, name):
    row = con.execute("SELECT id FROM teams WHERE league_id=? AND name=?", (league_id, name)).fetchone()
    if row:
        return row["id"]
    return con.execute("INSERT INTO teams(league_id, name) VALUES (?,?)", (league_id, name)).lastrowid


def resolve_player(con, team_id, name, game_id):
    """Spielerin anhand Team + Name finden (inkl. bekannter Alias-Namen) oder neu anlegen."""
    nn = norm_name(name)
    row = con.execute("SELECT player_id FROM player_alias WHERE team_id=? AND name_norm=?",
                      (team_id, nn)).fetchone()
    if row:
        pid = row["player_id"]
        clash = con.execute("SELECT 1 FROM appearances WHERE game_id=? AND player_id=?",
                            (game_id, pid)).fetchone()
        if not clash:
            return pid
    pid = con.execute("INSERT INTO players(team_id, name) VALUES (?,?)", (team_id, name)).lastrowid
    con.execute("INSERT OR IGNORE INTO player_alias(team_id, name_norm, player_id) VALUES (?,?,?)",
                (team_id, nn, pid))
    return pid


def upsert_league(con, lg, head):
    con.execute(
        """INSERT INTO leagues(og, cl, name, short, season) VALUES (?,?,?,?,?)
           ON CONFLICT(og, cl) DO UPDATE SET name=excluded.name, short=excluded.short, season=excluded.season""",
        (lg["og"], lg["cl"], head.get("name") or lg.get("name"), head.get("sname"), lg.get("saison")))
    return con.execute("SELECT id FROM leagues WHERE og=? AND cl=?", (lg["og"], lg["cl"])).fetchone()["id"]


def upsert_game(con, league_id, g):
    home = get_team(con, league_id, g["gHomeTeam"].strip())
    guest = get_team(con, league_id, g["gGuestTeam"].strip())
    sgid = str(g.get("sGID") or "0").strip()
    con.execute(
        """INSERT INTO games(id, league_id, game_no, sgid, date, time, home_team_id, guest_team_id,
               home_goals, guest_goals, home_ht, guest_ht, home_points, guest_points, venue, town, comment)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
           ON CONFLICT(id) DO UPDATE SET game_no=excluded.game_no, sgid=excluded.sgid, date=excluded.date,
               time=excluded.time, home_team_id=excluded.home_team_id, guest_team_id=excluded.guest_team_id,
               home_goals=excluded.home_goals, guest_goals=excluded.guest_goals, home_ht=excluded.home_ht,
               guest_ht=excluded.guest_ht, home_points=excluded.home_points, guest_points=excluded.guest_points,
               venue=excluded.venue, town=excluded.town, comment=excluded.comment""",
        (int(g["gID"]), league_id, g.get("gNo"), sgid, _iso_date(g.get("gDate", "")), g.get("gTime"),
         home, guest, _to_int(g.get("gHomeGoals")), _to_int(g.get("gGuestGoals")),
         _to_int(g.get("gHomeGoals_1")), _to_int(g.get("gGuestGoals_1")),
         _to_int(g.get("gHomePoints")), _to_int(g.get("gGuestPoints")),
         g.get("gGymnasiumName"), g.get("gGymnasiumTown"), (g.get("gComment") or "").strip()))


PENALTY_SEC = 120


GAME_SEC = 3600


def compute_strength(con, game_id):
    """Ueber-/Unterzahl aus dem Spielverlauf.

    Jede 2-Minuten-Strafe (auch gegen Offizielle) laesst das Team 120 Sekunden in Unterzahl
    spielen. Eine Disqualifikation ebenso - ausser die Spielerin hat zur selben Sekunde ihre
    (dritte) 2-Minuten-Strafe erhalten, dann zaehlt sie nur einmal. Zwei Zeitstrafen gegen dieselbe
    Person laufen nacheinander (2+2 Minuten), nicht gleichzeitig.

    Ergebnis: man_diff bei jedem Tor (Sicht der Torschuetzinnen-Mannschaft) und die Tabelle
    strength_phases (zusammenhaengende Phasen mit Ueber- bzw. Unterzahl je Team, mit Toren darin).
    """
    evs = con.execute("""SELECT id, game_sec, type, team_id, number, is_official FROM events
                         WHERE game_id=? ORDER BY seq""", (game_id,)).fetchall()
    g = con.execute("SELECT home_team_id, guest_team_id FROM games WHERE id=?", (game_id,)).fetchone()
    home, guest = g[0], g[1]
    pen = {home: [], guest: []}          # (start, end)
    busy = {}                            # Person -> Ende ihrer laufenden Strafe
    # Disqualifikation mit gleichzeitiger (dritter) 2-Min-Strafe zaehlt nur einmal - egal in welcher Reihenfolge
    twomin_at = {(e["team_id"], e["number"], e["is_official"], e["game_sec"]) for e in evs if e["type"] == "TWOMIN"}
    goals = []                           # (sec, team, man_diff aus Sicht der Werfenden)

    def out(tid, sec):
        return sum(1 for a, b in pen[tid] if a <= sec < b)

    for e in evs:
        sec, typ, tid = e["game_sec"], e["type"], e["team_id"]
        if sec is None or tid not in pen:
            continue
        key = (tid, e["number"], e["is_official"])
        if typ == "TWOMIN" or (typ == "DISQ" and key + (sec,) not in twomin_at):
            start = max(sec, busy.get(key, sec)) if e["number"] else sec
            pen[tid].append((start, start + PENALTY_SEC))
            busy[key] = start + PENALTY_SEC
        elif typ in ("GOAL", "SM_GOAL"):
            opp = guest if tid == home else home
            md = out(opp, sec) - out(tid, sec)
            con.execute("UPDATE events SET man_diff=? WHERE id=?", (md, e["id"]))
            goals.append((sec, tid, md))

    # Phasen: Differenz (Sicht Heim) ist stueckweise konstant zwischen Strafbeginn/-ende
    con.execute("DELETE FROM strength_phases WHERE game_id=?", (game_id,))
    last = max([GAME_SEC] + [e["game_sec"] for e in evs if e["game_sec"] is not None])
    cuts = sorted({0, last} | {min(x, last) for t in pen for p in pen[t] for x in p})
    phases = []                          # [start, end, sign, max_diff] Sicht Heim
    for a, b in zip(cuts, cuts[1:]):
        if b <= a:
            continue
        d = out(guest, a) - out(home, a)
        sg = (d > 0) - (d < 0)
        if phases and phases[-1][1] == a and phases[-1][2] == sg:
            phases[-1][1] = b
            phases[-1][3] = max(phases[-1][3], abs(d))
        else:
            phases.append([a, b, sg, abs(d)])
    for a, b, sg, mx in phases:
        if not sg:
            continue
        hg = gg = 0
        for sec, tid, md in goals:
            # Tor gehoert zur Phase, wenn Zeitpunkt und Vorzeichen (Sicht Heim) passen
            mdh = md if tid == home else -md
            if a <= sec <= b and (mdh > 0) - (mdh < 0) == sg:
                if tid == home:
                    hg += 1
                else:
                    gg += 1
        con.execute("INSERT INTO strength_phases VALUES (?,?,?,?,?,?,?,?)", (game_id, home, a, b, sg, mx, hg, gg))
        con.execute("INSERT INTO strength_phases VALUES (?,?,?,?,?,?,?,?)", (game_id, guest, a, b, -sg, mx, gg, hg))


def backfill_strength(con, log=print, force=False):
    if force:
        todo = [r[0] for r in con.execute("SELECT DISTINCT game_id FROM events")]
    else:
        todo = [r[0] for r in con.execute("""
            SELECT DISTINCT game_id FROM events WHERE type IN ('GOAL','SM_GOAL') AND man_diff IS NULL
            UNION SELECT DISTINCT e.game_id FROM events e WHERE e.type IN ('TWOMIN','DISQ')
              AND NOT EXISTS (SELECT 1 FROM strength_phases p WHERE p.game_id=e.game_id)""")]
    if todo:
        log(f"Berechne Über-/Unterzahl für {len(todo)} Spiel(e) ...")
        for gid in todo:
            compute_strength(con, gid)
        con.commit()


def import_game(con, game, rep):
    gid = game["id"]
    con.execute("DELETE FROM events WHERE game_id=?", (gid,))
    con.execute("DELETE FROM appearances WHERE game_id=?", (gid,))
    team_of = {"home": game["home_team_id"], "guest": game["guest_team_id"]}
    for side in ("home", "guest"):
        long_name = rep.get(f"{side}_long")
        if long_name:
            con.execute("UPDATE teams SET long_name=? WHERE id=?", (long_name, team_of[side]))

    # 7m-Versuche aus dem Spielverlauf (Fallback, falls die Liste keine 7m-Angabe hat)
    ev_sm = {}
    for e in rep["events"]:
        if e["type"] in ("SM_GOAL", "SM_MISS") and e["side"]:
            k = (e["side"], e["number"])
            a, g = ev_sm.get(k, (0, 0))
            ev_sm[k] = (a + 1, g + (e["type"] == "SM_GOAL"))

    number_map, name_map = {}, {}
    for side in ("home", "guest"):
        tid = team_of[side]
        for p in rep["rosters"][side]:
            pid = resolve_player(con, tid, p["name"], gid)
            number_map[(side, p["number"])] = pid
            name_map[(side, norm_name(p["name"]))] = pid
            sm_att, sm_goals = p["sm_att"], p["sm_goals"]
            if sm_att == 0 and (side, p["number"]) in ev_sm:
                sm_att, sm_goals = ev_sm[(side, p["number"])]
            con.execute(
                """INSERT OR REPLACE INTO appearances(game_id, team_id, player_id, number, name_in_report,
                       goals, sm_att, sm_goals, warnings, twomin, disq, disq_report)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                (gid, tid, pid, p["number"], p["name"], p["goals"], sm_att, sm_goals,
                 p["warnings"], p["twomin"], p["disq"], p["disq_report"]))

    # Spielerinnen, die im Verlauf vorkommen, aber nicht in der Mannschaftsliste stehen
    # (z. B. "Tor durch Spieler 18, ...") -> eigene Zeile, Werte aus dem Spielverlauf.
    extra = {}
    person_types = ("GOAL", "SM_GOAL", "SM_MISS", "WARNING", "TWOMIN", "DISQ")
    for e in rep["events"]:
        if e["is_official"] or not e["side"] or e["type"] not in person_types:
            continue
        key_name = (e["side"], norm_name(e["name"])) if e["name"] else None
        key = key_name or (e["side"], "#" + str(e["number"]))
        if key not in extra and ((key_name and key_name in name_map) or
                                 (not key_name and (e["side"], e["number"]) in number_map)):
            continue
        if key not in extra:
            label = e["name"] or f"Unbekannt Nr. {e['number']}"
            pid = resolve_player(con, team_of[e["side"]], label, gid)
            extra[key] = {"pid": pid, "side": e["side"], "number": e["number"], "name": label,
                          "goals": 0, "sm_att": 0, "sm_goals": 0, "warnings": 0, "twomin": 0, "disq": 0}
            if e["name"]:
                name_map[key] = pid
            else:
                number_map.setdefault((e["side"], e["number"]), pid)
        x = extra[key]
        t = e["type"]
        x["goals"] += t in ("GOAL", "SM_GOAL")
        x["sm_att"] += t in ("SM_GOAL", "SM_MISS")
        x["sm_goals"] += t == "SM_GOAL"
        x["warnings"] += t == "WARNING"
        x["twomin"] += t == "TWOMIN"
        x["disq"] += t == "DISQ"
    for x in extra.values():
        con.execute(
            """INSERT OR REPLACE INTO appearances(game_id, team_id, player_id, number, name_in_report,
                   goals, sm_att, sm_goals, warnings, twomin, disq, disq_report)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,0)""",
            (gid, team_of[x["side"]], x["pid"], x["number"], x["name"], x["goals"], x["sm_att"],
             x["sm_goals"], x["warnings"], min(x["twomin"], 3), x["disq"]))

    for e in rep["events"]:
        tid = team_of.get(e["side"]) if e["side"] else None
        pid = None
        if not e["is_official"] and e["side"]:
            if e["name"]:
                pid = name_map.get((e["side"], norm_name(e["name"])))
            if pid is None:
                pid = number_map.get((e["side"], e["number"]))
        con.execute(
            """INSERT INTO events(game_id, seq, clock, game_sec, home_score, guest_score, type, team_id,
                   number, player_id, is_official, text) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
            (gid, e["seq"], e["clock"], e["game_sec"], e["home_score"], e["guest_score"], e["type"],
             tid, e["number"], pid, e["is_official"], e["text"]))

    compute_strength(con, gid)

    warnings = [w for w in rep["warnings"] if not w.startswith("Tore Mannschaftsliste")]
    if rep["final"]:
        sums = {r["team_id"]: r["g"] for r in con.execute(
            "SELECT team_id, SUM(goals) g FROM appearances WHERE game_id=? GROUP BY team_id", (gid,))}
        ah, ag = sums.get(team_of["home"], 0), sums.get(team_of["guest"], 0)
        if (ah, ag) != tuple(rep["final"]):
            warnings.append(f"Spielerinnen-Tore {ah}:{ag} != Endstand {rep['final'][0]}:{rep['final'][1]} "
                            "(Spielbericht unvollstaendig)")
    upd = {"imported_at": dt.datetime.now().isoformat(timespec="seconds"),
           "import_warnings": "; ".join(warnings) or None,
           "spectators": rep.get("spectators")}
    if rep.get("final") and game["home_goals"] is None:
        upd["home_goals"], upd["guest_goals"] = rep["final"]
    if rep.get("ht") and game["home_ht"] is None:
        upd["home_ht"], upd["guest_ht"] = rep["ht"]
    sets = ", ".join(f"{k}=?" for k in upd)
    con.execute(f"UPDATE games SET {sets} WHERE id=?", (*upd.values(), gid))
    return warnings


SEASON_DONE_DAYS = 7


def games_fingerprint(con):
    """Pruefsumme ueber Spielplan, Ergebnisse und importierte Berichte (ohne Zeitstempel der Abfrage)."""
    import hashlib
    h = hashlib.sha1()
    for row in con.execute("SELECT * FROM games ORDER BY id"):
        h.update(repr(tuple(row)).encode())
    for t in ("events", "strength_phases", "appearances", "players", "player_alias"):
        h.update(repr(con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]).encode())
    return h.hexdigest()


def season_finished(con, lg):
    """Vergangene Saison bereits vollstaendig in der Datenbank?

    Ja, wenn die Liga schon importiert ist und die letzte Aktualisierung mindestens
    SEASON_DONE_DAYS Tage nach dem letzten Spieltag lag - danach aendert sich nichts mehr.
    """
    row = con.execute("SELECT id, last_update FROM leagues WHERE og=? AND cl=?", (lg["og"], lg["cl"])).fetchone()
    if row is None or not row["last_update"]:
        return False
    last_game = con.execute("SELECT MAX(date) FROM games WHERE league_id=?", (row["id"],)).fetchone()[0]
    if not last_game:
        return False
    done = dt.date.fromisoformat(last_game) + dt.timedelta(days=SEASON_DONE_DAYS)
    return dt.date.fromisoformat(row["last_update"][:10]) >= done


def run_update(log=print, full=False, keep_pdfs=False, past=False):
    """Aktualisiert die Ligen aus ligen.json.

    Nur die aktuelle Saison (die neueste in ligen.json) wird jedes Mal abgefragt. Ligen frueherer
    Saisons werden einmal vollstaendig importiert und danach uebersprungen (past=True erzwingt es).
    """
    con = connect()
    os.makedirs(PDF_DIR, exist_ok=True)
    total_new = 0
    before = games_fingerprint(con)
    leagues = [lg for lg in load_leagues() if lg.get("aktiv", True)]
    # Sicherung des unveraenderten Stands: gibt es nichts Neues, wird sie am Ende zurueckgelegt, damit die
    # Datenbank-Datei byte-gleich bleibt (kein Git-Commit, keine Neuveroeffentlichung nur wegen Zeitstempeln)
    finished_before = [season_finished(con, lg) for lg in leagues]
    snapshot = DB_PATH[:-3] + "_backup_lauf.db"
    con.close()
    shutil.copyfile(DB_PATH, snapshot)
    con = connect()
    current = max((lg.get("saison", "") for lg in leagues), default="")
    for lg in leagues:
        if not past and lg.get("saison", "") < current and season_finished(con, lg):
            log(f"Liga: {lg.get('name')} {lg.get('saison', '')} - abgeschlossene Saison, bereits vollständig "
                "gespeichert (wird nicht mehr abgefragt).")
            continue
        log(f"Liga: {lg.get('name')} {lg.get('saison', '')} - lade Spielplan ...")
        data = h4a.fetch_league(lg["og"], lg["cl"])
        league_id = upsert_league(con, lg, data["head"])
        for g in data["games"]:
            upsert_game(con, league_id, g)
        con.commit()
        log(f"  {len(data['games'])} Spiele im Spielplan.")

        cond = "" if full else "AND imported_at IS NULL"
        pending = con.execute(
            f"""SELECT g.*, th.name AS home_name, tg.name AS guest_name FROM games g
                JOIN teams th ON th.id=g.home_team_id JOIN teams tg ON tg.id=g.guest_team_id
                WHERE g.league_id=? AND g.sgid NOT IN ('', '0') {cond} ORDER BY g.date, g.time""",
            (league_id,)).fetchall()
        log(f"  {len(pending)} Spielbericht(e) einzulesen.")
        for i, game in enumerate(pending, 1):
            label = f"{game['date']} {game['home_name']} - {game['guest_name']} (Nr. {game['game_no']})"
            path = os.path.join(PDF_DIR, f"{game['date']}_{game['game_no']}.pdf")
            try:
                h4a.download_report(game["sgid"], path)
                rep = parse_report(path, [game["home_name"]], [game["guest_name"]])
                warnings = import_game(con, game, rep)
                con.commit()
                total_new += 1
                log(f"  [{i}/{len(pending)}] OK  {label}" + (f"  HINWEIS: {'; '.join(warnings)}" if warnings else ""))
            except Exception as e:  # noqa: BLE001
                con.rollback()
                log(f"  [{i}/{len(pending)}] FEHLER {label}: {e}")
            finally:
                if not keep_pdfs and os.path.exists(path):
                    os.remove(path)
            time.sleep(0.3)
        con.execute("UPDATE leagues SET last_update=? WHERE id=?",
                    (dt.datetime.now().isoformat(timespec="seconds"), league_id))
        con.commit()
    backfill_strength(con, log)
    con.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('last_update', ?)",
                (dt.datetime.now().isoformat(timespec="seconds"),))
    con.commit()
    changed = games_fingerprint(con) != before
    # Saison gerade abgeschlossen? Dann den Zeitstempel behalten (sonst wuerde sie weiter abgefragt).
    finished_now = [season_finished(con, lg) for lg in leagues] != finished_before
    con.close()
    if changed or finished_now:
        log(f"Fertig. {total_new} Spielbericht(e) eingelesen.")
    else:
        shutil.copyfile(snapshot, DB_PATH)
        log("Fertig. Keine neuen Spiele, Ergebnisse oder Spielberichte - Datenbank unverändert.")
    os.remove(snapshot)
    # Fuer die GitHub Action: nur bei echten Aenderungen speichern/veroeffentlichen
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a", encoding="utf-8") as f:
            f.write("changed=1\n" if changed or finished_now else "changed=0\n")
    return total_new


def main():
    ap = argparse.ArgumentParser(description="Handball-Datenbank aktualisieren")
    ap.add_argument("--alle", action="store_true", help="alle Spielberichte neu einlesen")
    ap.add_argument("--pdf-behalten", action="store_true", help="PDFs in data/berichte behalten")
    ap.add_argument("--vorsaison", action="store_true",
                    help="auch abgeschlossene Saisons erneut abfragen (normalerweise nicht noetig)")
    args = ap.parse_args()
    os.makedirs(DATA_DIR, exist_ok=True)
    logfile = open(os.path.join(DATA_DIR, "update.log"), "a", encoding="utf-8")

    def log(msg):
        print(msg, flush=True)
        logfile.write(f"{dt.datetime.now():%Y-%m-%d %H:%M:%S} {msg}\n")

    try:
        run_update(log, full=args.alle, keep_pdfs=args.pdf_behalten, past=args.vorsaison)
    except Exception as e:  # noqa: BLE001
        log(f"FEHLER: {e}")
        sys.exit(1)
    finally:
        logfile.close()


if __name__ == "__main__":
    main()
