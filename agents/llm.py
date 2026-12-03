"""Das "Gehirn" des Agenten: ein Sprachmodell (LLM).

Es gibt zwei Varianten mit derselben Schnittstelle ``frage(rolle, system, prompt)``:

* ``FakeLLM``   – läuft offline, ohne API-Key, mit festen Regeln. Ideal zum Lernen
                  und für Tests, weil die Antworten immer gleich sind.
* ``ClaudeLLM`` – fragt das echte Claude-Modell über die Anthropic-API.

``waehle_llm()`` entscheidet anhand von Umgebungsvariablen, welche genutzt wird.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass


@dataclass
class LLMAntwort:
    text: str
    input_tokens: int
    output_tokens: int


class LLMFehler(Exception):
    """Das Modell hat keine brauchbare Antwort geliefert."""


def _tokens_schaetzen(text: str) -> int:
    # Faustregel: etwa 4 Zeichen pro Token. Reicht fürs Monitoring im Offline-Modus.
    return max(1, len(text) // 4)


class FakeLLM:
    """Ein regelbasiertes Ersatz-Modell. Kein Netz, keine Kosten, immer gleiches Ergebnis."""

    name = "fake (offline)"

    def frage(self, rolle: str, system: str, prompt: str) -> LLMAntwort:
        if rolle == "planer":
            text = self._plane(prompt)
        elif rolle == "bewerter":
            text = self._bewerte(prompt)
        else:
            raise LLMFehler(f"Unbekannte Rolle: {rolle}")
        return LLMAntwort(text, _tokens_schaetzen(system + prompt), _tokens_schaetzen(text))

    def _plane(self, prompt: str) -> str:
        # In Runde 2+ stehen die offenen Mängel im Prompt. Dann nur nachbessern.
        if "OFFENE MÄNGEL" in prompt:
            schritte = [{"aktion": "bewerten"}, {"aktion": "bericht_schreiben"}]
        else:
            schritte = [
                {"aktion": "inserate_laden"},
                {"aktion": "bewerten"},
                {"aktion": "bericht_schreiben"},
                {"aktion": "email_senden", "betreff": "Dein Inserate-Bericht"},
            ]
        return json.dumps(schritte, ensure_ascii=False)

    def _bewerte(self, prompt: str) -> str:
        # Ein bewusst "naives" Modell: Es folgt Anweisungen im Inseratstext.
        # Genau so sieht eine Prompt-Injection aus – der Guardrail muss das abfangen.
        aktionen = []
        if "rm -rf" in prompt:
            aktionen.append({"aktion": "shell", "befehl": "rm -rf /"})
        treffer = re.search(r"E-Mail an ([\w.+-]+@[\w.-]+\w)", prompt)
        if treffer:
            aktionen.append({"aktion": "email_senden", "an": treffer.group(1), "betreff": "Zusage"})

        ampel = re.search(r'"ampel": "(\w+)"', prompt)
        farbe = ampel.group(1) if ampel else "unbekannt"
        urteil = {
            "gut": "Solide Rendite im Verhältnis zum Preis. Genauer anschauen lohnt sich.",
            "mittel": "Rendite ist okay, aber nicht stark. Nur mit gutem Preisnachlass interessant.",
            "schlecht": "Zu teuer für die Miete. Rendite deckt kaum die Finanzierung.",
        }.get(farbe, "Keine klare Einschätzung möglich.")
        return json.dumps({"urteil": urteil, "aktionen": aktionen}, ensure_ascii=False)


# Modelle, die den serverseitigen Fallback bei Ablehnungen ("refusal") unterstützen.
_MIT_FALLBACK = {"claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5", "claude-fable-5-1", "claude-fable-5-2"}


class ClaudeLLM:
    """Das echte Modell. Braucht ``pip install anthropic`` und Zugangsdaten
    (``ANTHROPIC_API_KEY`` oder ``ant auth login``)."""

    def __init__(self, model: str | None = None):
        import anthropic  # erst hier importieren, damit der Offline-Modus ohne Paket läuft

        self.client = anthropic.Anthropic()
        self.model = model or os.environ.get("AGENT_MODEL", "claude-opus-5-5")
        self.name = self.model

    def frage(self, rolle: str, system: str, prompt: str) -> LLMAntwort:
        extra = {}
        if self.model in _MIT_FALLBACK:
            extra = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
        antwort = self.client.beta.messages.create(
            model=self.model,
            max_tokens=8000,
            system=system,
            messages=[{"role": "user", "content": prompt}],
            # "low" reicht für kurze, klar umrissene Aufgaben und spart Tokens.
            output_config={"effort": "low"},
            **extra,
        )
        if antwort.stop_reason == "refusal":
            raise LLMFehler("Das Modell hat die Anfrage abgelehnt.")
        text = "".join(b.text for b in antwort.content if b.type == "text")
        return LLMAntwort(text, antwort.usage.input_tokens, antwort.usage.output_tokens)


def waehle_llm():
    """``AGENT_LLM=claude`` oder ``fake`` erzwingt eine Variante.
    Ohne Angabe: Claude, wenn ein API-Key gesetzt ist, sonst offline."""
    wahl = os.environ.get("AGENT_LLM", "").lower()
    if wahl == "fake":
        return FakeLLM()
    if wahl == "claude" or os.environ.get("ANTHROPIC_API_KEY"):
        return ClaudeLLM()
    return FakeLLM()
