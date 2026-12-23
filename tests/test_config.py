import pytest

from kassandra import config
from conftest import GUELTIG


def test_gueltige_config(config_datei):
    k = config.lade(config_datei())
    assert k.mail.login == "k@example.de"              # Standard: wie adresse
    assert k.mail.smtp_server == "imap.example.de"     # Standard: wie imap_server
    assert k.mail.erlaubt == ["ich@example.de"]        # klein geschrieben
    assert k.mail.passwort == "geheim"
    assert k.sprachmodell.server == "llamacpp"
    assert k.warnungen == []


def test_fehlendes_passwort(config_datei):
    with pytest.raises(config.ConfigFehler) as e:
        config.lade(config_datei(geheim=None))
    assert any("Passwort" in f for f in e.value.fehler)


def test_passwort_in_hauptdatei(config_datei):
    text = GUELTIG.replace('absender_pruefung = "streng"', 'absender_pruefung = "streng"\npasswort = "x"')
    with pytest.raises(config.ConfigFehler) as e:
        config.lade(config_datei(text))
    assert any("geheim.toml" in f for f in e.value.fehler)


def test_tippfehler_wird_vorgeschlagen(config_datei):
    k = config.lade(config_datei(GUELTIG.replace("kontext = 8192", "kontekst = 8192")))
    assert any("Meintest du „kontext“" in w for w in k.warnungen)


def test_unbekannter_abschnitt(config_datei):
    k = config.lade(config_datei(GUELTIG + "\n[sprachmodel]\nx = 1\n"))
    assert any("Meintest du [sprachmodell]" in w for w in k.warnungen)


def test_spaetere_abschnitte_erlaubt(config_datei):
    k = config.lade(config_datei(GUELTIG + "\n[vision]\naktiv = true\n"))
    assert k.warnungen == []


def test_denken_je_stufe_und_typ(config_datei):
    k = config.lade(config_datei(GUELTIG + '\n[antwort]\ndenken_je_typ = {{ beschreibung = "medium", frage = "high" }}\n'
                                 '\n[pipeline]\ndenken_in = "antwort"\n'))
    assert k.antwort.denken_fuer("beschreibung") == "medium" and k.antwort.denken_fuer("frage") == "high"
    assert k.antwort.denken_fuer("aufgabe") == "medium" and k.antwort.denken_fuer("berechnung") is None
    assert k.antwort.denken_fuer("bewertung") == "low" and k.analyse.denken == "aus"
    assert any("denken_in gibt es nicht mehr" in w for w in k.warnungen)
    try:
        config.lade(config_datei(GUELTIG + '\n[antwort]\ndenken_je_typ = {{ plaudern = "low", frage = "viel" }}\n'))
        assert False
    except config.ConfigFehler as e:
        assert any("unbekannter Typ „plaudern“" in f for f in e.fehler)
        assert any("denken_je_typ.frage: „viel“" in f for f in e.fehler)


def test_falscher_typ_und_mehrere_fehler(config_datei):
    text = (GUELTIG.replace("kontext = 8192", 'kontext = "viel"')
                   .replace('server = "llamacpp"', "")
                   .replace('modell = "bienenelfe-1.1"', 'modell = "bienenelfe-1.1"\nserver = "ollama"'))
    with pytest.raises(config.ConfigFehler) as e:
        config.lade(config_datei(text))
    assert any("kontext: erwartet ganze Zahl" in f for f in e.value.fehler)
    assert any("ollama" in f for f in e.value.fehler)


@pytest.mark.parametrize("adresse,ok", [
    ("unix:///run/x.sock", True), ("http://localhost:8080", True), ("https://h", True),
    ("unix://run/x.sock", False), ("localhost:8080", False), ("http://", False)])
def test_adressen(adresse, ok):
    assert (config.adresse_pruefen(adresse) is None) == ok


def test_kaputtes_toml(config_datei):
    with pytest.raises(config.ConfigFehler) as e:
        config.lade(config_datei("[mail\nadresse = 1"))
    assert "kein gültiges TOML" in e.value.fehler[0]


def test_datei_fehlt(ordner):
    with pytest.raises(config.ConfigFehler) as e:
        config.lade(ordner / "gibtsnicht.toml")
    assert "nicht gefunden" in e.value.fehler[0]


def test_standardorte(monkeypatch, ordner):
    monkeypatch.delenv("KASSANDRA_CONFIG", raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(ordner / "cfg"))
    monkeypatch.setenv("XDG_DATA_HOME", str(ordner / "share"))
    assert config.finde_datei() == ordner / "cfg" / "kassandra" / "kassandra.toml"
    assert config.Config().datenordner == ordner / "share" / "kassandra"
    monkeypatch.setenv("KASSANDRA_CONFIG", str(ordner / "x.toml"))
    assert config.finde_datei() == ordner / "x.toml"
    assert config.finde_datei(ordner / "y.toml") == ordner / "y.toml"


def test_datenordner_relativ_zur_config(config_datei):
    k = config.lade(config_datei(GUELTIG + '\n[dienst]\ndatenordner = "daten"\n'))
    assert k.datenordner == k.datei.parent / "daten"


def test_ohne_mail_reichen_die_modelle(config_datei):
    nur_modelle = GUELTIG.split("[sprachmodell]")[1]
    k = config.lade(config_datei("[sprachmodell]" + nur_modelle, geheim=None), mail_pruefen=False)
    assert k.sprachmodell.modell == "bienenelfe-1.1"
    with pytest.raises(config.ConfigFehler):
        config.lade(config_datei("[sprachmodell]" + nur_modelle, geheim=None))


def test_neue_dateien_nur_fuer_den_eigenen_benutzer(tmp_path):
    import os
    from kassandra import start
    alt = os.umask(0o022)
    try:
        start.main(["--config", str(tmp_path / "fehlt.toml"), "pruefen", "--ohne-mail"])
        (tmp_path / "neu").write_text("x")
        assert (tmp_path / "neu").stat().st_mode & 0o077 == 0
    finally:
        os.umask(alt)


def test_fehlender_pruefserver_wird_gemeldet(config_datei):
    ohne = GUELTIG.replace('pruefserver = "mx.example.de"\n', "")
    assert ohne != GUELTIG
    k = config.lade(config_datei(ohne))
    assert any("pruefserver fehlt" in w for w in k.warnungen)
