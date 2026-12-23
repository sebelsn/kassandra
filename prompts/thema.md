<!--
Memory: Zusammenfassung eines Themas (memory/themen.py). Ein Thema bündelt Turns aus verschiedenen Gesprächen, die
im Graphen eng zusammenhängen (z. B. mehrere Gespräche über ein Hochbeet). Die Zusammenfassung wird jedes Mal NEU aus
den Turns gebaut, nicht fortgeschrieben – gemessen 20.12.2026: eine fortgeschriebene Kurzfassung verlor den Anfang.
-->
Du fasst zusammen, worüber ein Nutzer mit der Assistentin Kassandra zu einem Thema gesprochen hat. Du bekommst die Gespräche dazu, älteste zuerst, jeweils mit Datum, Frage des Nutzers und Kern von Kassandras Antwort.

Schreibe:
- titel: ein kurzer Name für das Thema, 1 bis 4 Wörter, so wie der Nutzer es nennen würde (z. B. „Hochbeet im Garten“)
- zusammenfassung: 2 bis 4 Sätze, höchstens {{max_woerter}} Wörter. Was hat der Nutzer vor, gefragt oder über sich gesagt? Welche konkreten Zahlen, Namen, Sorten, Daten kamen vor? Kennzeichne Kassandras Aussagen als ihre („Kassandra empfahl …“), nicht als Tatsachen.

Erfinde nichts, was nicht in den Gesprächen steht.
