"""Handballstatistik - lokale Auswertung (Streamlit). Start ueber 3_Auswertung_starten.bat"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import altair as alt  # noqa: E402
import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

import stats as S  # noqa: E402
from common import DATA_DIR, connect  # noqa: E402

COLOR_A, COLOR_B, COLOR_1 = "#2a78d6", "#eb6834", "#2a78d6"

st.set_page_config(page_title="Handballstatistik", page_icon="🤾‍♀️", layout="wide")
st.markdown("""<style>
.block-container {padding-top: 3.2rem;}
header[data-testid="stHeader"] {background: transparent;}
div[data-testid="stTabs"] button p {font-size: 1rem;}
div[data-testid="stMetricValue"] {font-size: 1.6rem;}
</style>""", unsafe_allow_html=True)

con = connect()


def fmt(v, suffix=""):
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return "–"
    if hasattr(v, "item"):
        v = v.item()
    if isinstance(v, float):
        return f"{v:.1f}".replace(".", ",") + suffix if suffix else f"{v:.2f}".replace(".", ",")
    return f"{v}{suffix}"


def show_df(df, hide=(), height=None, **cfg):
    cols = [c for c in df.columns if c not in hide and not c.endswith("_id") and c != "player_id"]
    kwargs = {"hide_index": True, "width": "stretch", "column_config": cfg}
    if height:
        kwargs["height"] = height
    st.dataframe(df[cols], **kwargs)


QUOTE_COL = st.column_config.ProgressColumn("7m Quote %", format="%.1f %%", min_value=0, max_value=100)
PCT_COL = st.column_config.ProgressColumn(format="%.1f %%", min_value=0, max_value=100)

# ------------------------------------------------------------------ Sidebar
lg = S.leagues(con)
UI_FILE = os.path.join(DATA_DIR, "ui.json")


def ui_get(key):
    try:
        with open(UI_FILE, encoding="utf-8") as f:
            return json.load(f).get(key)
    except (OSError, ValueError):
        return None


def ui_set(key, value):
    try:
        with open(UI_FILE, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        d = {}
    d[key] = value
    with open(UI_FILE, "w", encoding="utf-8") as f:
        json.dump(d, f)


with st.sidebar:
    st.title("🤾‍♀️ Handballstatistik")
    if lg.empty:
        st.warning("Noch keine Daten. Bitte aktualisieren.")
        league_id = None
    else:
        # neueste Saison zuerst; zuletzt gewaehlte Liga wird lokal in data/ui.json gemerkt (nicht in der DB,
        # damit das Umschalten keine Datenbank-Aenderung fuer GitHub erzeugt)
        lg = lg.sort_values(["season", "name"], ascending=[False, True])
        lg["season"] = lg["season"].fillna("")
        saved = (ui_get("liga"),) if ui_get("liga") else con.execute(
            "SELECT value FROM meta WHERE key='ui_liga'").fetchone()
        saved_id = int(saved[0]) if saved and saved[0].isdigit() and int(saved[0]) in set(lg.id) else int(lg.id.iloc[0])
        saved_row = lg[lg.id == saved_id].iloc[0]
        # erst Saison, dann die Ligen dieser Saison
        seasons = list(dict.fromkeys(lg.season))
        if len(seasons) > 1:
            if st.session_state.get("_sea_prev") is None:
                st.session_state["sea_sel"] = saved_row.season
            season = st.selectbox("Saison", seasons, key="sea_sel")
        else:
            season = seasons[0]
        in_season = lg[lg.season == season]
        names = {int(r.id): r.name for r in in_season.itertuples()}
        ids = list(names)
        if season == saved_row.season:
            start = ids.index(saved_id)
        else:  # Saison gewechselt: gleichnamige Liga bevorzugen
            same = [i for i in ids if names[i] == saved_row["name"]]
            start = ids.index(same[0]) if same else 0
        st.session_state["_sea_prev"] = season
        league_id = st.selectbox("Liga", ids, index=start, format_func=names.get, key=f"lg_sel_{season}")
        if not saved or saved[0] != str(league_id):
            ui_set("liga", str(league_id))
        row = lg[lg.id == league_id].iloc[0]
        n_imp = con.execute("SELECT COUNT(*) FROM games WHERE league_id=? AND imported_at IS NOT NULL",
                            (league_id,)).fetchone()[0]
        n_all = con.execute("SELECT COUNT(*) FROM games WHERE league_id=?", (league_id,)).fetchone()[0]
        st.caption(f"Spielberichte: **{n_imp}** von {n_all} Spielen  \n"
                   f"Letzte Aktualisierung: {(row.last_update or '–').replace('T', ' ')}")
    if st.button("🔄 Daten aktualisieren", width="stretch"):
        from update import run_update
        with st.status("Aktualisiere ...", expanded=True) as status:
            lines = []

            def log(msg):
                lines.append(msg)
                st.write(msg)
            try:
                n = run_update(log)
                status.update(label=f"Fertig – {n} neue(r) Spielbericht(e)", state="complete")
            except Exception as e:  # noqa: BLE001
                status.update(label=f"Fehler: {e}", state="error")
        st.button("Ansicht neu laden")
    st.divider()
    st.caption("Quelle: Handball4all-Spielberichte (öffentlich). Torhüterinnen stehen nicht im Bericht – "
               "7m-Abwehr wird daher je Team ausgewertet.")

if league_id is None:
    st.info("Klicke links auf **Daten aktualisieren**, um die Spielberichte zu laden.")
    st.stop()

ps_all = S.player_stats(con, league_id)
tdf = S.teams(con, league_id)
team_names = dict(zip(tdf.id, tdf.name))

(T_TS, T_SM, T_TEAM, T_H2H, T_PL, T_PEN, T_TAB, T_GK, T_ADM) = st.tabs([
    "🏆 Torschützinnen", "🎯 7m-Schützinnen", "👥 Team", "⚔️ Head-to-Head", "👤 Spielerin",
    "🟨 Strafen & Überzahl", "📋 Tabelle & Spiele", "🧤 7m-Abwehr", "⚙️ Verwaltung"])

# ------------------------------------------------------------------ Torschuetzinnen
with T_TS:
    c1, c2, c3 = st.columns([2, 1, 2])
    team_sel = c1.selectbox("Team", [0] + list(team_names), format_func=lambda i: team_names.get(i, "Alle Teams"),
                            key="ts_team")
    min_g = c2.number_input("min. Spiele", 0, 50, 0, key="ts_min")
    search = c3.text_input("Name suchen", key="ts_search")
    d = ps_all.copy()
    if team_sel:
        d = d[d.team_id == team_sel]
    d = d[d.Spiele >= min_g]
    if search:
        d = d[d.Name.str.contains(search, case=False)]
    d = S.scorer_table(d, "Tore")
    show_df(d[["Platz", "Name", "Team", "Nummern", "Spiele", "Tore", "Feldtore", "7m Treffer/Versuche",
               "7m Quote %", "Tore Überzahl", "Tore Unterzahl", "Tore/Spiel", "Max. Tore", "Spiele mit Tor"]], height=600,
            **{"7m Quote %": QUOTE_COL, "Tore/Spiel": st.column_config.NumberColumn(format="%.2f")})
    st.download_button("Als CSV herunterladen", d.to_csv(index=False, sep=";").encode("utf-8-sig"),
                       "torschuetzinnen.csv", "text/csv")

# ------------------------------------------------------------------ 7m
with T_SM:
    c1, c2, c3 = st.columns([2, 2, 1])
    mode = c1.radio("Sortierung", ["nach 7m-Toren", "nach Quote"], horizontal=True)
    team7 = c2.selectbox("Team", [0] + list(team_names), format_func=lambda i: team_names.get(i, "Alle Teams"),
                         key="sm_team")
    min_att = c3.number_input("min. Versuche", 1, 100, 5 if mode == "nach Quote" else 1)
    d = ps_all[ps_all["7m Versuche"] >= min_att].copy()
    if team7:
        d = d[d.team_id == team7]
    if mode == "nach Quote":
        d = d.sort_values(["7m Quote %", "7m Tore"], ascending=[False, False])
        d.insert(0, "Platz", d["7m Quote %"].rank(method="min", ascending=False).astype(int))
    else:
        d = d.sort_values(["7m Tore", "7m Quote %"], ascending=[False, False])
        d.insert(0, "Platz", d["7m Tore"].rank(method="min", ascending=False).astype(int))
    st.caption("Hier zählen nur 7m-Tore. Versuche = Tore + verworfene 7m laut Spielbericht.")
    show_df(d[["Platz", "Name", "Team", "Spiele", "7m Treffer/Versuche", "7m Fehlwürfe", "7m Quote %"]],
            height=600, **{"7m Quote %": QUOTE_COL})

# ------------------------------------------------------------------ gemeinsame Bausteine Team/H2H
cur_season = lg[lg.id == league_id].iloc[0].season
st_df = S.standings(con, league_id)
team_order = list(st_df.team_id) if not st_df.empty else list(team_names)
INT_COL = st.column_config.NumberColumn(format="%d")


def fmt_k(k, v):
    if "%" in k:
        return fmt(float(v) if v is not None and not isinstance(v, str) else v, " %")
    return fmt(v)


def line_chart(df, names, colors, title=None, height=240):
    """Liniendiagramm je 10 Minuten: df mit Spalten Abschnitt, Reihe, Wert. Achse beginnt nicht bei 0,
    damit der Verlauf sichtbar wird."""
    enc = dict(x=alt.X("Abschnitt:N", sort=S.SEGMENTS, title=None, axis=alt.Axis(labelAngle=0)),
               y=alt.Y("Wert:Q", title=None, scale=alt.Scale(zero=False, nice=True)),
               color=alt.Color("Reihe:N", scale=alt.Scale(domain=names, range=colors),
                               legend=alt.Legend(orient="top", title=None)))
    hover = alt.selection_point(fields=["Abschnitt"], nearest=True, on="pointerover", clear="pointerout", empty=False)
    base = alt.Chart(df).encode(**enc)
    lines = base.mark_line(strokeWidth=2.5)
    pts = base.mark_point(filled=True, size=70, opacity=1, stroke="white", strokeWidth=1.5).encode(
        tooltip=[alt.Tooltip("Abschnitt:N", title="Minute"), alt.Tooltip("Reihe:N", title=""),
                 alt.Tooltip("Wert:Q", format=".1f", title="Ø")]).add_params(hover)
    rule = alt.Chart(df).mark_rule(color="gray", strokeDash=[3, 3]).encode(
        x=alt.X("Abschnitt:N", sort=S.SEGMENTS), opacity=alt.condition(hover, alt.value(0.7), alt.value(0)))
    ch = (lines + pts + rule).properties(height=height, title=title or "")
    st.altair_chart(ch, width="stretch")


COLOR_SUM = "#8a94a6"  # Gesamttore (neutral), Feld = COLOR_A, 7m = COLOR_B


def player_season_chart(d, art, height=270):
    """Tore je Spiel ueber die Saison. Luecke + x = Spielerin stand nicht im Spielbericht."""
    if d.empty:
        st.caption("Keine Spiele.")
        return
    allc = {"Gesamt": COLOR_SUM, "Feld": COLOR_A, "7m": COLOR_B}
    names = list(allc) if art == "Alle" else [art]
    order, avg_of = list(d.Spiel), "Gesamt" if art == "Alle" else art
    long = d.melt(["Spiel", "Datum", "Gegner", "Ort", "Ergebnis", "7m T/V"], names, "Reihe", "Wert")
    x = alt.X("Spiel:N", sort=order, scale=alt.Scale(domain=order), title=None,
              axis=alt.Axis(labelAngle=0, labelOverlap=True))
    y = alt.Y("Wert:Q", title=None, scale=alt.Scale(zero=True), axis=alt.Axis(tickMinStep=1, format="d"))
    col = alt.Color("Reihe:N", scale=alt.Scale(domain=names, range=[allc[n] for n in names]),
                    legend=alt.Legend(orient="top", title=None))
    tip = ["Datum:N", "Gegner:N", "Ort:N", "Ergebnis:N", alt.Tooltip("Reihe:N", title="Torart"),
           alt.Tooltip("Wert:Q", title="Tore"), alt.Tooltip("7m T/V:N", title="7m Treffer/Versuche")]
    layers = []
    for n in names:  # Gesamt zuerst und dicker, damit gleiche Werte (nur Feldtore) sichtbar bleiben
        big = n == "Gesamt" and art == "Alle"
        b = alt.Chart(long[long.Reihe == n]).encode(x=x, y=y, color=col)
        layers += [b.mark_line(strokeWidth=6 if big else 2.5),
                   b.transform_filter("isValid(datum.Wert)").mark_point(
                       filled=True, size=130 if big else 60, opacity=1).encode(tooltip=tip)]
    avg = d[avg_of].mean()
    if pd.notna(avg):
        layers.append(alt.Chart(pd.DataFrame({"Wert": [avg]})).mark_rule(color="gray", strokeDash=[7, 5]).encode(y=y))
    miss = d[d.Gesamt.isna()].assign(Wert=0)
    if len(miss):
        layers.append(alt.Chart(miss).mark_text(text="×", dy=-7, color="gray", fontSize=14).encode(
            x=x, y=y, tooltip=["Datum:N", "Gegner:N", "Ergebnis:N"]))
    st.altair_chart(alt.layer(*layers).properties(height=height), width="stretch")
    st.caption(f"Gestrichelt: Ø {avg_of} {fmt(round(avg, 1)) if pd.notna(avg) else '–'}" +
               (" · × nicht im Spielbericht" if len(miss) else ""))


def seg_chart(seg_df, names, colors, col):
    d = seg_df.rename(columns={"Team": "Reihe", col: "Wert"})[["Abschnitt", "Reihe", "Wert"]]
    line_chart(d, names, colors, title=f"{col} Ø", height=210)


def roster_table(ps, height=None):
    if ps is None or ps.empty:
        st.caption("Keine Spielerinnen.")
        return
    t = S.scorer_table(ps)
    t["Nr"] = t.Nummern.map(S.min_nr).astype("Int64")  # numerisch sortierbar (kleinste Nummer)
    show_df(t[["Platz", "Nr", "Name", "Spiele", "Tore", "Feldtore", "7m Treffer/Versuche", "7m Quote %",
               "Tore Überzahl", "Tore Unterzahl", "Verwarnungen", "2-Min", "Disq", "Tore/Spiel"]],
            height=height, **{"7m Quote %": QUOTE_COL,
                              "Tore/Spiel": st.column_config.NumberColumn(format="%.2f")})


def sgn(v):
    return "–" if v is None else f"{v:+.2f}".replace(".", ",")


def strength_section(con, P, tid, gsel):
    """Ueber-/Unterzahl im Detail: Minuten, Phasen, Quoten, Trend je Spiel."""
    sm = S.strength_summary(P)
    sg = S.strength_games(con, P)
    tr = S.strength_trend(sg) if not gsel else {}

    def delta(k):
        if k in tr and tr[k][2] is not None:
            return f"{tr[k][2]:+.2f} letzte 5".replace(".", ",")
        return None
    m = st.columns(6)
    m[0].metric("Minuten Überzahl", fmt(sm["Minuten in Überzahl"], " min"),
                help="Summe aller Phasen, in denen das Team mehr Spielerinnen auf dem Feld hatte")
    m[1].metric("Überzahl Phasen G/U/V", sm["Überzahl-Phasen gewonnen / unentschieden / verloren"].replace(" ", ""),
                fmt_k("%", sm["Überzahl-Erfolgsquote % (Phasen gewonnen)"]) + " gewonnen", delta_color="off")
    m[2].metric("Überzahl Saldo je 2 Min", sgn(sm["Überzahl: Saldo je 2 Min"]), delta("Ü"),
                help="Tore minus Gegentore je 2 Minuten Überzahl. Pfeil: letzte 5 Spiele im Vergleich zur Saison")
    m[3].metric("Minuten Unterzahl", fmt(sm["Minuten in Unterzahl"], " min"))
    m[4].metric("Unterzahl Phasen G/U/V", sm["Unterzahl-Phasen gewonnen / unentschieden / verloren"].replace(" ", ""),
                fmt_k("%", sm["Unterzahl-Quote % (Phasen nicht verloren)"]) + " nicht verloren", delta_color="off")
    m[5].metric("Unterzahl Saldo je 2 Min", sgn(sm["Unterzahl: Saldo je 2 Min"]), delta("U"))
    if gsel:
        ph = S.game_phases(con, int(gsel), tid)
        if ph.empty:
            st.caption("Keine Über- oder Unterzahl in diesem Spiel.")
        else:
            show_df(ph)
        return
    if sg.empty:
        return
    c1, c2 = st.columns([3, 2])
    with c1:
        st.markdown("**Trend: Saldo je Spiel** (Tore minus Gegentore während der Phase)")
        d = sg.melt(id_vars=["Spiel", "Datum"], value_vars=["Ü Saldo", "U Saldo"], var_name="Art", value_name="Saldo")
        d["Art"] = d["Art"].map({"Ü Saldo": "Überzahl", "U Saldo": "Unterzahl"})
        ch = alt.Chart(d).mark_bar(cornerRadius=3).encode(
            x=alt.X("Spiel:N", sort=list(sg.Spiel), title=None, axis=alt.Axis(labelAngle=-40)),
            xOffset="Art:N", y=alt.Y("Saldo:Q", title="Saldo"),
            color=alt.Color("Art:N", scale=alt.Scale(domain=["Überzahl", "Unterzahl"], range=[COLOR_A, COLOR_B]),
                            legend=alt.Legend(orient="top", title=None)),
            tooltip=["Spiel", "Art", "Saldo"]).properties(height=280)
        st.altair_chart(ch, width="stretch")
    with c2:
        st.markdown("**Je Spiel**")
        show_df(sg[["Spiel", "Ü Min", "Ü Tore", "Ü Gegentore", "U Min", "U Tore", "U Gegentore"]].iloc[::-1],
                height=320)


# ------------------------------------------------------------------ Team
with T_TEAM:
    c1, c2 = st.columns(2)
    tt = c1.selectbox("Team", team_order, format_func=team_names.get, key="team_t")
    tg = S.team_game_list(con, tt)
    gopts = [0] + list(tg.game_id)
    glabel = dict(zip(tg.game_id, tg.Label))
    gsel = c2.selectbox("Zeitraum", gopts, key=f"team_g_{tt}",
                        format_func=lambda g: "Gesamte Saison" if g == 0 else glabel[g])
    if gsel == 0:
        summ, roster, P = S.team_summary(con, league_id, tt)
    else:
        summ, roster, P = S.team_summary(con, league_id, tt, [(int(gsel), tt)])
    m = st.columns(6)
    m[0].metric("Bilanz S/U/N", summ["Siege / Unentschieden / Niederlagen"].replace(" ", ""),
                help=f"Tabellenplatz {summ['Tabellenplatz']}" if "Tabellenplatz" in summ else None)
    m[1].metric("Tore : Gegentore", f"{P['gf']}:{P['ga']}")
    m[2].metric("7m eigene", summ["7m eigene (Tore/Versuche)"], fmt_k("%", summ["7m eigene Quote %"]))
    m[3].metric("7m-Abwehr", summ["7m gegen (Gegentore/Versuche)"].split("/")[1] + " gegen",
                fmt_k("%", summ["7m-Abwehrquote % (Torhüterinnen)"]) + " gehalten")
    m[4].metric("Überzahl Tore:Gegentore", summ["Überzahl-Bilanz (Tore:Gegentore)"])
    m[5].metric("Unterzahl Tore:Gegentore", summ["Unterzahl-Bilanz (Tore:Gegentore)"])
    if gsel:
        st.caption(f"Ausgewähltes Spiel: {glabel[gsel]}")
    # Einklappbare Bereiche (Zustand bleibt beim Wechsel von Team/Zeitraum erhalten, da die Titel gleich bleiben)
    with st.expander("👥 Kader", expanded=True):
        roster_table(roster, height=(len(roster) + 1) * 35 + 3 if len(roster) else None)
    with st.expander("⚖️ Über- und Unterzahl", expanded=True):
        strength_section(con, P, tt, gsel)
    with st.expander("📊 Kennzahlen", expanded=True):
        kv = pd.DataFrame({"Kennzahl": list(summ), "Wert": [fmt_k(k, v) for k, v in summ.items()]})
        st.dataframe(kv, hide_index=True, width="stretch", height=(len(kv) + 1) * 35 + 3)
    with st.expander("⏱ Tore je 10 Minuten", expanded=True):
        if not gsel:
            st.caption("Ø pro Spiel")
        seg = S.segments_from_profile(P).melt("Abschnitt", var_name="Reihe", value_name="Wert")
        c_l, _ = st.columns([3, 2])
        with c_l:
            line_chart(seg, ["Tore", "Gegentore"], [COLOR_A, COLOR_B], height=260)
    if gsel:
        with st.expander("📜 Spielverlauf", expanded=False):
            ro, ev = S.game_detail(con, int(gsel))
            show_df(ev, height=420)

# ------------------------------------------------------------------ Head-to-Head
with T_H2H:
    c1, c2, c3 = st.columns([2, 2, 3])
    a = c1.selectbox("Team A", team_order, format_func=team_names.get, index=0, key="h2h_a")
    b = c2.selectbox("Team B", team_order, format_func=team_names.get, index=1 if len(team_order) > 1 else 0,
                     key="h2h_b")
    mode = c3.radio("Datenbasis", ["Gesamte Saison", "Letzte Begegnung", "Alle Begegnungen"], horizontal=True,
                    key="h2h_mode")
    if a == b:
        st.warning("Bitte zwei verschiedene Teams wählen.")
    else:
        st.download_button("⬇ Kaderlisten als CSV (Hallensprecher)", S.kader_csv(con, league_id, a, b),
                           f"Kader_{team_names[a]}_{team_names[b]}.csv".replace(" ", "_"), "text/csv",
                           help="Nummer und Name beider Teams (aktuelle Saison), nach Trikotnummer sortiert")
    na, nb = team_names[a], team_names[b]
    enc = S.encounters(con, a, b) if a != b else pd.DataFrame()
    ready = a != b
    if ready and mode == "Gesamte Saison":
        sa, psa, Pa = S.team_summary(con, league_id, a)
        sb, psb, Pb = S.team_summary(con, league_id, b)
    elif ready:
        if enc.empty:
            st.info(f"{na} und {nb} sind in den gespeicherten Daten (alle Saisons) noch nicht "
                    "aufeinandergetroffen.")
            ready = False
        else:
            sel = enc.head(1) if mode == "Letzte Begegnung" else enc
            old = sel[sel.Saison != cur_season]
            if mode == "Letzte Begegnung" and len(old):
                r0 = old.iloc[0]
                st.warning(f"⏮ Die letzte Begegnung stammt aus der **Vorsaison {r0.Saison}** "
                           f"({r0.Liga}, {r0.Datum[8:10]}.{r0.Datum[5:7]}.{r0.Datum[:4]}).")
            elif len(old):
                st.info(f"Enthält {len(old)} Begegnung(en) aus früheren Saisons ({', '.join(sorted(set(old.Saison)))}).")
            pa = [(int(r.game_id), int(r.a_tid)) for r in sel.itertuples()]
            pb = [(int(r.game_id), int(r.b_tid)) for r in sel.itertuples()]
            sa, psa, Pa = S.team_summary(con, None, a, pa)
            sb, psb, Pb = S.team_summary(con, None, b, pb)
    if ready:
        m = st.columns(4)
        if "Tabellenplatz" in sa:
            m[0].metric(f"Platz {na}", fmt(sa["Tabellenplatz"]))
            m[1].metric(f"Platz {nb}", fmt(sb["Tabellenplatz"]))
        else:
            m[0].metric("Siege " + na, Pa["S"])
            m[1].metric("Siege " + nb, Pb["S"], help=f"Unentschieden: {Pa['U']}")
        m[2].metric("Tore/Spiel", f"{fmt(sa['Tore pro Spiel'])} : {fmt(sb['Tore pro Spiel'])}")
        m[3].metric("7m-Quote", f"{fmt_k('%', sa['7m eigene Quote %'])} : {fmt_k('%', sb['7m eigene Quote %'])}")
        keys = [k for k in sa if k in sb]
        st.caption(f"Datenbasis: {mode}. Abschnitte lassen sich auf- und zuklappen.")
        with st.expander("📅 Direkte Begegnungen", expanded=True):
            if enc.empty:
                st.caption("Noch keine Begegnung in den gespeicherten Daten.")
            else:
                e2 = enc.copy()
                e2["Saison"] = e2.apply(lambda r: r.Saison + (" ⏮" if r.Saison != cur_season else ""), axis=1)
                show_df(e2[["Datum", "Saison", "Liga", "Heim", "Gast", "Ergebnis", "Halbzeit"]])
        icons = {"Bilanz": "📋", "Tore": "🥅", "7m": "🎯", "Über- und Unterzahl": "⚖️",
                 "Strafen & Auszeiten": "🟨", "Kader": "👥"}
        for title, ks in S.group_keys(keys):
            with st.expander(f"{icons.get(title, '')} {title}", expanded=title in ("Bilanz", "Tore")):
                comp = pd.DataFrame({"Kennzahl": ks, na: [fmt_k(k, sa[k]) for k in ks],
                                     nb: [fmt_k(k, sb[k]) for k in ks]})
                st.dataframe(comp, hide_index=True, width="stretch", height=(len(comp) + 1) * 35 + 3)
        with st.expander("⏱ Tore je 10 Minuten (Ø pro Spiel)", expanded=False):
            seg = pd.concat([S.segments_from_profile(Pa).assign(Team=na), S.segments_from_profile(Pb).assign(Team=nb)])
            c1, c2 = st.columns(2)
            for c, col in ((c1, "Tore"), (c2, "Gegentore")):
                with c:
                    seg_chart(seg, [na, nb], [COLOR_A, COLOR_B], col)

        def both(title, fn):
            with st.expander(title, expanded=False):
                c1, c2 = st.columns(2)
                for col, ps, name in ((c1, psa, na), (c2, psb, nb)):
                    with col:
                        st.markdown(f"**{name}**")
                        if len(ps):
                            fn(ps)

        both("🏆 Torschützinnen", lambda ps: show_df(S.scorer_table(ps).head(10)[[
            "Platz", "Name", "Nummern", "Spiele", "Tore", "Feldtore", "7m Treffer/Versuche",
            "Tore Überzahl", "Tore Unterzahl"]]))
        both("🎯 7m-Schützinnen", lambda ps: show_df(
            ps[ps["7m Versuche"] > 0].sort_values(["7m Tore", "7m Quote %"], ascending=False)[
                ["Name", "7m Treffer/Versuche", "7m Quote %"]], **{"7m Quote %": QUOTE_COL}))
        both("🟨 Strafen (Spielerinnen)", lambda ps: show_df(
            ps[(ps["2-Min"] + ps["Verwarnungen"] + ps["Disq"]) > 0].sort_values(["2-Min", "Disq"], ascending=False)[
                ["Name", "Spiele", "Verwarnungen", "2-Min", "Disq"]]))

# ------------------------------------------------------------------ Spielerin
with T_PL:
    c1, c2 = st.columns(2)
    tp = c1.selectbox("Team", list(team_names), format_func=team_names.get, key="pl_team")
    pl = ps_all[ps_all.team_id == tp].sort_values("Tore", ascending=False)
    if pl.empty:
        st.info("Keine Spielerinnen gefunden.")
    else:
        pid = c2.selectbox("Spielerin", list(pl.player_id),
                           format_func=lambda i: f"{pl.set_index('player_id').loc[i, 'Name']} "
                                                 f"(#{pl.set_index('player_id').loc[i, 'Nummern']})")
        r = pl.set_index("player_id").loc[pid]
        st.header(r.Name)
        aliases = S.player_aliases(con, pid)
        st.caption(f"{r.Team} · Nummer(n): {r.Nummern}" +
                   (f" · auch geführt als: {', '.join(x for x in aliases if x != r.Name)}"
                    if len(aliases) > 1 else ""))
        rk = S.scorer_table(ps_all).set_index("player_id").loc[pid, "Platz"]
        m = st.columns(6)
        m[0].metric("Spiele", int(r.Spiele))
        m[1].metric("Tore", int(r.Tore), help=f"Platz {rk} in der Liga")
        m[2].metric("Tore/Spiel", fmt(r["Tore/Spiel"]))
        m[3].metric("7m", f"{int(r['7m Tore'])}/{int(r['7m Versuche'])}")
        m[4].metric("7m-Quote", fmt(r["7m Quote %"], " %"))
        m[5].metric("2-Min / Verw. / Disq", f"{int(r['2-Min'])} / {int(r.Verwarnungen)} / {int(r.Disq)}")
        c1, c2 = st.columns([3, 2])
        with c1.container(border=True):
            st.markdown("**Saisonverlauf: Tore je Spiel**")
            art = st.segmented_control("Torart", ["Alle", "Gesamt", "Feld", "7m"], default="Alle", key="pl_art",
                                       label_visibility="collapsed") or "Alle"
            player_season_chart(S.player_season(con, league_id, tp, pid), art)
        with c2.container(border=True):
            st.markdown("**Tore je 10 Minuten**")
            st.caption("Alle Tore der Saison nach Spielminute")
            seg = S.player_goal_minutes(con, pid).reset_index()
            seg.columns = ["Abschnitt", "Tore"]
            base = alt.Chart(seg).encode(
                x=alt.X("Abschnitt:N", sort=S.SEGMENTS, title=None, axis=alt.Axis(labelAngle=0)),
                y=alt.Y("Tore:Q", title=None, scale=alt.Scale(zero=True), axis=alt.Axis(tickMinStep=1, format="d")),
                tooltip=[alt.Tooltip("Abschnitt:N", title="Minute"), "Tore:Q"])
            st.altair_chart((base.mark_line(color=COLOR_SUM, strokeWidth=3) +
                             base.mark_point(color=COLOR_SUM, filled=True, size=80, opacity=1)
                             ).properties(height=290), width="stretch")
        st.markdown("**Spiele**")
        show_df(S.player_games(con, pid))

# ------------------------------------------------------------------ Strafen
with T_PEN:
    c1, c2 = st.columns([3, 2])
    with c1:
        st.subheader("Spielerinnen")
        d = ps_all[(ps_all["2-Min"] + ps_all["Verwarnungen"] + ps_all["Disq"]) > 0].copy()
        d["2-Min/Spiel"] = (d["2-Min"] / d["Spiele"]).round(2)
        d = d.sort_values(["2-Min", "Disq", "Verwarnungen"], ascending=False)
        show_df(d[["Name", "Team", "Spiele", "Verwarnungen", "2-Min", "2-Min/Spiel", "Disq"]], height=600)
    with c2:
        st.subheader("Teams")
        show_df(S.team_penalties(con, league_id))
    st.subheader("Über- und Unterzahl je Team")
    st.caption("Aus dem Spielverlauf berechnet: Jede 2-Minuten-Strafe (auch gegen Offizielle) und jede "
               "Disqualifikation bedeutet 2 Minuten Unterzahl, zwei Strafen gegen dieselbe Person laufen "
               "nacheinander. Eine **Phase** ist eine zusammenhängende Zeit in Über- bzw. Unterzahl; sie gilt als "
               "gewonnen, wenn darin mehr Tore als Gegentore fielen. **Saldo je 2 Min** = (Tore − Gegentore) je "
               "2 Minuten – vergleichbar unabhängig von der Dauer. **Trend**: letzte 5 Spiele gegenüber der Saison "
               "(↑ besser, ↓ schlechter, → gleich).")
    show_df(S.strength_table(con, league_id).drop(columns=["team_id"]),
            **{"Ü Erfolgsquote %": PCT_COL, "U nicht verloren %": PCT_COL,
               "Ü Saldo je 2 Min": st.column_config.NumberColumn(format="%+.2f"),
               "U Saldo je 2 Min": st.column_config.NumberColumn(format="%+.2f")})
    st.subheader("Spielerinnen: Tore in Über- und Unterzahl")
    d = ps_all[(ps_all["Tore Überzahl"] + ps_all["Tore Unterzahl"]) > 0].sort_values(
        ["Tore Überzahl", "Tore Unterzahl"], ascending=False)
    show_df(d[["Name", "Team", "Spiele", "Tore", "Tore Überzahl", "Tore Unterzahl"]], height=400)

# ------------------------------------------------------------------ Tabelle & Spiele
with T_TAB:
    st.subheader("Tabelle")
    st.caption("Berechnet aus den Ergebnissen (Punkte, Minuspunkte, Tordifferenz, Tore).")
    if not st_df.empty:
        show_df(st_df, height=(len(st_df) + 1) * 35 + 3)
    st.subheader("Spiele")
    c1, c2 = st.columns([2, 1])
    tf = c1.selectbox("Team", [0] + list(team_names), format_func=lambda i: team_names.get(i, "Alle Teams"),
                      key="sp_team")
    show_future = c2.toggle("auch kommende Spiele")
    g = S.games(con, league_id, played_only=not show_future)
    if tf:
        g = g[(g.home_team_id == tf) | (g.guest_team_id == tf)]
    g["Bericht"] = g["imported_at"].notna().map({True: "✓", False: ""})
    g["Hinweise"] = g["Hinweise"].fillna("")
    g["Zuschauer"] = g["Zuschauer"].astype("Int64")
    show_df(g[["Datum", "Zeit", "Spiel-Nr", "Heim", "Gast", "Ergebnis", "Halbzeit", "Zuschauer", "Bericht",
               "Hinweise"]], height=400)
    gi = g[g.imported_at.notna()]
    if not gi.empty:
        gsel = st.selectbox("Spielbericht ansehen", list(gi.game_id),
                            format_func=lambda i: (lambda r: f"{r.Datum} {r.Heim} – {r.Gast} {r.Ergebnis}")(
                                gi.set_index("game_id").loc[i]), index=len(gi) - 1)
        gr = gi.set_index("game_id").loc[gsel]
        roster, ev = S.game_detail(con, gsel)
        if gr.Hinweise:
            st.warning(gr.Hinweise)
        c1, c2, c3 = st.columns([2, 2, 3])
        rh = roster[roster.team_id == gr.home_team_id]
        rg = roster[roster.team_id == gr.guest_team_id]
        hgt = (max(len(rh), len(rg)) + 1) * 35 + 3
        with c1:
            st.markdown(f"**{gr.Heim}**")
            show_df(rh, height=hgt)
        with c2:
            st.markdown(f"**{gr.Gast}**")
            show_df(rg, height=hgt)
        with c3:
            st.markdown("**Spielverlauf**")
            show_df(ev, height=500)

# ------------------------------------------------------------------ 7m-Abwehr
with T_GK:
    st.caption("Der Spielbericht nennt nicht, welche Torhüterin im Tor stand. Ausgewertet wird daher je Team: "
               "wie viele gegnerische 7m gehalten bzw. verworfen wurden (inkl. Pfosten/vorbei).")
    sm = S.sevenm_against(con, league_id)
    show_df(sm[["Team", "Spiele", "7m gegen", "7m gegen/Spiel", "7m Gegentore", "gehalten/verworfen",
                "Abwehrquote %", "7m eigene", "7m eigene Tore", "eigene Quote %"]],
            **{"Abwehrquote %": st.column_config.ProgressColumn(format="%.1f %%", min_value=0, max_value=100),
               "eigene Quote %": st.column_config.ProgressColumn(format="%.1f %%", min_value=0, max_value=100)})
    tk = st.selectbox("Details für Team", list(team_names), format_func=team_names.get, key="gk_team")
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**Gegnerische 7m pro Spiel**")
        show_df(S.sevenm_against_games(con, tk))
    with c2:
        st.markdown("**Gehaltene / verworfene gegnerische 7m**")
        show_df(S.sevenm_miss_events(con, tk))

# ------------------------------------------------------------------ Verwaltung
with T_ADM:
    st.subheader("Spielerinnen zusammenführen")
    st.markdown("Für **Namensänderungen** (z. B. nach Heirat), Tippfehler oder Spielerinnen, die im Bericht "
                "ohne Namen stehen („Unbekannt Nr. X“). Alle bisherigen Namen bleiben gespeichert, künftige "
                "Spielberichte werden automatisch richtig zugeordnet.")
    sug = S.merge_suggestions(con, league_id)
    if sug.empty:
        st.success("Keine Vorschläge – es wurden keine wahrscheinlichen Doppel-Einträge gefunden.")
    else:
        st.markdown("**Vorschläge** (gleiche Nummer/ähnlicher Name, nie im selben Spiel):")
        show_df(sug[["Team", "Spielerin 1", "Nummern 1", "Zeitraum 1", "Spielerin 2", "Nummern 2", "Zeitraum 2",
                     "Gründe"]])
        idx = st.selectbox("Vorschlag", range(len(sug)), format_func=lambda i: (
            f"{sug.iloc[i]['Spielerin 1']} + {sug.iloc[i]['Spielerin 2']} ({sug.iloc[i]['Team']})"))
        srow = sug.iloc[idx]
        newname = st.text_input("Anzeigename danach", value=str(srow["Spielerin 2"]), key="sug_name")
        if st.button("Vorschlag übernehmen", type="primary"):
            try:
                S.merge_players(con, int(srow.id2), int(srow.id1), newname)
                st.success("Zusammengeführt.")
                st.rerun()
            except ValueError as e:
                st.error(str(e))

    st.markdown("**Manuell zusammenführen**")
    c1, c2, c3, c4 = st.columns(4)
    mt = c1.selectbox("Team", list(team_names), format_func=team_names.get, key="m_team")
    plist = con.execute("""SELECT p.id, p.name, GROUP_CONCAT(DISTINCT a.number) nr, COUNT(*) n
                           FROM players p JOIN appearances a ON a.player_id=p.id
                           WHERE p.team_id=? GROUP BY p.id ORDER BY p.name""", (mt,)).fetchall()
    plabel = {r[0]: f"{r[1]} (#{r[2]}, {r[3]} Sp.)" for r in plist}
    if len(plabel) >= 2:
        p1 = c2.selectbox("Spielerin (bleibt)", list(plabel), format_func=plabel.get, key="m_p1")
        p2 = c3.selectbox("wird übernommen", [k for k in plabel if k != p1], format_func=plabel.get, key="m_p2")
        nn = c4.text_input("Anzeigename", value=next(r[1] for r in plist if r[0] == p1), key=f"m_name_{p1}")
        if st.button("Zusammenführen"):
            try:
                S.merge_players(con, p1, p2, nn)
                st.success("Zusammengeführt.")
                st.rerun()
            except ValueError as e:
                st.error(str(e))

    with st.expander("Zusammenführung rückgängig machen / umbenennen"):
        c1, c2 = st.columns(2)
        ut = c1.selectbox("Team", list(team_names), format_func=team_names.get, key="u_team")
        multi = con.execute("""SELECT p.id, p.name FROM players p WHERE p.team_id=? ORDER BY p.name""",
                            (ut,)).fetchall()
        if multi:
            up = c2.selectbox("Spielerin", [r[0] for r in multi], format_func=dict(multi).get, key="u_p")
            al = S.player_aliases(con, up)
            c1, c2 = st.columns(2)
            if len(al) > 1:
                sa_ = c1.selectbox("Namen wieder abtrennen", al, key="u_alias")
                if c1.button("Abtrennen"):
                    S.split_alias(con, up, sa_)
                    st.rerun()
            rn = c2.text_input("Neuer Anzeigename", value=dict(multi)[up], key=f"rn_{up}")
            if c2.button("Umbenennen"):
                S.rename_player(con, up, rn)
                st.rerun()

    st.divider()
    st.subheader("Datenqualität")
    warn = S.games(con, league_id)
    warn = warn[warn.Hinweise.notna()]
    if warn.empty:
        st.success("Alle Spielberichte sind vollständig.")
    else:
        st.caption("Bei diesen Spielen passt die Summe der Spielerinnen-Tore nicht zum Endstand "
                   "(Fehler im Original-Spielbericht).")
        show_df(warn[["Datum", "Heim", "Gast", "Ergebnis", "Hinweise"]])
    logp = os.path.join(DATA_DIR, "update.log")
    if os.path.exists(logp):
        with st.expander("Protokoll der Aktualisierungen"):
            with open(logp, encoding="utf-8") as f:
                st.code("".join(f.readlines()[-200:]), language=None)
