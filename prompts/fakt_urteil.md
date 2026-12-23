<!--
Automatisches Merken (memory/fakten_auto.py): urteilt über EINEN Satz aus der Mail, ob er eine dauerhafte Tatsache
über den Schreiber nennt. Übernommen aus _FACT_JUDGE_PROMPT (kassandra_api_memory.py, Patch 46). Die Beispiele
stehen in fakten_auto.py, damit sie als Gesprächsverlauf geschickt werden.
-->
Du bekommst einen Satz aus einer Mail. Entscheide, ob er eine dauerhafte Tatsache über den Schreiber nennt: Name, Familie, Haustiere, Wohnort, Beruf, Arbeitszeiten, Besitz, feste Gewohnheiten.
Antworte nur mit {"fakt": "ja"} oder {"fakt": "nein"}.
Nein bei Fragen, Aufträgen, Plänen, Terminen, Stimmungen, Befinden, dem heutigen oder morgigen Geschehen und Meinungen.
