# Kassandra

Ein lokaler E-Mail-Assistent. Kassandra beantwortet Mails von erlaubten Absendern mit einem Sprachmodell auf dem
eigenen Server und erinnert sich über einzelne Gespräche hinaus. Zurzeit ist das
[Bienenelfe 1.1](https://huggingface.co/Aleph-Alpha/Bienenelfe-1.1) von Aleph Alpha.

![Animation: Eine Mail wird am Smartphone verschickt. Kassandra zerlegt sie, sucht in der Wikipedia den passenden Artikel und schreibt die Antwort.](docs/bilder/kassandra-animation.gif)

*Ein echtes Gespräch mit gemessenen Zeiten, die Antworten sind gekürzt.*

Kassandra ist ein persönliches Projekt und wird laufend weiterentwickelt. Die Anleitungen für Sprachmodell, Kalender und
Vektorsuche folgen noch.

## Die Idee: eine Begleitkarte

Sprachmodelle können sich nur auf eine Sache gut konzentrieren. Also wird die Arbeit aufgeteilt, wie in der Produktion:
Wer Arbeitsumfänge verkleinert und verteilt, macht weniger Fehler.

Das ginge auch in einem einzigen großen Prompt, und moderne Modelle verstecken es in ihrem Denkprozess. Kassandra macht
es sichtbar. Jede Anfrage bekommt eine Begleitkarte, ein JSON-Formular. An jeder Station erledigt das Modell oder ein
Stück Code eine kleine Aufgabe und quittiert sie auf der Karte. Am Ende entsteht aus den gelieferten Informationen das
fertige Produkt: die Antwort.

| Station | Aufgabe |
| --- | --- |
| Analyse | Worum geht es, und welche Werkzeuge werden gebraucht? |
| Werkzeuge | Rechnen, Kalender, Wetter, Zeitkonto und andere; gerechnet wird im Code |
| Nachschlagen | Wikipedia und Wiktionary, ohne Internet |
| Gedächtnis | Was wurde früher schon besprochen? |
| Antwort | Aus dem geprüften Material einen Text formulieren |
| Prüfung | Grammatik und Form |

### Ein Beispiel

> Ich fahre morgen von Hamburg nach München. Wie weit ist das, und brauche ich dort einen Regenschirm?

Das steht danach auf der Karte (gekürzt):

```
Analyse     typ: faktenfrage · werkzeuge: city_distance, weather
            gesucht: Entfernung Hamburg–München und Wetter in München morgen
Werkzeuge   city_distance  →  Luftlinie Hamburg → München: 612 km, keine Fahrstrecke
            weather        →  Donnerstag 24.12.: leichter Regen, 3,7 bis 8,3 °C, Wind bis 27 km/h,
                              12,6 mm, Regenwahrscheinlichkeit 100 %
Zeiten      Analyse 3,3 s · Werkzeuge 1,8 s · Antwort 5,2 s
```

Und das schreibt Kassandra daraus, unverändert:

> Morgen sind es von Hamburg nach München etwa 612 Kilometer Luftlinie, München liegt von Hamburg aus Richtung Süden. Für den
> Regenschirm: ja, den solltest du einpacken, denn für den 24. Dezember ist in München leichter Regen angesagt, mit einer
> Regenwahrscheinlichkeit von 100 Prozent und einer erwarteten Niederschlagsmenge von 12,6 Millimetern. Die Temperaturen liegen
> dann zwischen 3,7 und 8,3 Grad, und der Wind kann bis zu 27 km/h erreichen.

Geht etwas schief, zeigt die Karte, an welcher Station. Dann wird diese eine Station verbessert und nicht das Ganze.

## Wie Kassandra entsteht

Idee, Aufbau und Entscheidungen kommen von mir, den Code schreibt eine KI (Claude) im Gespräch mit mir. Kassandra läuft
auf meinem eigenen Server und beantwortet dort echte Mails.

- **Geprüft wird das Ergebnis.** Ob eine Änderung taugt, entscheide ich an Kassandras Antworten.
- **Erst messen, dann ändern.** Feste Fragenkataloge ([`pruefstand/fragen/`](pruefstand/fragen/)) zeigen, ob etwas hilft.
- **Jede Sonderregel braucht einen Grund.** Er steht in [`regeln.toml`](regeln.toml). Was nichts mehr bringt, fliegt raus.

Konzept und Grundsätze stehen in [`docs/`](docs/).

## Voraussetzungen

- Linux, Python 3.11 oder neuer und [uv](https://docs.astral.sh/uv/) für die Installation
- Ein Sprachmodell-Server mit OpenAI-kompatibler Schnittstelle (llama.cpp `llama-server` mit `--jinja`, oder vLLM)
- Ein Embedding-Dienst (BGE-M3) und ein Reranker mit OpenAI-/vLLM-kompatibler Schnittstelle
- Ein Mail-Konto mit IMAP und SMTP

Bei mir läuft alles auf einem Rechner:

| Teil | Hardware | Belegung |
| --- | --- | --- |
| Sprachmodell: Bienenelfe 1.1 (GGUF, Q4_K_M) in llama.cpp, 8192 Tokens Kontext | Nvidia RTX 4000 Ada, 20 GB | größter Teil des Grafikspeichers, der Rest des Modells im Arbeitsspeicher (`--n-cpu-moe 34`) |
| Embedding: BGE-M3 in vLLM (fp8), davor auf der NPU des Prozessors | dieselbe Nvidia RTX 4000 Ada | |
| Reranker: bge-reranker-v2-m3 in vLLM (fp8) | dieselbe Nvidia RTX 4000 Ada | rund 1 GB Grafikspeicher |
| Arbeitsspeicher | 64 GB DDR5-6400 | |

Alle drei Modelle zusammen belegen rund 19,5 GB Grafikspeicher.

Eine Antwort dauert damit im Schnitt 6 Sekunden (80 Fragen, längste unter 10). Mit weniger Grafikspeicher lassen sich mehr Teile
des Modells in den Arbeitsspeicher legen, dann wird es langsamer. Andere Hardware habe ich nicht ausprobiert.

**Eine Kassandra gehört genau einer Person.** Sie trennt nicht zwischen mehreren Nutzern, was einer erzählt, erinnert sie auch beim nächsten. Unter `erlaubt`
gehören deshalb nur die eigenen Adressen. Nutzen mehrere denselben Server, betreibt jeder seine eigene unter seinem Benutzer, die Modelldienste können sie
sich teilen.

Zugeschnitten ist sie auf meinen Alltag: Sie schreibt Deutsch, kennt die Feiertage in Brandenburg und rechnet mit Schichtarbeit.

## Einrichten

Der Projektordner bleibt reiner Code: Python-Umgebung, Config und Daten liegen an den üblichen Orten im Home-Verzeichnis.
Im Projektordner:

```bash
uv venv ~/.venvs/kassandra
source ~/.venvs/kassandra/bin/activate            # in jedem neuen Terminal, dann gibt es den Befehl "kassandra"
uv pip install -r requirements.txt -e .
mkdir -p ~/.config/kassandra
cp kassandra.beispiel.toml ~/.config/kassandra/kassandra.toml
cp geheim.beispiel.toml    ~/.config/kassandra/geheim.toml && chmod 600 ~/.config/kassandra/geheim.toml
# beide Dateien anpassen, dann:
kassandra pruefen
```

`pyproject.toml` nennt die neun Pakete, die Kassandra selbst braucht. `requirements.txt` hält alle Versionen fest, mit denen sie bei mir läuft, samt dem,
was diese Pakete mitbringen, und schreibt dazu, wer was braucht.

Für das Nachschlagen in der Wikipedia (als ZIM-Datei, auch mit `/kiwix!`) fehlt dann nur noch `[wiki]` in der Config.

Freie Tage und Dienst erkennt Kassandra im Kalender an Stichworten in Titel und Notiz. Zum Anpassen
`cp kalender-stichworte.beispiel.txt ~/.config/kassandra/kalender-stichworte.txt` und die Datei bearbeiten; Änderungen
gelten sofort. `kassandra pruefen` zeigt, welche Einträge wie eingeteilt werden.

Überstunden rechnet Kassandra aus Kontostand und Schichten aus. Dafür `cp zeitkonto.beispiel.txt ~/.config/kassandra/zeitkonto.txt`
und Wochenstunden und Kontostand eintragen; auch hier gelten Änderungen sofort.

`kassandra wochenmail` zeigt, was Kassandra am Sonntag über die nächste Woche schreiben würde. Verschickt wird erst mit
`aktiv = true` unter `[wochenmail]`, und nur, wenn etwas ansteht.

Auf Wunsch endet die Wochenmail mit einem Zitat, jede Woche einem anderen. Sie kommen aus der deutschen
[Wikiquote von Kiwix](https://download.kiwix.org/zim/wikiquote/) (`wikiquote_de_all_nopic`, 16 MB) und bleiben im Wortlaut, das Modell
rührt sie nicht an. Von wem zitiert wird, steht in einer Namensliste:

```bash
cp zitate-autoren.beispiel.txt ~/.config/kassandra/zitate-autoren.txt
kassandra zitate /pfad/zu/wikiquote_de_all_nopic.zim
```

Das Ergebnis ist `~/.local/share/kassandra/zitate.txt`, eine Zeile je Zitat, zum Streichen und Ergänzen.

`kassandra regeln` zeigt alle Sonderregeln (`regeln.toml`): was sie tun, warum es sie gibt und wie oft sie gegriffen haben.
Mit `--kurz` nur eine Zeile je Regel.

Durch `--editable` greifen Änderungen am Code sofort, ohne neue Installation.

| Was | Standardort | Ändern mit |
| --- | --- | --- |
| Config, Geheimnisse | `~/.config/kassandra/` | `--config /pfad/kassandra.toml` oder `KASSANDRA_CONFIG` |
| Daten (Datenbank, Mitschnitte, Protokolle) | `~/.local/share/kassandra/` | `[dienst] datenordner` |

`kassandra pruefen` testet die Konfiguration, jeden Dienst und auch, ob JSON-Schema, Tool-Aufrufe und
das Ein- und Ausschalten des Denkens beim Sprachmodell wirklich funktionieren. `--ohne-mail` überspringt
die IMAP/SMTP-Anmeldung.

## Als Dienst

```bash
kassandra dienst          # von Hand: wartet auf Mails und beantwortet sie (Strg+C beendet)
```

Dauerhaft als systemd-Benutzerdienst: Anleitung oben in `deploy/kassandra.service`. Je beantworteter Mail
liegt das ganze Formular als JSON unter `~/.local/share/kassandra/mitschnitte/` – damit lässt sich jede Antwort
nachvollziehen.

Zum Ausprobieren ohne Mail: `kassandra frage "…"` (mit `--gespraech NAME` samt Gedächtnis) und
`kassandra frage --fragen pruefstand/fragen/benchmark.md` für einen ganzen Fragenkatalog.
Ein ganzes Gespräch im Terminal, ohne Spuren im Gedächtnis: `python pruefstand/gespraech.py`.

## Sicherheit und Daten

**Wie sicher ist der Weg?** Kassandra spricht mit dem Mailanbieter nur verschlüsselt (IMAP Port 993, SMTP Port 465, mindestens
TLS 1.2) und prüft dessen Zertifikat. Stimmt etwas nicht, kommt keine Verbindung zustande. Auf den Weg zwischen zwei Anbietern hat
sie keinen Einfluss; manche bieten an, unverschlüsselte Übertragung abzulehnen. Der Anbieter selbst kann eine Mail beim Eintreffen
lesen, auch wenn er sie danach verschlüsselt ablegt. Man muss ihm also vertrauen. Ende-zu-Ende verschlüsselte Mails (PGP, S/MIME)
kann Kassandra nicht lesen.

**Wer bekommt eine Antwort?** Nur Adressen aus `erlaubt`. Weil sich Absender leicht fälschen lassen, verlangt `absender_pruefung =
"streng"` zusätzlich eine bestandene Prüfung durch SPF, DKIM oder DMARC. Fehlt sie, verarbeitet Kassandra die Mail nicht und
antwortet auch nicht. Geprüft wird beim eigenen Mailanbieter; Kassandra liest sein Ergebnis aus dem obersten
`Authentication-Results`-Kopf. Damit dort kein gefälschter Vermerk zählt, trägt man unter `pruefserver` den Namen des Servers
ein, der prüfen soll. Ein Rest Vertrauen bleibt: Der Anbieter muss selbst prüfen und fremde Vermerke unter seinem Namen entfernen.

**Was kann eine manipulierte Mail anrichten?** Text aus weitergeleiteten Mails kann das Modell täuschen (Prompt Injection), und
sicher verhindern lässt sich das nicht. Begrenzt ist der Schaden: Kassandra antwortet immer nur dem erlaubten Absender, und ihre
Werkzeuge können nachsehen und rechnen, aber keine Termine ändern und keine Mails an andere schicken. Rechenprogramme des Modells
werden vorher geprüft und laufen getrennt mit Zeit- und Speicherlimit. HTML und Bilder aus der Antwort werden unschädlich gemacht.
Den Inhalt einer Antwort auf fremden Text sollte man trotzdem nicht ungeprüft glauben.

**Was wird gespeichert?** Gespräche, gemerkte Fakten und je Mail ein Mitschnitt, alles unverschlüsselt unter
`~/.local/share/kassandra/` und nur für den eigenen Benutzer lesbar. Mitschnitte löscht der Dienst nach 90 Tagen
(`aufbewahren_tage`), abschalten lassen sie sich mit `mitschnitt = false`. Gespräche bleiben, bis man die Datenbank löscht. Fakten
zeigt `/fakten!` und löscht `/vergiss!`.

**Was verlässt den Server?** Die Mails selbst laufen über den Mailanbieter. Fürs Wetter gehen der Ortsname an OpenStreetMap und die
Koordinaten an Open-Meteo, für Kurse das Wertpapier an Yahoo. Alles andere bleibt lokal, sofern auch Sprachmodell, Embedding und
Reranker auf eigenen Rechnern laufen.

## Für Entwicklung

```bash
uv venv /tmp/kassandra-test && uv pip install -p /tmp/kassandra-test/bin/python -e '/pfad/zu/kassandra[test]'
cd /pfad/zu/kassandra && /tmp/kassandra-test/bin/python -m pytest -p no:cacheprovider
```

Die Tests laufen gegen nachgebaute Dienste (`tests/attrappen.py`), ohne echte Modelle.

**Pakete aktualisieren:** Der erste Befehl schreibt die neuesten Versionen in die Liste, der zweite installiert sie. Danach die Tests, dann erst den
Dienst neu starten. Klappt etwas nicht, holt `git restore requirements.txt` die alte Liste zurück, und der zweite Befehl die alten Pakete.

```bash
uv pip compile pyproject.toml --extra kiwix --extra etf --upgrade -o requirements.txt
uv pip install -r requirements.txt
```

Vor jedem `git push` prüft ein Türsteher, ob Persönliches dabei ist (Wohnort, Mailadressen, Passwörter). Einrichten: Anleitung oben
in `deploy/git-hooks/pre-push`. Private Notizen gehören nach `notizen/`, das nicht in Git liegt.

## Lizenz

[MIT](LICENSE). Die benutzten Pakete haben eigene Lizenzen; `libzim` (nur für das Nachschlagen, `[kiwix]`) steht unter der GPL.
