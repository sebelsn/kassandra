"""Türsteher vor git push: Persönliches in neuen Commits hält den Push auf."""
import subprocess
import sys
from pathlib import Path

import pytest

HAKEN = Path(__file__).parent.parent / "deploy" / "git-hooks" / "pre-push"


@pytest.fixture
def repo(tmp_path, monkeypatch):
    ordner, arbeit = tmp_path / "config", tmp_path / "repo"
    ordner.mkdir(), arbeit.mkdir()
    (ordner / "nicht-veroeffentlichen.txt").write_text("# Liste\nMusterstadt   # Wohnort\n", encoding="utf-8")
    (ordner / "kassandra.toml").write_text('erlaubt = ["erika@privat.example"]\n', encoding="utf-8")
    (ordner / "geheim.toml").write_text('passwort = "ganz-geheim-1"\n', encoding="utf-8")
    monkeypatch.setenv("KASSANDRA_CONFIG_ORDNER", str(ordner))

    def git(*a):
        return subprocess.run(["git", "-c", "user.name=K", "-c", "user.email=k@localhost", *a], cwd=arbeit, check=True,
                              capture_output=True, text=True).stdout.strip()

    def commit(text, datei="a.txt", nachricht="Änderung"):
        (arbeit / datei).parent.mkdir(exist_ok=True)
        (arbeit / datei).write_text(text, encoding="utf-8")
        git("add", "-A"), git("commit", "-qm", nachricht)

    def push(*args):
        eingabe = f"refs/heads/main {git('rev-parse', 'HEAD')} refs/heads/main {'0' * 40}\n"
        r = subprocess.run([sys.executable, str(HAKEN), *(args or ("origin", "url"))], cwd=arbeit, input=eingabe,
                           capture_output=True, text=True)
        return r.returncode, r.stderr
    git("init", "-q")
    return ordner, git, commit, push


def test_sauber_geht_durch(repo):
    _, _, commit, push = repo
    commit("Hallo Welt")
    assert push() == (0, "Türsteher: 1 neue Commits geprüft, nichts Persönliches gefunden.\n")


@pytest.mark.parametrize("text, datei, nachricht, erwartet", [
    ("Wetter in MUSTERSTADT", "a.txt", "x", "a.txt: enthält „Musterstadt“"),
    ("an erika@privat.example", "a.txt", "x", "eine Mailadresse aus kassandra.toml"),
    ("p = ganz-geheim-1", "a.txt", "x", "ein Wert aus geheim.toml"),
    ("x", "musterstadt.txt", "x", "musterstadt.txt: enthält"),
    ("x", "notizen/a.md", "x", "gehört nicht ins Repository"),
    ("x", "a.txt", "Test in Musterstadt", "Commit-Text oder Autor: enthält"),
    ("++ Musterstadt", "a.txt", "x", "a.txt: enthält"),
])
def test_persoenliches_haelt_auf(repo, text, datei, nachricht, erwartet):
    _, _, commit, push = repo
    commit(text, datei, nachricht)
    code, meldung = push()
    assert code == 1 and erwartet in meldung and "ganz-geheim-1" not in meldung


def test_auch_wenn_ein_spaeterer_commit_es_entfernt(repo):
    _, _, commit, push = repo
    commit("Musterstadt"), commit("weg")
    assert push()[0] == 1 and push("--alles")[0] == 0


def test_entfernen_und_schon_hochgeladenes_zaehlen_nicht(repo):
    _, git, commit, push = repo
    commit("Musterstadt")
    git("update-ref", "refs/remotes/origin/main", "HEAD")
    commit("weg")
    assert push()[0] == 0


def test_ohne_liste_kein_push(repo):
    ordner, _, commit, push = repo
    commit("x")
    (ordner / "nicht-veroeffentlichen.txt").write_text("# leer\n", encoding="utf-8")
    assert push()[0] == 1
    (ordner / "nicht-veroeffentlichen.txt").unlink()
    code, meldung = push()
    assert code == 1 and "kein Push" in meldung
