"""Gemeinsame Funktionen: Pfade, Datenbank-Schema, Namensnormalisierung."""
import json
import os
import re
import sqlite3
import unicodedata

APP_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(APP_DIR)
DATA_DIR = os.path.join(ROOT_DIR, "data")
DB_PATH = os.path.join(DATA_DIR, "handball.db")
LEAGUES_FILE = os.path.join(ROOT_DIR, "ligen.json")
PDF_DIR = os.path.join(DATA_DIR, "berichte")

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);

CREATE TABLE IF NOT EXISTS leagues (
    id INTEGER PRIMARY KEY,
    og INTEGER NOT NULL,
    cl INTEGER NOT NULL,
    name TEXT,
    short TEXT,
    season TEXT,
    last_update TEXT,
    UNIQUE (og, cl)
);

CREATE TABLE IF NOT EXISTS teams (
    id INTEGER PRIMARY KEY,
    league_id INTEGER NOT NULL REFERENCES leagues(id),
    name TEXT NOT NULL,          -- Kurzname laut Spielplan
    long_name TEXT,              -- Langname laut Spielbericht
    UNIQUE (league_id, name)
);

CREATE TABLE IF NOT EXISTS games (
    id INTEGER PRIMARY KEY,      -- h4a gID
    league_id INTEGER NOT NULL REFERENCES leagues(id),
    game_no TEXT,
    sgid TEXT,                   -- ID des Spielberichts (0 = keiner)
    date TEXT,                   -- ISO yyyy-mm-dd
    time TEXT,
    home_team_id INTEGER REFERENCES teams(id),
    guest_team_id INTEGER REFERENCES teams(id),
    home_goals INTEGER, guest_goals INTEGER,
    home_ht INTEGER, guest_ht INTEGER,
    home_points INTEGER, guest_points INTEGER,
    venue TEXT, town TEXT,
    spectators INTEGER,
    comment TEXT,
    imported_at TEXT,            -- gesetzt sobald der Spielbericht eingelesen wurde
    import_warnings TEXT
);

CREATE TABLE IF NOT EXISTS players (
    id INTEGER PRIMARY KEY,
    team_id INTEGER NOT NULL REFERENCES teams(id),
    name TEXT NOT NULL           -- Anzeigename
);

-- Jeder Name, unter dem eine Spielerin in einem Team auftaucht, zeigt auf genau eine Spielerin.
-- Dadurch werden Namensaenderungen (Heirat) nach dem Zusammenfuehren automatisch richtig zugeordnet.
CREATE TABLE IF NOT EXISTS player_alias (
    team_id INTEGER NOT NULL,
    name_norm TEXT NOT NULL,
    player_id INTEGER NOT NULL REFERENCES players(id),
    PRIMARY KEY (team_id, name_norm)
);

-- Eine Zeile je Spielerin und Spiel (aus der Mannschaftsliste des Spielberichts)
CREATE TABLE IF NOT EXISTS appearances (
    game_id INTEGER NOT NULL REFERENCES games(id),
    team_id INTEGER NOT NULL REFERENCES teams(id),
    player_id INTEGER NOT NULL REFERENCES players(id),
    number TEXT,
    name_in_report TEXT,
    goals INTEGER DEFAULT 0,
    sm_att INTEGER DEFAULT 0,    -- 7m Versuche
    sm_goals INTEGER DEFAULT 0,  -- 7m Tore
    warnings INTEGER DEFAULT 0,
    twomin INTEGER DEFAULT 0,
    disq INTEGER DEFAULT 0,
    disq_report INTEGER DEFAULT 0,
    PRIMARY KEY (game_id, player_id)
);

-- Spielverlauf
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY,
    game_id INTEGER NOT NULL REFERENCES games(id),
    seq INTEGER,
    clock TEXT,                  -- Uhrzeit
    game_sec INTEGER,            -- Spielzeit in Sekunden
    home_score INTEGER, guest_score INTEGER,
    type TEXT,                   -- GOAL, SM_GOAL, SM_MISS, WARNING, TWOMIN, DISQ, TIMEOUT, OTHER
    team_id INTEGER,
    number TEXT,
    player_id INTEGER,
    is_official INTEGER DEFAULT 0,
    text TEXT,
    man_diff INTEGER             -- nur bei Toren: >0 Ueberzahl, <0 Unterzahl, 0 Gleichzahl
);

-- Ueber-/Unterzahlphasen je Team (aus dem Spielverlauf berechnet): sign 1 = Ueberzahl, -1 = Unterzahl
CREATE TABLE IF NOT EXISTS strength_phases (
    game_id INTEGER NOT NULL REFERENCES games(id),
    team_id INTEGER NOT NULL,
    start_sec INTEGER, end_sec INTEGER,
    sign INTEGER,                -- 1 Ueberzahl, -1 Unterzahl
    max_diff INTEGER,            -- groesste Differenz in der Phase (2 = doppelte Ueberzahl)
    gf INTEGER, ga INTEGER       -- Tore / Gegentore in der Phase
);
CREATE INDEX IF NOT EXISTS ix_phase_game ON strength_phases(game_id);

CREATE INDEX IF NOT EXISTS ix_app_player ON appearances(player_id);
CREATE INDEX IF NOT EXISTS ix_app_team ON appearances(team_id);
CREATE INDEX IF NOT EXISTS ix_ev_game ON events(game_id);
CREATE INDEX IF NOT EXISTS ix_games_league ON games(league_id);
"""


def connect(path=DB_PATH):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.executescript(SCHEMA)
    # Migration: Spielerinnen-Differenz beim Tor (Ueber-/Unterzahl), seit Version 2
    cols = {r[1] for r in con.execute("PRAGMA table_info(events)")}
    if "man_diff" not in cols:
        con.execute("ALTER TABLE events ADD COLUMN man_diff INTEGER")
        con.commit()
    return con


def norm_name(name):
    """Name fuer Vergleiche normalisieren (Gross/Klein, Leerzeichen, Unicode)."""
    s = unicodedata.normalize("NFC", name or "").strip().lower()
    s = re.sub(r"\s+", " ", s)
    return s


def load_leagues():
    with open(LEAGUES_FILE, encoding="utf-8") as f:
        return json.load(f)["ligen"]
