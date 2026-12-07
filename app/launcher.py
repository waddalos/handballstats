"""Startet die Auswertung ohne sichtbares Konsolenfenster
(Windows: ueber pythonw.exe aus 3_Auswertung_starten.bat).

- oeffnet den Browser, sobald der Server bereit ist
- beendet sich selbst, wenn kein Browser-Tab mehr verbunden ist
- laeuft die Auswertung schon, wird nur der Browser geoeffnet
"""
import os
import socket
import sys
import threading
import time
import webbrowser

APP_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(APP_DIR)
PORT = 8501
URL = f"http://localhost:{PORT}"
GRACE_SEC = 15         # so lange darf kein Tab offen sein (z. B. beim Neuladen mit F5)
FIRST_CONNECT_SEC = 180  # wird in dieser Zeit nie ein Tab geoeffnet, beenden

sys.path.insert(0, APP_DIR)
os.chdir(ROOT_DIR)

# pythonw hat keine Konsole -> Ausgaben in eine Logdatei umleiten
os.makedirs(os.path.join(ROOT_DIR, "data"), exist_ok=True)
_log = open(os.path.join(ROOT_DIR, "data", "auswertung.log"), "w", encoding="utf-8", buffering=1)
sys.stdout = sys.stderr = _log


def port_open():
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", PORT)) == 0


def active_sessions():
    from streamlit.runtime import Runtime
    if not Runtime.exists():
        return None
    mgr = Runtime.instance()._session_mgr
    if hasattr(mgr, "num_active_sessions"):
        return mgr.num_active_sessions()
    return len(mgr.list_active_sessions())


def watchdog():
    # warten bis der Server laeuft, dann Browser oeffnen
    for _ in range(120):
        if port_open():
            break
        time.sleep(0.5)
    if not os.environ.get("HANDBALL_NO_BROWSER"):
        webbrowser.open(URL)
    started = time.time()
    seen = False
    empty_since = None
    while True:
        time.sleep(2)
        try:
            n = active_sessions()
        except Exception as e:  # noqa: BLE001
            print("Watchdog:", e)
            continue
        if n is None:
            continue
        if n > 0:
            seen = True
            empty_since = None
            continue
        if not seen:
            if time.time() - started > FIRST_CONNECT_SEC:
                break
            continue
        empty_since = empty_since or time.time()
        if time.time() - empty_since > GRACE_SEC:
            break
    print("Kein Browser-Tab mehr offen - beende.")
    _log.flush()
    os._exit(0)


def main():
    if port_open():
        webbrowser.open(URL)
        return
    from streamlit.web import bootstrap
    flags = {"server.headless": True, "server.port": PORT, "browser.gatherUsageStats": False,
             "client.toolbarMode": "minimal"}
    bootstrap.load_config_options(flag_options=flags)
    threading.Thread(target=watchdog, daemon=True).start()
    bootstrap.run(os.path.join(APP_DIR, "dashboard.py"), False, [], flags)


if __name__ == "__main__":
    main()
