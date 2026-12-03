"""Kommandozeile:  agent run "Prüfe alle Inserate und schreib einen Bericht" """

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .agent import Agent
from .guardrail import Guardrail, immer_freigeben, nie_freigeben
from .llm import waehle_llm
from .monitor import Monitor

STANDARD_DATEN = Path(__file__).resolve().parent.parent / "data" / "inserate.json"


def frage_nutzer(aktion: dict) -> bool:
    if not sys.stdin.isatty():
        return False  # ohne Terminal niemals stillschweigend freigeben
    antwort = input(f"\n❓ Freigabe nötig: {aktion}\n   Ausführen? [j/N] ")
    return antwort.strip().lower() in {"j", "ja", "y", "yes"}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="agent", description="Lern-Agent: Inserate prüfen und bewerten")
    sub = p.add_subparsers(dest="befehl", required=True)
    run = sub.add_parser("run", help="Agent mit einem Auftrag starten")
    run.add_argument("auftrag")
    run.add_argument("--daten", type=Path, default=STANDARD_DATEN)
    run.add_argument("--ausgabe", type=Path, default=Path("ausgabe"))
    run.add_argument("--max-runden", type=int, default=3)
    gruppe = run.add_mutually_exclusive_group()
    gruppe.add_argument("--ja", action="store_true", help="Aktionen nach außen ohne Rückfrage freigeben")
    gruppe.add_argument("--nein", action="store_true", help="Aktionen nach außen immer ablehnen")
    args = p.parse_args(argv)

    freigabe = immer_freigeben if args.ja else nie_freigeben if args.nein else frage_nutzer
    llm = waehle_llm()
    monitor = Monitor()
    agent = Agent(llm, Guardrail(freigabe), monitor, args.daten, args.ausgabe, args.max_runden)

    print(f'$ agent run "{args.auftrag}"   (Modell: {llm.name})')
    z = agent.run(args.auftrag)
    print(f"monitor  {monitor.zusammenfassung()}")
    if z.bericht:
        print(f"Bericht: {z.bericht}")
    if z.maengel:
        print("Nicht fertig geworden: " + "; ".join(z.maengel))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
