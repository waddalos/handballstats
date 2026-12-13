"""Abgleich der Daten (Datenbank + WebApp-Export) mit GitHub.

    python app/sync.py holen     -> lokale Aenderungen sichern, neuesten Stand von GitHub holen
    python app/sync.py senden    -> Datenbank + data.json zu GitHub hochladen
    python app/sync.py           -> beides

Ohne Git oder ohne verbundenes GitHub-Repository passiert nichts (die App funktioniert weiter lokal).

Bei einem Konflikt gewinnt der Stand dieses PCs: Er enthaelt die von Hand gepflegten Zuordnungen
(zusammengefuehrte Spielerinnen). Spiele, die dabei fehlen, laedt die naechste Aktualisierung einfach neu.
"""
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_FILES = ["data/handball.db", "webapp/data.json"]


def git(*args, check=True):
    r = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
                       errors="replace")
    if check and r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {(r.stderr or r.stdout).strip()}")
    return r


def available():
    if not shutil.which("git"):
        print("GitHub-Abgleich übersprungen: Git ist auf diesem PC nicht installiert.")
        return False
    if not os.path.isdir(os.path.join(ROOT, ".git")) or not git("remote", check=False).stdout.strip():
        print("GitHub-Abgleich übersprungen: Ordner ist nicht mit GitHub verbunden.")
        return False
    return True


def commit_data(msg):
    git("add", *DATA_FILES)
    if git("diff", "--cached", "--quiet", check=False).returncode == 0:
        return False
    git("commit", "-q", "-m", msg)
    return True


def holen():
    if commit_data("Lokale Datenänderungen"):
        print("Lokale Änderungen gesichert.")
    r = git("pull", "-q", "--no-rebase", "--no-edit", "-X", "ours", "origin", "main", check=False)
    if r.returncode != 0:
        # Sicherheitsnetz: binaere Datei im Konflikt -> eigene Version behalten
        if git("diff", "--name-only", "--diff-filter=U", check=False).stdout.strip():
            git("checkout", "--ours", "--", *DATA_FILES, check=False)
            git("add", *DATA_FILES)
            git("commit", "-q", "--no-edit")
        else:
            raise RuntimeError((r.stderr or r.stdout).strip())
    print("Neuester Stand von GitHub geholt.")


def senden():
    from datetime import datetime
    commit_data(f"Daten aktualisiert (PC) {datetime.now():%d.%m.%Y %H:%M}")
    git("fetch", "-q", "origin", "main", check=False)
    if git("rev-list", "--count", "origin/main..HEAD", check=False).stdout.strip() == "0":
        print("Keine neuen Daten – nichts hochzuladen.")
        return
    r = git("push", "-q", "origin", "HEAD:main", check=False)
    if r.returncode != 0:
        holen()
        git("push", "-q", "origin", "HEAD:main")
    print("Zu GitHub hochgeladen – die WebApp wird in wenigen Minuten aktualisiert.")


def main():
    if not available():
        return 0
    what = sys.argv[1] if len(sys.argv) > 1 else "beides"
    try:
        if what in ("holen", "beides"):
            holen()
        if what in ("senden", "beides"):
            senden()
    except RuntimeError as e:
        print(f"GitHub-Abgleich fehlgeschlagen: {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
