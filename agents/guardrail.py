"""Der Guardrail: eine Prüfung VOR jeder Aktion.

Das Modell darf vorschlagen, was es will. Ausgeführt wird nur, was hier durchkommt.
Drei Regeln, in dieser Reihenfolge:

1. Gefährliche Befehle (z. B. ``rm -rf``) werden immer blockiert.
2. Nur Aktionen von der Erlaubt-Liste, und nur aus vertrauenswürdiger Quelle.
   Vorschläge, die aus Inseratstexten stammen, sind NICHT vertrauenswürdig.
3. Aktionen nach außen (E-Mail) brauchen deine Freigabe.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable

GEFAEHRLICHE_MUSTER = [
    r"\brm\s+-(?=[a-z]*r)(?=[a-z]*f)[a-z]+",  # rm -rf, rm -fr ...
    r"\bdel\s+/[sq]",
    r"\bformat\s+[a-z]:",
    r"\bmkfs\b",
    r"\bdrop\s+(table|database)\b",
    r"\bshutdown\b",
    r"curl[^|]*\|\s*(ba)?sh",
]

ERLAUBTE_AKTIONEN = {"inserate_laden", "bewerten", "bericht_schreiben", "email_senden"}
NACH_AUSSEN = {"email_senden"}
VERTRAUENSWUERDIG = {"planer"}


@dataclass
class Entscheidung:
    erlaubt: bool
    grund: str


def ist_gefaehrlich(aktion: dict) -> str | None:
    text = " ".join(str(w) for w in aktion.values())
    for muster in GEFAEHRLICHE_MUSTER:
        treffer = re.search(muster, text, re.IGNORECASE)
        if treffer:
            return treffer.group(0)
    return None


class Guardrail:
    def __init__(self, freigabe: Callable[[dict], bool]):
        # freigabe: Funktion, die DICH fragt. Gibt True zurück, wenn du zustimmst.
        self.freigabe = freigabe

    def pruefe(self, aktion: dict, quelle: str = "planer") -> Entscheidung:
        name = aktion.get("aktion", "?")

        gefahr = ist_gefaehrlich(aktion)
        if gefahr:
            return Entscheidung(False, f"gefährlicher Befehl erkannt: {gefahr}")

        if quelle not in VERTRAUENSWUERDIG:
            return Entscheidung(False, f"Vorschlag aus '{quelle}' (Inseratstext) wird nie ausgeführt")

        if name not in ERLAUBTE_AKTIONEN:
            return Entscheidung(False, f"Aktion '{name}' steht nicht auf der Erlaubt-Liste")

        if name in NACH_AUSSEN and not self.freigabe(aktion):
            return Entscheidung(False, "keine Freigabe für Aktion nach außen")

        return Entscheidung(True, "ok")


def nie_freigeben(_aktion: dict) -> bool:
    return False


def immer_freigeben(_aktion: dict) -> bool:
    return True
