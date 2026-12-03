"""Monitoring: Was hat der Agent verbraucht, wie lange hat es gedauert, was ging schief?

Jeder LLM-Aufruf und jede Aktion läuft durch ``monitor.messe(name)``.
Am Ende gibt es eine Zusammenfassung und eine ``monitor.json`` zum Nachlesen.
"""

from __future__ import annotations

import json
import threading
import time
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass
class Messung:
    name: str
    dauer_ms: float = 0.0
    input_tokens: int = 0
    output_tokens: int = 0
    fehler: str | None = None


class Monitor:
    def __init__(self):
        self.messungen: list[Messung] = []
        self._lock = threading.Lock()  # Unter-Agenten laufen parallel

    @contextmanager
    def messe(self, name: str):
        m = Messung(name)
        start = time.perf_counter()
        try:
            yield m
        except Exception as e:
            m.fehler = f"{type(e).__name__}: {e}"
            raise
        finally:
            m.dauer_ms = round((time.perf_counter() - start) * 1000, 1)
            with self._lock:
                self.messungen.append(m)

    @property
    def tokens(self) -> int:
        return sum(m.input_tokens + m.output_tokens for m in self.messungen)

    @property
    def fehler(self) -> list[Messung]:
        return [m for m in self.messungen if m.fehler]

    @property
    def latenz_ms(self) -> float:
        llm = [m.dauer_ms for m in self.messungen if m.input_tokens]
        return round(sum(llm) / len(llm), 1) if llm else 0.0

    def zusammenfassung(self) -> str:
        return (
            f"Tokens {self.tokens} | Latenz {self.latenz_ms} ms pro LLM-Aufruf | "
            f"Fehler {len(self.fehler)} | Schritte {len(self.messungen)}"
        )

    def speichern(self, pfad: Path) -> None:
        pfad.parent.mkdir(parents=True, exist_ok=True)
        daten = {
            "tokens": self.tokens,
            "latenz_ms": self.latenz_ms,
            "fehler": len(self.fehler),
            "messungen": [asdict(m) for m in self.messungen],
        }
        pfad.write_text(json.dumps(daten, indent=2, ensure_ascii=False), encoding="utf-8")
