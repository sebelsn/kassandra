"""Datum und Uhrzeit in der Form, die alle Stufen dem Modell mitgeben."""

from datetime import datetime

WOCHENTAGE = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]
MONATE = ["Januar", "Februar", "März", "April", "Mai", "Juni",
          "Juli", "August", "September", "Oktober", "November", "Dezember"]


def zeitstempel(zeit: datetime) -> str:
    """z. B. „[Systemzeit: Sonntag, 20. Dezember 2026, 17:30 Uhr — verbindlich]“"""
    return (f"[Systemzeit: {WOCHENTAGE[zeit.weekday()]}, {zeit.day}. {MONATE[zeit.month - 1]} {zeit.year}, "
            f"{zeit.hour:02d}:{zeit.minute:02d} Uhr — verbindlich]")
