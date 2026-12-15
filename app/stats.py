"""Auswertungen (lesend) und Verwaltung (Spielerinnen zusammenfuehren)."""
import difflib

import pandas as pd

from common import norm_name

SEGMENTS = ["0-10", "10-20", "20-30", "30-40", "40-50", "50-60"]


def q(con, sql, params=()):
    return pd.read_sql_query(sql, con, params=params)


def leagues(con):
    return q(con, "SELECT * FROM leagues ORDER BY season DESC, name")


def teams(con, league_id):
    return q(con, "SELECT id, name, COALESCE(long_name, name) AS long_name FROM teams "
                  "WHERE league_id=? ORDER BY name", (league_id,))


# ---------------------------------------------------------------- Spielerinnen
def _pairs_sql(pairs):
    """(spiel, team)-Paare als SQL-Bedingung."""
    return ("(a.game_id, a.team_id) IN (VALUES " + ",".join(["(?,?)"] * len(pairs)) + ")",
            [int(x) for p in pairs for x in p])


def player_stats(con, league_id=None, team_id=None, pairs=None):
    """Statistik je Spielerin. pairs = [(spiel_id, team_id), ...] schraenkt auf bestimmte Spiele ein
    (einzelnes Spiel, direkte Begegnungen)."""
    sql = """
    SELECT p.id AS player_id, p.name AS Name, t.name AS Team, t.id AS team_id,
           COUNT(*) AS Spiele,
           SUM(a.goals) AS Tore,
           SUM(a.goals) - SUM(a.sm_goals) AS Feldtore,
           SUM(a.sm_goals) AS "7m Tore",
           SUM(a.sm_att) AS "7m Versuche",
           SUM(COALESCE(x.ue, 0)) AS "Tore Überzahl",
           SUM(COALESCE(x.un, 0)) AS "Tore Unterzahl",
           SUM(a.warnings) AS Verwarnungen,
           SUM(a.twomin) AS "2-Min",
           SUM(a.disq) + SUM(a.disq_report) AS Disq,
           SUM(CASE WHEN a.goals > 0 THEN 1 ELSE 0 END) AS "Spiele mit Tor",
           MAX(a.goals) AS "Max. Tore",
           GROUP_CONCAT(DISTINCT a.number) AS Nummern
    FROM appearances a
    JOIN players p ON p.id = a.player_id
    JOIN teams t ON t.id = a.team_id
    JOIN games g ON g.id = a.game_id
    LEFT JOIN (SELECT player_id, game_id, SUM(man_diff > 0) AS ue, SUM(man_diff < 0) AS un
               FROM events WHERE type IN ('GOAL','SM_GOAL') AND player_id IS NOT NULL
               GROUP BY player_id, game_id) x ON x.player_id = a.player_id AND x.game_id = a.game_id
    WHERE {flt}
    GROUP BY p.id
    """
    where, params = ["1=1"], []
    if league_id:
        where.append("g.league_id = ?")
        params.append(league_id)
    if team_id:
        where.append("a.team_id = ?")
        params.append(team_id)
    if pairs is not None:
        if not pairs:
            return pd.DataFrame()
        s, p = _pairs_sql(pairs)
        where.append(s)
        params += p
    df = q(con, sql.format(flt=" AND ".join(where)), params)
    if df.empty:
        return df
    df["Nummern"] = df["Nummern"].apply(lambda s: _nums((s or "").split(",")))
    return _derive(df)


def _nums(items):
    return ", ".join(sorted({x.strip() for x in items if x and x.strip()}, key=lambda x: (len(x), x)))


def min_nr(s):
    """Kleinste Trikotnummer aus "4, 13" (numerisch), None wenn keine."""
    nums = [int(x) for x in str(s or "").replace(" ", "").split(",") if x.isdigit()]
    return min(nums) if nums else None


def kader_csv(con, league_id, team_a, team_b):
    """Kaderlisten zweier Teams (Saison der Liga) fuer den Hallensprecher: Nr + Name je Team,
    nach Nummer sortiert, nebeneinander. Liefert CSV-Bytes (Semikolon, UTF-8 mit BOM fuer Excel)."""
    ps = merge_by_name(player_stats(con, league_id))
    names = dict(con.execute("SELECT id, name FROM teams WHERE id IN (?, ?)", (team_a, team_b)).fetchall())
    cols = {}
    for t in (team_a, team_b):
        d = ps[(ps.team_id == t) & ~ps.Name.str.startswith("Unbekannt")].copy()
        d["Nr"] = d.Nummern.map(min_nr)
        d = d.sort_values(["Nr", "Name"], na_position="last")
        cols[f"Nummer {names[t]}"] = [("" if pd.isna(x) else str(int(x))) for x in d.Nr]
        cols[f"Name {names[t]}"] = list(d.Name)
    n = max(len(v) for v in cols.values())
    out = pd.DataFrame({k: v + [""] * (n - len(v)) for k, v in cols.items()})
    return out.to_csv(index=False, sep=";", lineterminator="\r\n").encode("utf-8-sig")


def _derive(df):
    df["7m Fehlwürfe"] = df["7m Versuche"] - df["7m Tore"]
    df["7m Treffer/Versuche"] = df.apply(
        lambda r: f"{int(r['7m Tore'])}/{int(r['7m Versuche'])}" if r["7m Versuche"] else "–", axis=1)
    df["7m Quote %"] = (df["7m Tore"] / df["7m Versuche"].where(df["7m Versuche"] > 0) * 100).round(1)
    df["Tore/Spiel"] = (df["Tore"] / df["Spiele"]).round(2)
    return df


_SUM_COLS = ["Spiele", "Tore", "Feldtore", "7m Tore", "7m Versuche", "Tore Überzahl", "Tore Unterzahl",
             "Verwarnungen", "2-Min", "Disq", "Spiele mit Tor"]


def merge_by_name(ps):
    """Dieselbe Spielerin aus verschiedenen Saisons (eigene Spieler-ID je Liga) per Name zusammenfassen."""
    if ps.empty or not ps.Name.str.lower().duplicated().any():
        return ps
    agg = {c: "sum" for c in _SUM_COLS}
    agg.update({"Max. Tore": "max", "player_id": "first", "Name": "first", "Team": "first", "team_id": "first",
                "Nummern": lambda s: _nums(", ".join(s).split(","))})
    df = ps.groupby(ps.Name.str.lower(), sort=False).agg(agg).reset_index(drop=True)
    return _derive(df)


def scorer_table(df, sort_col="Tore"):
    d = df.sort_values([sort_col, "Spiele"], ascending=[False, True]).copy()
    d.insert(0, "Platz", d[sort_col].rank(method="min", ascending=False).astype(int))
    return d


def player_games(con, player_id):
    return q(con, """
        SELECT g.date AS Datum, g.id AS game_id,
               CASE WHEN g.home_team_id = a.team_id THEN 'H' ELSE 'A' END AS "H/A",
               CASE WHEN g.home_team_id = a.team_id THEN tg.name ELSE th.name END AS Gegner,
               g.home_goals || ':' || g.guest_goals AS Ergebnis,
               a.number AS Nr, a.name_in_report AS "Name im Bericht",
               a.goals AS Tore, a.sm_goals AS "7m Tore", a.sm_att AS "7m Versuche",
               a.warnings AS Verw, a.twomin AS "2-Min", a.disq + a.disq_report AS Disq
        FROM appearances a JOIN games g ON g.id = a.game_id
        JOIN teams th ON th.id = g.home_team_id JOIN teams tg ON tg.id = g.guest_team_id
        WHERE a.player_id = ? ORDER BY g.date""", (player_id,))


def player_season(con, league_id, team_id, player_id):
    """Alle Spiele des Teams mit Spielbericht, mit den Toren der Spielerin (leer = nicht im Spielbericht)."""
    g = games(con, league_id)
    g = g[g.imported_at.notna() & ((g.home_team_id == team_id) | (g.guest_team_id == team_id))]
    home = g.home_team_id == team_id
    out = pd.DataFrame({"game_id": g.game_id, "Datum": g.Datum.str[8:10] + "." + g.Datum.str[5:7] + ".",
                        "Gegner": g.Gast.where(home, g.Heim), "Ort": home.map({True: "Heim", False: "Auswärts"}),
                        "Ergebnis": g.Ergebnis})
    pg = player_games(con, player_id)[["game_id", "Tore", "7m Tore", "7m Versuche"]]
    out = out.merge(pg, on="game_id", how="left")
    out["Gesamt"], out["7m"] = out["Tore"], out["7m Tore"]
    out["Feld"] = out["Tore"] - out["7m Tore"]
    out["7m T/V"] = [f"{int(t)}/{int(v)}" if pd.notna(v) and v else "–"
                     for t, v in zip(out["7m Tore"], out["7m Versuche"])]
    n = out.groupby("Datum").cumcount()  # zwei Spiele am selben Tag bleiben getrennte Punkte
    out["Spiel"] = [d + " " * i for d, i in zip(out["Datum"], n)]
    return out.drop(columns=["Tore", "7m Tore", "7m Versuche"])


def player_goal_minutes(con, player_id):
    df = q(con, """SELECT game_sec, type FROM events WHERE player_id=? AND type IN ('GOAL','SM_GOAL')
                   AND game_sec IS NOT NULL""", (player_id,))
    return _segment(df)


def player_aliases(con, player_id):
    return [r[0] for r in con.execute(
        "SELECT DISTINCT name_in_report FROM appearances WHERE player_id=? ORDER BY 1", (player_id,))]


# ---------------------------------------------------------------- Spiele / Tabelle
def games(con, league_id, played_only=True):
    df = q(con, """
        SELECT g.id AS game_id, g.date AS Datum, g.time AS Zeit, g.game_no AS "Spiel-Nr",
               th.name AS Heim, tg.name AS Gast, g.home_team_id, g.guest_team_id,
               g.home_goals, g.guest_goals, g.home_ht, g.guest_ht, g.home_points, g.guest_points,
               g.spectators AS Zuschauer, g.imported_at, g.import_warnings AS Hinweise, g.venue AS Halle
        FROM games g JOIN teams th ON th.id = g.home_team_id JOIN teams tg ON tg.id = g.guest_team_id
        WHERE g.league_id = ? ORDER BY g.date, g.time""", (league_id,))
    if played_only:
        df = df[df["home_goals"].notna()]
    df["Ergebnis"] = df.apply(lambda r: f"{int(r.home_goals)}:{int(r.guest_goals)}"
                              if pd.notna(r.home_goals) else "", axis=1)
    df["Halbzeit"] = df.apply(lambda r: f"{int(r.home_ht)}:{int(r.guest_ht)}"
                              if pd.notna(r.home_ht) else "", axis=1)
    return df


def _team_rows(gdf):
    """Spiele aus Sicht jedes Teams (eine Zeile je Team und Spiel)."""
    rows = []
    for r in gdf.itertuples():
        if pd.isna(r.home_goals):
            continue
        for side in ("home", "guest"):
            own = side == "home"
            rows.append({
                "game_id": r.game_id, "Datum": r.Datum,
                "team_id": r.home_team_id if own else r.guest_team_id,
                "opp_id": r.guest_team_id if own else r.home_team_id,
                "Gegner": r.Gast if own else r.Heim, "H/A": "H" if own else "A",
                "gf": r.home_goals if own else r.guest_goals,
                "ga": r.guest_goals if own else r.home_goals,
                "gf_ht": r.home_ht if own else r.guest_ht,
                "ga_ht": r.guest_ht if own else r.home_ht,
                "pts": (r.home_points if own else r.guest_points),
            })
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    df["pts"] = df["pts"].fillna(0)
    df["res"] = df.apply(lambda x: "S" if x.gf > x.ga else ("N" if x.gf < x.ga else "U"), axis=1)
    return df


def standings(con, league_id):
    gdf = games(con, league_id)
    tr = _team_rows(gdf)
    tdf = teams(con, league_id)
    if tr.empty:
        return pd.DataFrame()
    agg = tr.groupby("team_id").agg(Spiele=("game_id", "count"),
                                    S=("res", lambda s: (s == "S").sum()),
                                    U=("res", lambda s: (s == "U").sum()),
                                    N=("res", lambda s: (s == "N").sum()),
                                    Tore=("gf", "sum"), Gegentore=("ga", "sum"),
                                    Punkte=("pts", "sum")).reset_index()
    agg["Minuspunkte"] = agg["Spiele"] * 2 - agg["Punkte"]
    agg["Diff"] = agg["Tore"] - agg["Gegentore"]
    agg = agg.merge(tdf[["id", "name"]], left_on="team_id", right_on="id").rename(columns={"name": "Team"})
    agg = agg.sort_values(["Punkte", "Minuspunkte", "Diff", "Tore"], ascending=[False, True, False, False])
    agg.insert(0, "Platz", range(1, len(agg) + 1))
    form = tr.sort_values("Datum").groupby("team_id")["res"].apply(lambda s: " ".join(s.tail(5)))
    agg["Form (letzte 5)"] = agg["team_id"].map(form)
    for c in ["Spiele", "S", "U", "N", "Tore", "Gegentore", "Punkte", "Minuspunkte", "Diff"]:
        agg[c] = agg[c].astype(int)
    agg["Punkte"] = agg["Punkte"].astype(str) + ":" + agg["Minuspunkte"].astype(str)
    agg["Tore"] = agg["Tore"].astype(str) + ":" + agg["Gegentore"].astype(str)
    return agg[["Platz", "Team", "Spiele", "S", "U", "N", "Tore", "Diff", "Punkte", "Form (letzte 5)", "team_id"]]


def game_detail(con, game_id):
    roster = q(con, """SELECT a.team_id, a.number AS Nr, p.name AS Name, a.goals AS Tore,
                              a.sm_goals || '/' || a.sm_att AS "7m T/V", a.warnings AS Verw,
                              a.twomin AS "2-Min", a.disq + a.disq_report AS Disq
                       FROM appearances a JOIN players p ON p.id = a.player_id
                       WHERE a.game_id = ? ORDER BY CAST(a.number AS INTEGER)""", (game_id,))
    ev = q(con, """SELECT e.clock AS Uhrzeit, printf('%02d:%02d', e.game_sec/60, e.game_sec%60) AS Spielzeit,
                          CASE WHEN e.home_score IS NULL THEN '' ELSE e.home_score || ':' || e.guest_score END
                              AS Stand, e.text AS Aktion
                   FROM events e WHERE e.game_id = ? ORDER BY e.seq""", (game_id,))
    return roster, ev


# ---------------------------------------------------------------- Zeitabschnitte
def _segment(df):
    if df.empty:
        return pd.Series(0, index=SEGMENTS)
    seg = (df["game_sec"] // 600).clip(upper=5).astype(int).map(lambda i: SEGMENTS[i])
    return seg.value_counts().reindex(SEGMENTS, fill_value=0)


def team_segments(con, team_id):
    """Tore / Gegentore je 10-Minuten-Abschnitt (Summe ueber alle Spiele mit Spielverlauf)."""
    gf = q(con, "SELECT game_sec FROM events WHERE team_id=? AND type IN ('GOAL','SM_GOAL') "
                "AND game_sec IS NOT NULL", (team_id,))
    ga = q(con, """SELECT e.game_sec FROM events e JOIN games g ON g.id = e.game_id
                   WHERE (g.home_team_id=? OR g.guest_team_id=?) AND e.team_id != ?
                   AND e.type IN ('GOAL','SM_GOAL') AND e.game_sec IS NOT NULL""", (team_id, team_id, team_id))
    n = con.execute("SELECT COUNT(DISTINCT e.game_id) FROM events e JOIN games g ON g.id=e.game_id "
                    "WHERE g.home_team_id=? OR g.guest_team_id=?", (team_id, team_id)).fetchone()[0] or 1
    return pd.DataFrame({"Abschnitt": SEGMENTS, "Tore": (_segment(gf) / n).round(2).values,
                         "Gegentore": (_segment(ga) / n).round(2).values})


# ---------------------------------------------------------------- 7m-Abwehr / Torhueterinnen
def sevenm_against(con, league_id):
    """Gegnerische 7m je Team: wie viele wurden gehalten/verworfen."""
    df = q(con, """
        SELECT t.id AS team_id, t.name AS Team,
               SUM(a.sm_att) AS "7m gegen", SUM(a.sm_goals) AS "7m Gegentore",
               SUM(a.sm_att) - SUM(a.sm_goals) AS "gehalten/verworfen"
        FROM teams t
        JOIN games g ON (g.home_team_id = t.id OR g.guest_team_id = t.id) AND g.imported_at IS NOT NULL
        JOIN appearances a ON a.game_id = g.id AND a.team_id != t.id
        WHERE t.league_id = ? GROUP BY t.id""", (league_id,))
    own = q(con, """SELECT a.team_id, SUM(a.sm_att) AS "7m eigene", SUM(a.sm_goals) AS "7m eigene Tore"
                    FROM appearances a JOIN games g ON g.id=a.game_id WHERE g.league_id=? GROUP BY a.team_id""",
            (league_id,))
    df = df.merge(own, on="team_id", how="left")
    df["Abwehrquote %"] = (df["gehalten/verworfen"] / df["7m gegen"].where(df["7m gegen"] > 0) * 100).round(1)
    df["eigene Quote %"] = (df["7m eigene Tore"] / df["7m eigene"].where(df["7m eigene"] > 0) * 100).round(1)
    n = q(con, """SELECT t.id AS team_id, COUNT(*) AS Spiele FROM teams t JOIN games g
                  ON (g.home_team_id=t.id OR g.guest_team_id=t.id) AND g.imported_at IS NOT NULL
                  WHERE t.league_id=? GROUP BY t.id""", (league_id,))
    df = df.merge(n, on="team_id", how="left")
    df["7m gegen/Spiel"] = (df["7m gegen"] / df["Spiele"]).round(2)
    return df.sort_values("Abwehrquote %", ascending=False)


def sevenm_against_games(con, team_id):
    return q(con, """
        SELECT g.date AS Datum, CASE WHEN g.home_team_id=? THEN tg.name ELSE th.name END AS Gegner,
               SUM(a.sm_att) AS "7m gegen", SUM(a.sm_goals) AS "7m Gegentore",
               SUM(a.sm_att) - SUM(a.sm_goals) AS "gehalten/verworfen"
        FROM games g JOIN appearances a ON a.game_id=g.id AND a.team_id != ?
        JOIN teams th ON th.id=g.home_team_id JOIN teams tg ON tg.id=g.guest_team_id
        WHERE (g.home_team_id=? OR g.guest_team_id=?) GROUP BY g.id ORDER BY g.date""",
             (team_id, team_id, team_id, team_id))


def sevenm_miss_events(con, team_id):
    """Verworfene gegnerische 7m mit Spielzeit und Schuetzin."""
    return q(con, """
        SELECT g.date AS Datum, printf('%02d:%02d', e.game_sec/60, e.game_sec%60) AS Spielzeit,
               e.text AS Aktion
        FROM events e JOIN games g ON g.id=e.game_id
        WHERE (g.home_team_id=? OR g.guest_team_id=?) AND e.team_id != ? AND e.type='SM_MISS'
        ORDER BY g.date, e.seq""", (team_id, team_id, team_id))


# ---------------------------------------------------------------- Strafen
def team_penalties(con, league_id):
    df = q(con, """
        SELECT t.id AS team_id, t.name AS Team,
               SUM(e.type='WARNING' AND e.is_official=0) AS "Verwarnungen Spielerinnen",
               SUM(e.type='TWOMIN' AND e.is_official=0) AS "2-Min Spielerinnen",
               SUM(e.type='DISQ' AND e.is_official=0) AS "Disq Spielerinnen",
               SUM(e.type IN ('WARNING','TWOMIN','DISQ') AND e.is_official=1) AS "Strafen Offizielle",
               SUM(e.type='TIMEOUT') AS Auszeiten
        FROM teams t LEFT JOIN events e ON e.team_id = t.id
        WHERE t.league_id = ? GROUP BY t.id""", (league_id,))
    n = q(con, """SELECT t.id AS team_id, COUNT(*) AS Spiele FROM teams t JOIN games g
                  ON (g.home_team_id=t.id OR g.guest_team_id=t.id) AND g.imported_at IS NOT NULL
                  WHERE t.league_id=? GROUP BY t.id""", (league_id,))
    df = df.merge(n, on="team_id", how="left")
    df["2-Min/Spiel"] = (df["2-Min Spielerinnen"] / df["Spiele"]).round(2)
    return df.sort_values("2-Min Spielerinnen", ascending=False)


# ---------------------------------------------------------------- Team-Profil (Saison / Spiel / Begegnungen)
def season_pairs(con, team_id):
    """Alle gespielten Spiele eines Teams als (spiel_id, team_id)-Paare, chronologisch."""
    return [(r[0], team_id) for r in con.execute(
        """SELECT id FROM games WHERE (home_team_id=? OR guest_team_id=?) AND home_goals IS NOT NULL
           ORDER BY date, time""", (team_id, team_id))]


def team_game_list(con, team_id):
    """Spiele eines Teams fuer die Auswahlliste (neueste zuerst)."""
    df = q(con, """
        SELECT g.id AS game_id, g.date AS Datum,
               CASE WHEN g.home_team_id=? THEN 'H' ELSE 'A' END AS ha,
               CASE WHEN g.home_team_id=? THEN tg.name ELSE th.name END AS Gegner,
               CASE WHEN g.home_team_id=? THEN g.home_goals ELSE g.guest_goals END AS gf,
               CASE WHEN g.home_team_id=? THEN g.guest_goals ELSE g.home_goals END AS ga,
               g.imported_at
        FROM games g JOIN teams th ON th.id=g.home_team_id JOIN teams tg ON tg.id=g.guest_team_id
        WHERE (g.home_team_id=? OR g.guest_team_id=?) AND g.home_goals IS NOT NULL
        ORDER BY g.date DESC, g.time DESC""", (team_id,) * 6)
    df["Label"] = df.apply(lambda r: f"{r.Datum[8:10]}.{r.Datum[5:7]}. {'vs' if r.ha == 'H' else '@'} "
                                     f"{r.Gegner}  {int(r.gf)}:{int(r.ga)}", axis=1)
    return df


def profile(con, pairs):
    """Rohwerte eines Teams ueber eine beliebige Spielauswahl."""
    P = {"n": 0, "S": 0, "U": 0, "N": 0, "pts": 0, "gf": 0, "ga": 0, "hf": 0, "ha": 0, "n_ht": 0,
         "home": [0, 0, 0], "away": [0, 0, 0], "res": [],
         "sm_a": 0, "sm_g": 0, "smx_a": 0, "smx_g": 0,
         "gf_ue": 0, "gf_un": 0, "gf_gl": 0, "ga_ue": 0, "ga_un": 0, "ga_gl": 0,
         "z": 0, "v": 0, "d": 0, "off": 0, "to": 0, "n_ev": 0,
         "seg_f": [0] * 6, "seg_a": [0] * 6,
         # Phasen: Sekunden, Anzahl, gewonnen/unentschieden/verloren, Tore/Gegentore
         "ue_sec": 0, "un_sec": 0, "ue_ph": [0, 0, 0], "un_ph": [0, 0, 0], "uu_games": []}
    for gid, tid in pairs:
        g = con.execute("SELECT * FROM games WHERE id=?", (gid,)).fetchone()
        if g is None or g["home_goals"] is None:
            continue
        home = g["home_team_id"] == tid
        gf, ga = (g["home_goals"], g["guest_goals"]) if home else (g["guest_goals"], g["home_goals"])
        r = 0 if gf > ga else (1 if gf == ga else 2)
        P["n"] += 1
        P["SUN"[r]] += 1
        P["pts"] += (2, 1, 0)[r]
        (P["home"] if home else P["away"])[r] += 1
        P["res"].append("SUN"[r])
        P["gf"] += gf
        P["ga"] += ga
        if g["home_ht"] is not None:
            P["n_ht"] += 1
            P["hf"] += g["home_ht"] if home else g["guest_ht"]
            P["ha"] += g["guest_ht"] if home else g["home_ht"]
        for team_id_, sa, sg in con.execute("SELECT team_id, SUM(sm_att), SUM(sm_goals) FROM appearances "
                                            "WHERE game_id=? GROUP BY team_id", (gid,)):
            if team_id_ == tid:
                P["sm_a"] += sa
                P["sm_g"] += sg
            else:
                P["smx_a"] += sa
                P["smx_g"] += sg
        g_uu = {"game_id": gid, "date": g["date"], "opp": g["guest_team_id"] if home else g["home_team_id"],
                "home": home, "ue_sec": 0, "un_sec": 0, "ue_gf": 0, "ue_ga": 0, "un_gf": 0, "un_ga": 0}
        for sg, a, b, pf, pa in con.execute("SELECT sign, start_sec, end_sec, gf, ga FROM strength_phases "
                                            "WHERE game_id=? AND team_id=?", (gid, tid)):
            k = "ue" if sg > 0 else "un"
            P[k + "_sec"] += b - a
            P[k + "_ph"][0 if pf > pa else 1 if pf == pa else 2] += 1
            g_uu[k + "_sec"] += b - a
            g_uu[k + "_gf"] += pf
            g_uu[k + "_ga"] += pa
        evs = con.execute("SELECT type, team_id, is_official, game_sec, man_diff FROM events WHERE game_id=?",
                          (gid,)).fetchall()
        if evs:
            P["n_ev"] += 1
            P["uu_games"].append(g_uu)
        for e in evs:
            t, own = e["type"], e["team_id"] == tid
            if t in ("GOAL", "SM_GOAL"):
                md = e["man_diff"] or 0  # Sicht der torwerfenden Mannschaft
                if not own:
                    md = -md             # Gegentor: fuer uns umgekehrt
                P[("gf_" if own else "ga_") + ("ue" if md > 0 else "un" if md < 0 else "gl")] += 1
                if e["game_sec"] is not None:
                    P["seg_f" if own else "seg_a"][min(5, e["game_sec"] // 600)] += 1
            elif own and e["is_official"] and t in ("WARNING", "TWOMIN", "DISQ"):
                P["off"] += 1
            elif own and t in ("WARNING", "TWOMIN", "DISQ"):
                P[{"WARNING": "v", "TWOMIN": "z", "DISQ": "d"}[t]] += 1
            elif own and t == "TIMEOUT":
                P["to"] += 1
    return P


def profile_summary(P, place=None, roster=None, form=True):
    """Anzeigewerte (Kennzahl -> Wert) in fester Reihenfolge."""
    n = P["n"]

    def per(x, k=None):
        return round(x / (k or n), 2) if (k or n) else None

    def pct(a, b):
        return round(a / b * 100, 1) if b else None

    res = {}
    if place is not None:
        res["Tabellenplatz"] = place
    res.update({
        "Spiele": n,
        "Siege / Unentschieden / Niederlagen": f"{P['S']} / {P['U']} / {P['N']}",
        "Punkte": f"{P['pts']}:{2 * n - P['pts']}",
        "Tore pro Spiel": per(P["gf"]),
        "Gegentore pro Spiel": per(P["ga"]),
        "Tordifferenz pro Spiel": per(P["gf"] - P["ga"]),
        "Tore 1. Halbzeit pro Spiel": per(P["hf"], P["n_ht"]),
        "Tore 2. Halbzeit pro Spiel": per(P["gf"] - P["hf"], P["n_ht"]) if P["n_ht"] == n else None,
        "Heimbilanz (S/U/N)": "/".join(map(str, P["home"])),
        "Auswärtsbilanz (S/U/N)": "/".join(map(str, P["away"])),
    })
    if form:
        res["Form (letzte 5)"] = " ".join(P["res"][-5:]) or "-"
    if roster is not None:
        res["Eingesetzte Spielerinnen"] = len(roster)
        res["Torschützinnen"] = int((roster["Tore"] > 0).sum()) if len(roster) else 0
    res.update({
        "7m eigene (Tore/Versuche)": f"{P['sm_g']}/{P['sm_a']}",
        "7m eigene Quote %": pct(P["sm_g"], P["sm_a"]),
        "7m gegen (Gegentore/Versuche)": f"{P['smx_g']}/{P['smx_a']}",
        "7m-Abwehrquote % (Torhüterinnen)": pct(P["smx_a"] - P["smx_g"], P["smx_a"]),
        "Tore in Überzahl": P["gf_ue"],
        "Tore in Unterzahl": P["gf_un"],
        "Gegentore in Überzahl": P["ga_ue"],
        "Gegentore in Unterzahl": P["ga_un"],
        "Überzahl-Bilanz (Tore:Gegentore)": f"{P['gf_ue']}:{P['ga_ue']}",
        "Unterzahl-Bilanz (Tore:Gegentore)": f"{P['gf_un']}:{P['ga_un']}",
        **strength_summary(P),
        "2-Min pro Spiel": per(P["z"]),
        "Verwarnungen gesamt": P["v"],
        "Disqualifikationen": P["d"],
        "Strafen Offizielle": P["off"],
        "Auszeiten": P["to"],
    })
    return res


def _per2(x, sec):
    return round(x / sec * 120, 2) if sec else None


def strength_summary(P):
    """Detailwerte Ueber-/Unterzahl: Minuten, Phasen-Ergebnisse, Quoten."""
    ue, un = P["ue_ph"], P["un_ph"]
    nu, nn = sum(ue), sum(un)
    return {
        "Minuten in Überzahl": round(P["ue_sec"] / 60, 1),
        "Minuten in Unterzahl": round(P["un_sec"] / 60, 1),
        "Überzahl-Phasen gewonnen / unentschieden / verloren": f"{ue[0]} / {ue[1]} / {ue[2]}",
        "Überzahl-Erfolgsquote % (Phasen gewonnen)": round(ue[0] / nu * 100, 1) if nu else None,
        "Überzahl: Tore je 2 Min": _per2(P["gf_ue"], P["ue_sec"]),
        "Überzahl: Saldo je 2 Min": _per2(P["gf_ue"] - P["ga_ue"], P["ue_sec"]),
        "Unterzahl-Phasen gewonnen / unentschieden / verloren": f"{un[0]} / {un[1]} / {un[2]}",
        "Unterzahl-Quote % (Phasen nicht verloren)": round((un[0] + un[1]) / nn * 100, 1) if nn else None,
        "Unterzahl: Gegentore je 2 Min": _per2(P["ga_un"], P["un_sec"]),
        "Unterzahl: Saldo je 2 Min": _per2(P["gf_un"] - P["ga_un"], P["un_sec"]),
    }


def strength_games(con, P):
    """Ueber-/Unterzahl je Spiel (chronologisch) fuer Trend-Grafik und Tabelle."""
    rows = []
    for x in sorted(P["uu_games"], key=lambda r: r["date"]):
        opp = con.execute("SELECT name FROM teams WHERE id=?", (x["opp"],)).fetchone()[0]
        rows.append({"game_id": x["game_id"], "Datum": x["date"],
                     "Spiel": f"{x['date'][8:10]}.{x['date'][5:7]}. {'vs' if x['home'] else '@'} {opp}",
                     "Ü Min": round(x["ue_sec"] / 60, 1), "Ü Tore": x["ue_gf"], "Ü Gegentore": x["ue_ga"],
                     "Ü Saldo": x["ue_gf"] - x["ue_ga"],
                     "U Min": round(x["un_sec"] / 60, 1), "U Tore": x["un_gf"], "U Gegentore": x["un_ga"],
                     "U Saldo": x["un_gf"] - x["un_ga"]})
    return pd.DataFrame(rows)


def _mmss(sec):
    return f"{sec // 60:02d}:{sec % 60:02d}"


def game_phases(con, game_id, team_id):
    """Alle Ueber-/Unterzahlphasen eines Teams in einem Spiel."""
    rows = []
    for a, b, sg, mx, gf, ga in con.execute(
            "SELECT start_sec, end_sec, sign, max_diff, gf, ga FROM strength_phases WHERE game_id=? AND team_id=? "
            "ORDER BY start_sec", (game_id, team_id)):
        rows.append({"Zeit": f"{_mmss(a)}–{_mmss(b)}",
                     "Art": ("Überzahl" if sg > 0 else "Unterzahl") + (" (doppelt)" if mx > 1 else ""),
                     "Dauer": _mmss(b - a), "Tore": gf, "Gegentore": ga,
                     "Ergebnis": "gewonnen" if gf > ga else "unentschieden" if gf == ga else "verloren"})
    return pd.DataFrame(rows)


def strength_trend(sg, last=5):
    """Saldo je 2 Min: letzte N Spiele gegen alle Spiele. Rueckgabe {Ü|U: (saison, letzte, delta)}."""
    if sg is None or sg.empty or len(sg) <= last:
        return {}
    out = {}
    for k in ("Ü", "U"):
        def rate(d):
            sec = d[f"{k} Min"].sum() * 60
            return _per2(d[f"{k} Saldo"].sum(), sec)
        a, b = rate(sg), rate(sg.tail(last))
        out[k] = (a, b, None if a is None or b is None else round(b - a, 2))
    return out


# Gliederung der Kennzahlen in Abschnitte (Head-to-Head); Reihenfolge = Anzeige
SUMMARY_GROUPS = [
    ("Bilanz", ["Tabellenplatz", "Spiele", "Siege / Unentschieden / Niederlagen", "Punkte",
                "Heimbilanz (S/U/N)", "Auswärtsbilanz (S/U/N)", "Form (letzte 5)"]),
    ("Tore", ["Tore pro Spiel", "Gegentore pro Spiel", "Tordifferenz pro Spiel",
              "Tore 1. Halbzeit pro Spiel", "Tore 2. Halbzeit pro Spiel"]),
    ("7m", ["7m eigene (Tore/Versuche)", "7m eigene Quote %", "7m gegen (Gegentore/Versuche)",
            "7m-Abwehrquote % (Torhüterinnen)"]),
    ("Über- und Unterzahl", None),   # alle Kennzahlen mit "Überzahl"/"Unterzahl"
    ("Strafen & Auszeiten", ["2-Min pro Spiel", "Verwarnungen gesamt", "Disqualifikationen", "Strafen Offizielle",
                             "Auszeiten"]),
    ("Kader", ["Eingesetzte Spielerinnen", "Torschützinnen"]),
]


def group_keys(keys):
    """Kennzahlen-Namen -> [(Abschnitt, [Namen])]; unbekannte landen im letzten Abschnitt."""
    out, used = [], set()
    for title, lst in SUMMARY_GROUPS:
        ks = [k for k in keys if (k in lst if lst else ("Überzahl" in k or "Unterzahl" in k))]
        used.update(ks)
        out.append((title, ks))
    rest = [k for k in keys if k not in used]
    if rest:
        out[-1][1].extend(rest)
    return [(t, ks) for t, ks in out if ks]


def team_summary(con, league_id, team_id, pairs=None):
    """Kennzahlen + Kader. Ohne pairs: ganze Saison (mit Tabellenplatz)."""
    season = pairs is None
    pairs = season_pairs(con, team_id) if season else pairs
    place = None
    if season:
        st = standings(con, league_id)
        pos = st.loc[st["team_id"] == team_id, "Platz"]
        place = int(pos.iloc[0]) if len(pos) else None
    ps = merge_by_name(player_stats(con, pairs=pairs))
    P = profile(con, pairs)
    return profile_summary(P, place, ps, form=season or len(pairs) > 1), ps, P


def segments_from_profile(P):
    k = P["n_ev"] or 1
    return pd.DataFrame({"Abschnitt": SEGMENTS, "Tore": [round(x / k, 2) for x in P["seg_f"]],
                         "Gegentore": [round(x / k, 2) for x in P["seg_a"]]})


def strength_table(con, league_id):
    """Ueber-/Unterzahl je Team ueber die Saison."""
    rows = []
    for tid, name in con.execute("SELECT id, name FROM teams WHERE league_id=?", (league_id,)):
        P = profile(con, season_pairs(con, tid))
        sm = strength_summary(P)
        tr = strength_trend(strength_games(con, P))
        arrow = lambda k: "" if k not in tr or tr[k][2] is None else ("↑" if tr[k][2] > 0.1 else "↓" if tr[k][2] < -0.1 else "→")
        rows.append({"team_id": tid, "Team": name, "Spiele": P["n"],
                     "Ü Min": sm["Minuten in Überzahl"], "Ü Tore": P["gf_ue"], "Ü Gegentore": P["ga_ue"],
                     "Ü Saldo": P["gf_ue"] - P["ga_ue"], "Ü Phasen G/U/V": sm["Überzahl-Phasen gewonnen / unentschieden / verloren"].replace(" ", ""),
                     "Ü Erfolgsquote %": sm["Überzahl-Erfolgsquote % (Phasen gewonnen)"],
                     "Ü Saldo je 2 Min": sm["Überzahl: Saldo je 2 Min"], "Ü Trend": arrow("Ü"),
                     "U Min": sm["Minuten in Unterzahl"], "U Tore": P["gf_un"], "U Gegentore": P["ga_un"],
                     "U Saldo": P["gf_un"] - P["ga_un"], "U Phasen G/U/V": sm["Unterzahl-Phasen gewonnen / unentschieden / verloren"].replace(" ", ""),
                     "U nicht verloren %": sm["Unterzahl-Quote % (Phasen nicht verloren)"],
                     "U Saldo je 2 Min": sm["Unterzahl: Saldo je 2 Min"], "U Trend": arrow("U")})
    return pd.DataFrame(rows).sort_values("Ü Saldo je 2 Min", ascending=False)


def encounters(con, team_a, team_b):
    """Alle gespielten Begegnungen zweier Teams ueber alle Saisons/Ligen (Zuordnung ueber den
    Teamnamen). Neueste zuerst; a_tid/b_tid sind die Team-IDs in der jeweiligen Liga."""
    na = con.execute("SELECT name FROM teams WHERE id=?", (team_a,)).fetchone()[0]
    nb = con.execute("SELECT name FROM teams WHERE id=?", (team_b,)).fetchone()[0]
    df = q(con, """
        SELECT g.id AS game_id, g.date AS Datum, g.league_id, l.season AS Saison, l.name AS Liga,
               th.name AS Heim, tg.name AS Gast, g.home_team_id, g.guest_team_id,
               g.home_goals, g.guest_goals, g.home_ht, g.guest_ht, g.imported_at
        FROM games g JOIN teams th ON th.id=g.home_team_id JOIN teams tg ON tg.id=g.guest_team_id
        JOIN leagues l ON l.id=g.league_id
        WHERE ((th.name=? AND tg.name=?) OR (th.name=? AND tg.name=?)) AND g.home_goals IS NOT NULL
        ORDER BY g.date DESC, g.time DESC""", (na, nb, nb, na))
    if df.empty:
        return df
    df["a_tid"] = df.apply(lambda r: r.home_team_id if r.Heim == na else r.guest_team_id, axis=1)
    df["b_tid"] = df.apply(lambda r: r.guest_team_id if r.Heim == na else r.home_team_id, axis=1)
    df["Ergebnis"] = df.apply(lambda r: f"{int(r.home_goals)}:{int(r.guest_goals)}", axis=1)
    df["Halbzeit"] = df.apply(lambda r: f"{int(r.home_ht)}:{int(r.guest_ht)}" if pd.notna(r.home_ht) else "",
                              axis=1)
    return df


def direct_games(con, league_id, a, b):
    g = games(con, league_id, played_only=False)
    m = ((g.home_team_id == a) & (g.guest_team_id == b)) | ((g.home_team_id == b) & (g.guest_team_id == a))
    return g[m]


# ---------------------------------------------------------------- Verwaltung
def merge_suggestions(con, league_id):
    """Moegliche Doppel-Eintraege derselben Spielerin (Namensaenderung, Tippfehler, fehlender Name)."""
    ap = q(con, """SELECT a.player_id, a.team_id, a.game_id, a.number, p.name, g.date
                   FROM appearances a JOIN players p ON p.id=a.player_id JOIN games g ON g.id=a.game_id
                   WHERE g.league_id=?""", (league_id,))
    if ap.empty:
        return pd.DataFrame()
    info = ap.groupby("player_id").agg(team_id=("team_id", "first"), name=("name", "first"),
                                       games=("game_id", lambda s: set(s)), numbers=("number", lambda s: set(s)),
                                       first=("date", "min"), last=("date", "max")).reset_index()
    tnames = dict(con.execute("SELECT id, name FROM teams WHERE league_id=?", (league_id,)).fetchall())
    out = []
    for _, grp in info.groupby("team_id"):
        rows = grp.to_dict("records")
        for i in range(len(rows)):
            for j in range(i + 1, len(rows)):
                x, y = rows[i], rows[j]
                if x["games"] & y["games"]:
                    continue  # beide im selben Spiel -> verschiedene Personen
                nx, ny = norm_name(x["name"]), norm_name(y["name"])
                same_nr = bool(x["numbers"] & y["numbers"])
                sim = difflib.SequenceMatcher(None, nx, ny).ratio()
                same_first = nx.split(" ")[0] == ny.split(" ")[0]
                same_last = nx.split(" ")[-1] == ny.split(" ")[-1]
                unknown = nx.startswith("unbekannt nr.") or ny.startswith("unbekannt nr.")
                score = 0.0
                reasons = []
                if same_nr:
                    score += 2
                    reasons.append("gleiche Nummer")
                if same_first and not unknown:
                    score += 1
                    reasons.append("gleicher Vorname")
                if same_last and not unknown:
                    score += 1
                    reasons.append("gleicher Nachname")
                if sim >= 0.8 and not (same_first and same_last):
                    score += 2
                    reasons.append("sehr ähnlicher Name")
                if unknown and same_nr:
                    score += 1
                    reasons.append("Spielerin ohne Namen")
                if score < 3:
                    continue
                # aelterer Eintrag zuerst
                if x["first"] > y["first"]:
                    x, y = y, x
                out.append({"Team": tnames.get(x["team_id"]), "Spielerin 1": x["name"], "Spielerin 2": y["name"],
                            "Nummern 1": ", ".join(sorted(x["numbers"])), "Nummern 2": ", ".join(sorted(y["numbers"])),
                            "Zeitraum 1": f"{x['first']} – {x['last']}", "Zeitraum 2": f"{y['first']} – {y['last']}",
                            "Gründe": ", ".join(reasons), "Score": score,
                            "id1": x["player_id"], "id2": y["player_id"]})
    df = pd.DataFrame(out)
    if not df.empty:
        df = df.sort_values("Score", ascending=False)
    return df


def merge_players(con, keep_id, drop_id, display_name=None):
    """Fuehrt zwei Eintraege zu einer Spielerin zusammen. Alle Namen bleiben als Alias erhalten,
    damit spaetere Spielberichte (alter oder neuer Name) automatisch richtig zugeordnet werden."""
    if keep_id == drop_id:
        raise ValueError("Bitte zwei verschiedene Spielerinnen wählen.")
    t1 = con.execute("SELECT team_id FROM players WHERE id=?", (keep_id,)).fetchone()
    t2 = con.execute("SELECT team_id FROM players WHERE id=?", (drop_id,)).fetchone()
    if not t1 or not t2 or t1[0] != t2[0]:
        raise ValueError("Es können nur Spielerinnen desselben Teams zusammengeführt werden.")
    clash = con.execute("""SELECT COUNT(*) FROM appearances a JOIN appearances b ON a.game_id=b.game_id
                           WHERE a.player_id=? AND b.player_id=?""", (keep_id, drop_id)).fetchone()[0]
    if clash:
        raise ValueError(f"Beide stehen in {clash} Spiel(en) gleichzeitig im Spielbericht – "
                         "das können nicht dieselbe Person sein.")
    con.execute("UPDATE appearances SET player_id=? WHERE player_id=?", (keep_id, drop_id))
    con.execute("UPDATE events SET player_id=? WHERE player_id=?", (keep_id, drop_id))
    con.execute("UPDATE player_alias SET player_id=? WHERE player_id=?", (keep_id, drop_id))
    con.execute("DELETE FROM players WHERE id=?", (drop_id,))
    if display_name:
        con.execute("UPDATE players SET name=? WHERE id=?", (display_name.strip(), keep_id))
    con.commit()


def split_alias(con, player_id, alias_name):
    """Macht ein Zusammenfuehren rueckgaengig: alle Spiele unter diesem Namen bekommen wieder
    einen eigenen Eintrag."""
    pid = con.execute("SELECT team_id FROM players WHERE id=?", (player_id,)).fetchone()
    new_id = con.execute("INSERT INTO players(team_id, name) VALUES (?,?)", (pid[0], alias_name)).lastrowid
    games_ = [r[0] for r in con.execute("SELECT game_id FROM appearances WHERE player_id=? AND name_in_report=?",
                                        (player_id, alias_name))]
    for g in games_:
        con.execute("UPDATE appearances SET player_id=? WHERE player_id=? AND game_id=?", (new_id, player_id, g))
        con.execute("UPDATE events SET player_id=? WHERE player_id=? AND game_id=?", (new_id, player_id, g))
    con.execute("UPDATE player_alias SET player_id=? WHERE player_id=? AND name_norm=?",
                (new_id, player_id, norm_name(alias_name)))
    con.commit()
    return new_id


def rename_player(con, player_id, name):
    con.execute("UPDATE players SET name=? WHERE id=?", (name.strip(), player_id))
    con.commit()
