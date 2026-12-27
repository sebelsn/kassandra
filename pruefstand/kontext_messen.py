"""Wie nah kommen echte Mails an die 8192 Tokens? Je Station, denn jeder Modellaufruf hat sein eigenes Fenster.
Zeigt nur Zahlen, keinen Text."""
import collections, glob, json, os
je = collections.defaultdict(list)
fehler = collections.Counter()
for f in glob.glob(os.path.expanduser("~/.local/share/kassandra/mitschnitte/**/*.json"), recursive=True):
    z = json.load(open(f, encoding="utf-8"))
    for s in z.get("schritte") or []:
        fehler[s["stufe"]] += bool(s.get("fehler"))
        if s.get("tokens_prompt"):
            je[s["stufe"]].append((s["tokens_prompt"], s.get("tokens_antwort", 0)))
print(f"{'Station':22} Anzahl  Fehler  gelesen: Mitte  90 %  größte  geschrieben: Mitte  größte   Summe größte")
for stufe, w in sorted(je.items(), key=lambda x: -max(p + a for p, a in x[1])):
    p, a = sorted(x[0] for x in w), sorted(x[1] for x in w)
    n = len(w)
    print(f"{stufe:22} {n:6}  {fehler[stufe]:6}  {p[n // 2]:14}  {p[n * 9 // 10]:4}  {p[-1]:6}  {a[n // 2]:18}  {a[-1]:6}  {max(x + y for x, y in w):13}")
