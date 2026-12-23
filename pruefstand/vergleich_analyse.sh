#!/usr/bin/env bash
# Vergleicht die Analyse-Stufe eines älteren Stands mit dem heutigen, über mehrere Kataloge. Nur die Analyse, keine Antworten.
#   pruefstand/vergleich_analyse.sh <commit> [katalog …]
# Nur den heutigen Stand noch einmal:  STAENDE=neu pruefstand/vergleich_analyse.sh <commit>
# Ergebnis: vergleich/alt/*.jsonl und vergleich/neu/*.jsonl im Projektordner (wird von Git ignoriert).
set -euo pipefail
cd "$(dirname "$0")/.."
wurzel=$PWD
commit=${1:?"Bitte einen Commit angeben, z. B. bc2dcd1"}
shift
kataloge=("$@")
[ ${#kataloge[@]} -gt 0 ] || kataloge=(benchmark anschluss hintergrund woerterbuch feiertage zeitkonto planung)
python=${KASSANDRA_PYTHON:-$HOME/.venvs/kassandra/bin/python}
laeufe=${XDG_DATA_HOME:-$HOME/.local/share}/kassandra/laeufe
alt=$(mktemp -d)
trap 'rm -rf "$alt"' EXIT
git archive "$commit" | tar -x -C "$alt"
for stand in ${STAENDE:-alt neu}; do
  ziel=$wurzel/vergleich/$stand
  mkdir -p "$ziel"
  if [ "$stand" = alt ]; then cd "$alt"; else cd "$wurzel"; fi
  for name in "${kataloge[@]}"; do
    echo "== $stand: $name"
    marke=$(mktemp)
    "$python" -m kassandra.start analyse --fragen "$wurzel/pruefstand/fragen/$name.md" | tail -3 || true
    find "$laeufe" -name "analyse-*-$name.jsonl" -newer "$marke" -exec cp {} "$ziel/$name.jsonl" \;
    rm -f "$marke"
  done
done
echo "Fertig: $wurzel/vergleich"
