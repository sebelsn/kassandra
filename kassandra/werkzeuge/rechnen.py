"""execute_python: das Modell schreibt ein kurzes Rechenprogramm, Kassandra führt es sicher aus.

Zwei Schutzschichten:
  1. Vorab-Prüfung des Codes (AST): nur Zuweisungen, Rechenarten, Vergleiche, if/else und eine feste
     Liste von Funktionen. Kein Attributzugriff, keine Importe außer „math“, keine Schleifen.
  2. Ausführung in einem eigenen Prozess mit Zeit- und Speicherlimit.
Der Prozess wird frisch gestartet („spawn“) statt vom laufenden Dienst abgezweigt („fork“).
Damit erbt er keine geladenen Bibliotheken, und das Speicherlimit gilt wirklich nur für die Rechnung.
"""

from __future__ import annotations

import ast
import math
import multiprocessing

from . import Kontext, WerkzeugFehler, parameter, werkzeug, zahl

ZEITLIMIT_S = 5.0
SPEICHER_MB = 256

_BINOPS = (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow)
_UNOPS = (ast.UAdd, ast.USub)
_ERLAUBTE_KNOTEN = (
    ast.Module, ast.Assign, ast.AugAssign, ast.Expr, ast.BinOp, ast.UnaryOp, ast.Compare, ast.BoolOp,
    ast.Name, ast.Constant, ast.Call, ast.Load, ast.Store, ast.Tuple, ast.List,
    ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.And, ast.Or, ast.Not, ast.If, ast.IfExp,
    *_BINOPS, *_UNOPS,
)
_MATH = {
    "sqrt": math.sqrt, "pow": math.pow, "log": math.log, "log10": math.log10, "log2": math.log2,
    "ceil": math.ceil, "floor": math.floor, "trunc": math.trunc, "exp": math.exp, "fabs": math.fabs,
    "hypot": math.hypot, "isqrt": math.isqrt, "sin": math.sin, "cos": math.cos, "tan": math.tan,
    "asin": math.asin, "acos": math.acos, "atan": math.atan, "atan2": math.atan2,
    "radians": math.radians, "degrees": math.degrees,
}
_KONSTANTEN = {"pi": math.pi, "e": math.e}
FUNKTIONEN = {"abs": abs, "round": round, "min": min, "max": max, "int": int, "sum": sum, "len": len, **_MATH}
_MATH_NAMEN = set(_MATH) | set(_KONSTANTEN)


class _MathAufloesen(ast.NodeTransformer):
    """Entfernt „import math“ und macht aus math.sqrt den Namen sqrt. Alles andere bleibt und fällt durch die Prüfung."""

    def visit_Import(self, node):
        return None if all(a.name == "math" and a.asname is None for a in node.names) else node

    def visit_ImportFrom(self, node):
        if node.module == "math" and node.level == 0 and all(a.name in _MATH_NAMEN and a.asname is None for a in node.names):
            return None
        return node

    def visit_Attribute(self, node):
        self.generic_visit(node)
        if isinstance(node.value, ast.Name) and node.value.id == "math" and node.attr in _MATH_NAMEN \
                and isinstance(node.ctx, ast.Load):
            return ast.copy_location(ast.Name(id=node.attr, ctx=ast.Load()), node)
        return node


def vorbereiten(code: str) -> ast.Module:
    """Parst und prüft den Code. Wirft WerkzeugFehler mit dem Grund."""
    try:
        baum = ast.parse(code, mode="exec")
    except SyntaxError as e:
        raise WerkzeugFehler(f"Syntaxfehler in Zeile {e.lineno}: {e.msg}") from None
    baum = ast.fix_missing_locations(_MathAufloesen().visit(baum))
    for knoten in ast.walk(baum):
        if not isinstance(knoten, _ERLAUBTE_KNOTEN):
            raise WerkzeugFehler(f"Nicht erlaubt: {type(knoten).__name__} (nur Zuweisungen, Rechnen, if/else)")
        if isinstance(knoten, ast.Call) and not (isinstance(knoten.func, ast.Name) and knoten.func.id in FUNKTIONEN):
            raise WerkzeugFehler(f"Nicht erlaubte Funktion: {ast.unparse(knoten.func)}")
    return _antwort_ergaenzen(baum)


def _antwort_ergaenzen(baum: ast.Module) -> ast.Module:
    """Steht am Ende nur ein Ausdruck und fehlt „answer = …“, wird der Ausdruck zur Antwort."""
    hat_antwort = any(isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "answer" for t in n.targets)
                      for n in ast.walk(baum))
    if not hat_antwort and baum.body and isinstance(baum.body[-1], ast.Expr):
        letzter = baum.body[-1]
        baum.body[-1] = ast.copy_location(ast.Assign(targets=[ast.Name("answer", ast.Store())], value=letzter.value), letzter)
        ast.fix_missing_locations(baum)
    return baum


def _arbeiter(code: str, speicher_mb: int, zeitlimit: float, warteschlange):
    """Läuft im eigenen Prozess."""
    try:
        import resource
        grenze = speicher_mb * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (grenze, grenze))
        resource.setrlimit(resource.RLIMIT_CPU, (int(zeitlimit) + 1, int(zeitlimit) + 1))
    except Exception:
        pass                                    # ohne resource bleibt die AST-Prüfung die Hauptschranke
    namen = {**FUNKTIONEN, **_KONSTANTEN}
    try:
        exec(compile(vorbereiten(code), "<execute_python>", "exec"), {"__builtins__": {}}, namen)
    except WerkzeugFehler as e:
        warteschlange.put({"fehler": str(e)})
        return
    except Exception as e:
        warteschlange.put({"fehler": f"{type(e).__name__}: {e}"})
        return
    if "answer" not in namen:
        warteschlange.put({"fehler": "Keine Variable 'answer' im Code gesetzt"})
        return
    antwort = namen["answer"]
    if isinstance(antwort, bool) or not isinstance(antwort, (int, float)):
        warteschlange.put({"fehler": f"'answer' ist keine Zahl: {antwort!r}"})
        return
    try:
        wert = float(antwort)
    except OverflowError:
        warteschlange.put({"fehler": "Ergebnis zu groß"})
        return
    if not math.isfinite(wert):
        warteschlange.put({"fehler": f"Ergebnis nicht endlich: {wert}"})
        return
    einheit = namen.get("unit")
    warteschlange.put({"wert": wert, "einheit": einheit.strip().lower() if isinstance(einheit, str) else ""})


def ausfuehren_sicher(code: str, zeitlimit: float = ZEITLIMIT_S, speicher_mb: int = SPEICHER_MB) -> dict:
    """Prüft und rechnet. Rückgabe {"wert", "einheit"} oder {"fehler"}."""
    vorbereiten(code)                           # Prüfung schon hier, damit klare Fehler nicht erst im Prozess entstehen
    ctx = multiprocessing.get_context("spawn")
    warteschlange = ctx.Queue()
    prozess = ctx.Process(target=_arbeiter, args=(code, speicher_mb, zeitlimit, warteschlange), daemon=True)
    prozess.start()
    try:
        return warteschlange.get(timeout=zeitlimit + 5)   # +5 s für den Start des Prozesses
    except Exception:
        return {"fehler": f"Zeitlimit ({zeitlimit:.0f} s) überschritten"}
    finally:
        prozess.join(timeout=1)
        if prozess.is_alive():
            prozess.kill()


def _zeitdauer(wert: float, einheit: str) -> str | None:
    """Stunden werden natürlich ausgeschrieben („2 Stunden 15 Minuten“), Minuten bleiben Minuten („180 Minuten“)."""
    if einheit in ("minutes", "minute", "min", "minuten"):
        minuten = round(abs(wert))
        return f"{zahl(minuten)} Minute" + ("" if minuten == 1 else "n")
    if einheit not in ("hours", "hour", "h", "stunde", "stunden"):
        return None
    minuten = round(abs(wert) * 60)
    if minuten < 60:
        return f"{minuten} Minute" + ("" if minuten == 1 else "n")
    h, m = divmod(minuten, 60)
    text = f"{h} Stunde" + ("" if h == 1 else "n")
    return text if m == 0 else text + f" {m} Minute" + ("" if m == 1 else "n")


@werkzeug("execute_python",
          "Führt ein kurzes Python-Programm aus, um eine Rechenaufgabe zu lösen. Nutze benannte Variablen für jede "
          "Zwischengröße, eine Zeile pro Rechenschritt, und weise das Endergebnis am Schluss der Variable 'answer' zu. "
          "Niemals selbst im Kopf rechnen — jede Berechnung MUSS über dieses Tool laufen, auch scheinbar einfache. "
          "Verwende NUR Zuweisungen, Grundrechenarten (+ - * / // ** %), Vergleiche, if/else, and/or/not und die "
          "Funktionen ceil, floor, abs, round, min, max, int, sum, len, sqrt, pow, log, log10, log2, exp, hypot, "
          "sin, cos, tan (Radiant), radians, degrees sowie die Konstanten pi und e — keine Schleifen, keine "
          "Funktionsdefinitionen. 'import math' ist erlaubt, aber nicht nötig.",
          parameter({"code": {"type": "string", "description":
                     "Vollständiger, mehrzeiliger Python-Code mit benannten Variablen, endet mit einer Zuweisung an "
                     "'answer'. Beispiel: 'clips_april = 48\\nclips_may = clips_april / 2\\nanswer = clips_april + clips_may'"}}))
def execute_python(args: dict, k: Kontext) -> dict:
    code = str(args.get("code") or "")
    if not code.strip():
        raise WerkzeugFehler("Kein Code übergeben")
    ergebnis = ausfuehren_sicher(code)
    if "fehler" in ergebnis:
        raise WerkzeugFehler(ergebnis["fehler"])
    wert, einheit = ergebnis["wert"], ergebnis["einheit"]
    dauer = _zeitdauer(wert, einheit)
    text = f"Ergebnis: {dauer}" if dauer else f"Ergebnis: {zahl(wert, 3)}"
    return {"text": text, "wert": wert, "einheit": einheit, "formel": f"{code}\n=> {wert}"}
