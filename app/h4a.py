"""Zugriff auf die oeffentliche Handball4all-Schnittstelle (wird auch von bwhv.org genutzt)."""
import time

import requests

BASE = "https://spo.handball4all.de"
SCHEDULE_URL = BASE + "/service/if_g_json.php"
REPORT_URL = BASE + "/misc/sboPublicReports.php"
HEADERS = {"User-Agent": "Mozilla/5.0 (Handballstatistik, privat)"}

_session = requests.Session()
_session.headers.update(HEADERS)


def fetch_league(og, cl):
    """Liefert Kopfdaten + alle Spiele einer Staffel (ca=1 => komplette Saison)."""
    r = _session.get(SCHEDULE_URL, params={"ca": 1, "cl": cl, "cmd": "ps", "og": og}, timeout=30)
    r.raise_for_status()
    data = r.json()
    if isinstance(data, list):
        data = data[0]
    content = data.get("content", {})
    fg = content.get("futureGames") or {}
    games = fg.get("games", []) if isinstance(fg, dict) else []
    return {
        "head": data.get("head", {}),
        "period": (data.get("menu", {}).get("period", {}) or {}),
        "games": games,
        "teams": content.get("teamsList", []),
    }


def download_report(sgid, target_path, retries=3):
    last = None
    for attempt in range(retries):
        try:
            r = _session.get(REPORT_URL, params={"sGID": sgid}, timeout=60)
            r.raise_for_status()
            if not r.content.startswith(b"%PDF"):
                raise ValueError("Antwort ist kein PDF (Bericht evtl. noch nicht verfuegbar)")
            with open(target_path, "wb") as f:
                f.write(r.content)
            return target_path
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(2 * (attempt + 1))
    raise last
