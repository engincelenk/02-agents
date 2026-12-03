"""Werkzeuge (Tools): normale Python-Funktionen, die der Agent aufrufen darf.

Wichtig: Rechnen macht hier der Code, nicht das Modell. Zahlen aus einem LLM
sind nicht verlässlich, Zahlen aus einer Formel schon.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

KAUFNEBENKOSTEN = 0.10  # grob 10 % (Grunderwerbsteuer, Notar, Makler) – je Bundesland verschieden


class InseratFehler(Exception):
    """Dem Inserat fehlen Daten, die für die Bewertung nötig sind."""


def inserate_laden(pfad: str | Path) -> list[dict]:
    with open(pfad, encoding="utf-8") as f:
        return json.load(f)


def kennzahlen(inserat: dict) -> dict:
    kaufpreis = inserat.get("kaufpreis")
    miete = inserat.get("kaltmiete_monat")
    flaeche = inserat.get("wohnflaeche_qm")
    if not kaufpreis or not miete or not flaeche:
        fehlend = [n for n, w in [("Kaufpreis", kaufpreis), ("Kaltmiete", miete), ("Wohnfläche", flaeche)] if not w]
        raise InseratFehler(f"{', '.join(fehlend)} fehlt")

    jahresmiete = miete * 12
    kosten_jahr = inserat.get("hausgeld_nicht_umlagefaehig", 0) * 12
    gesamtkosten = kaufpreis * (1 + KAUFNEBENKOSTEN)

    brutto = jahresmiete / kaufpreis * 100
    werte = {
        "bruttomietrendite": round(brutto, 2),
        "nettomietrendite": round((jahresmiete - kosten_jahr) / gesamtkosten * 100, 2),
        "kaufpreisfaktor": round(kaufpreis / jahresmiete, 1),
        "preis_pro_qm": round(kaufpreis / flaeche),
    }
    werte["ampel"] = "gut" if brutto >= 5 else "mittel" if brutto >= 4 else "schlecht"
    return werte


def bericht_erstellen(inserate: list[dict], bewertungen: dict, nicht_bewertbar: dict, blockiert: list[dict]) -> str:
    zeilen = [
        "# Inserate-Bericht",
        "",
        f"Erstellt am {datetime.now():%d.%m.%Y %H:%M}. {len(bewertungen)} von {len(inserate)} Inseraten bewertet.",
        "",
        "| Inserat | Ort | Brutto | Netto | Faktor | €/m² | Ampel | Einschätzung |",
        "|---|---|---|---|---|---|---|---|",
    ]
    sortiert = sorted(bewertungen.items(), key=lambda e: e[1]["kennzahlen"]["bruttomietrendite"], reverse=True)
    for iid, b in sortiert:
        k = b["kennzahlen"]
        ort = next(i["ort"] for i in inserate if i["id"] == iid)
        zeilen.append(
            f"| {iid} | {ort} | {k['bruttomietrendite']} % | {k['nettomietrendite']} % | "
            f"{k['kaufpreisfaktor']} | {k['preis_pro_qm']} | {k['ampel']} | {b['urteil']} |"
        )
    if nicht_bewertbar:
        zeilen += ["", "## Nicht bewertbar", ""]
        zeilen += [f"- {iid}: {grund}" for iid, grund in nicht_bewertbar.items()]
    if blockiert:
        zeilen += ["", "## Vom Guardrail blockiert", ""]
        zeilen += [f"- {b['aktion']} ({b.get('quelle', '?')}): {b['grund']}" for b in blockiert]
    zeilen += ["", "_Kennzahlen sind eine grobe Vorprüfung, keine Anlageberatung._", ""]
    return "\n".join(zeilen)


def datei_schreiben(pfad: Path, text: str) -> Path:
    pfad.parent.mkdir(parents=True, exist_ok=True)
    pfad.write_text(text, encoding="utf-8")
    return pfad


def email_senden(ausgabe: Path, an: str, betreff: str, text: str) -> Path:
    """Simuliert: Die Mail wird NICHT verschickt, sondern im Postausgang abgelegt.
    Wer echt senden will, ersetzt nur diese Funktion – der Guardrail bleibt davor."""
    pfad = ausgabe / "postausgang" / f"{datetime.now():%Y%m%d-%H%M%S-%f}.txt"
    return datei_schreiben(pfad, f"An: {an}\nBetreff: {betreff}\n\n{text}")
