"""Der Haupt-Agent: eine Schleife aus PLAN -> ACT -> CHECK.

PLAN   Das Modell entscheidet, welche Schritte nötig sind (als JSON-Liste).
ACT    Der Code führt jeden Schritt aus – aber erst, wenn der Guardrail zustimmt.
CHECK  Der Code prüft das Ergebnis. Fehlt etwas, startet die nächste Runde,
       und das Modell bekommt die Mängel mitgeteilt. Nach ``max_runden`` ist Schluss.
"""

from __future__ import annotations

import json
import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from . import werkzeuge
from .guardrail import Guardrail
from .llm import LLMFehler
from .monitor import Monitor
from .unteragent import bewerte_inserat

PLANER_SYSTEM = (
    "Du planst die Arbeit eines Agenten, der Immobilien-Inserate prüft. Erlaubte Schritte: "
    "inserate_laden, bewerten, bericht_schreiben, email_senden (Felder: betreff). "
    "Antworte nur mit einer JSON-Liste, z. B. "
    '[{"aktion": "inserate_laden"}, {"aktion": "bewerten"}]. '
    "Wenn OFFENE MÄNGEL genannt sind, plane nur die Schritte, die sie beheben."
)

STANDARD_PLAN = [{"aktion": "inserate_laden"}, {"aktion": "bewerten"}, {"aktion": "bericht_schreiben"}]


@dataclass
class Zustand:
    inserate: list[dict] = field(default_factory=list)
    bewertungen: dict = field(default_factory=dict)
    nicht_bewertbar: dict = field(default_factory=dict)
    blockiert: list[dict] = field(default_factory=list)
    bericht: Path | None = None
    gesendet: list[Path] = field(default_factory=list)
    runden: int = 0
    maengel: list[str] = field(default_factory=list)


class Agent:
    def __init__(
        self,
        llm,
        guardrail: Guardrail,
        monitor: Monitor,
        daten: Path,
        ausgabe: Path,
        max_runden: int = 3,
        log: Callable[[str], None] = print,
    ):
        self.llm, self.guardrail, self.monitor = llm, guardrail, monitor
        self.daten, self.ausgabe = Path(daten), Path(ausgabe)
        self.max_runden = max_runden
        self.log = log

    # ── die Schleife ─────────────────────────────────────────────
    def run(self, auftrag: str) -> Zustand:
        z = Zustand()
        for runde in range(1, self.max_runden + 1):
            z.runden = runde
            self.log(f"Runde {runde}   plan -> act -> check")
            for schritt in self.plan(auftrag, z):
                self.act(schritt, z)
            z.maengel = self.check(z)
            if not z.maengel:
                self.log("check ok ✓")
                break
            self.log("check: " + "; ".join(z.maengel))
        self.monitor.speichern(self.ausgabe / "monitor.json")
        return z

    # ── PLAN ─────────────────────────────────────────────────────
    def plan(self, auftrag: str, z: Zustand) -> list[dict]:
        prompt = f"AUFTRAG: {auftrag}"
        if z.maengel:
            prompt += "\nOFFENE MÄNGEL: " + "; ".join(z.maengel)
        try:
            with self.monitor.messe("plan") as m:
                antwort = self.llm.frage("planer", PLANER_SYSTEM, prompt)
                m.input_tokens, m.output_tokens = antwort.input_tokens, antwort.output_tokens
                plan = json.loads(antwort.text[antwort.text.find("[") : antwort.text.rfind("]") + 1])
                if not isinstance(plan, list) or not all(isinstance(s, dict) for s in plan):
                    raise LLMFehler("Plan ist keine Liste von Schritten")
        except (LLMFehler, json.JSONDecodeError) as e:
            # Lieber ein sicherer Standardplan als gar nichts.
            self.log(f"plan unbrauchbar ({e}) -> Standardplan")
            plan = STANDARD_PLAN
        self.log("plan: " + " -> ".join(s.get("aktion", "?") for s in plan))
        return plan

    # ── ACT ──────────────────────────────────────────────────────
    def act(self, schritt: dict, z: Zustand, quelle: str = "planer") -> None:
        entscheidung = self.guardrail.pruefe(schritt, quelle)
        name = schritt.get("aktion", "?")
        if not entscheidung.erlaubt:
            z.blockiert.append({"aktion": _kurz(schritt), "quelle": quelle, "grund": entscheidung.grund})
            self.log(f"⛔ guardrail blockiert: {_kurz(schritt)} ({entscheidung.grund})")
            return
        with self.monitor.messe(f"act {name}"):
            if name == "inserate_laden":
                z.inserate = werkzeuge.inserate_laden(self.daten)
                self.log(f"{len(z.inserate)} Inserate geladen")
            elif name == "bewerten":
                self._bewerten(z)
            elif name == "bericht_schreiben":
                text = werkzeuge.bericht_erstellen(z.inserate, z.bewertungen, z.nicht_bewertbar, z.blockiert)
                z.bericht = werkzeuge.datei_schreiben(self.ausgabe / "bericht.md", text)
                self.log(f"Bericht geschrieben: {z.bericht}")
            elif name == "email_senden":
                an = schritt.get("an") or os.environ.get("AGENT_EMAIL", "du@example.com")
                text = z.bericht.read_text(encoding="utf-8") if z.bericht else "(noch kein Bericht)"
                z.gesendet.append(werkzeuge.email_senden(self.ausgabe, an, schritt.get("betreff", "Bericht"), text))
                self.log(f"E-Mail an {an} in den Postausgang gelegt (simuliert)")

    def _bewerten(self, z: Zustand) -> None:
        offen = [i for i in z.inserate if i["id"] not in z.bewertungen and i["id"] not in z.nicht_bewertbar]
        if not offen:
            return
        # Jeder Unter-Agent bekommt ein Inserat; sie laufen parallel.
        with ThreadPoolExecutor(max_workers=4) as pool:
            ergebnisse = list(pool.map(self._unteragent, offen))
        for nr, (inserat, (ergebnis, fehler)) in enumerate(zip(offen, ergebnisse), 1):
            iid = inserat["id"]
            if ergebnis:
                z.bewertungen[iid] = ergebnis
                self.log(f"  ├─ unter-agent {nr} ({iid}) done ✓")
                # Vorschläge des Unter-Agenten stammen aus dem Inseratstext -> Guardrail
                for vorschlag in ergebnis.pop("aktionen"):
                    self.act(vorschlag, z, quelle="unter-agent")
            elif isinstance(fehler, werkzeuge.InseratFehler):
                z.nicht_bewertbar[iid] = str(fehler)  # dauerhaft: Daten fehlen
                self.log(f"  ├─ unter-agent {nr} ({iid}) nicht bewertbar: {fehler}")
            else:
                self.log(f"  ├─ unter-agent {nr} ({iid}) fehlgeschlagen: {fehler}")  # nächste Runde neu

    def _unteragent(self, inserat: dict):
        try:
            return bewerte_inserat(inserat, self.llm, self.monitor), None
        except Exception as e:  # ein Fehler darf die anderen Unter-Agenten nicht stoppen
            return None, e

    # ── CHECK ────────────────────────────────────────────────────
    def check(self, z: Zustand) -> list[str]:
        """Prüft das Ergebnis mit Code, nicht mit dem Modell."""
        maengel = []
        if not z.inserate:
            maengel.append("keine Inserate geladen")
        offen = [i["id"] for i in z.inserate if i["id"] not in z.bewertungen and i["id"] not in z.nicht_bewertbar]
        if offen:
            maengel.append("nicht bewertet: " + ", ".join(offen))
        if not z.bericht or not z.bericht.exists():
            maengel.append("kein Bericht geschrieben")
        else:
            text = z.bericht.read_text(encoding="utf-8")
            fehlen = [i["id"] for i in z.inserate if i["id"] not in text]
            if fehlen:
                maengel.append("im Bericht fehlen: " + ", ".join(fehlen))
        return maengel


def _kurz(aktion: dict) -> str:
    name = aktion.get("aktion", "?")
    details = " ".join(f"{k}={v}" for k, v in aktion.items() if k != "aktion")
    return f"{name} {details}".strip()
