from pathlib import Path

import pytest

from agents.agent import Agent
from agents.guardrail import Guardrail, nie_freigeben
from agents.llm import FakeLLM
from agents.monitor import Monitor

DATEN = Path(__file__).resolve().parent.parent / "data" / "inserate.json"


@pytest.fixture
def baue_agent(tmp_path):
    """Baut einen Agenten, der offline läuft und nach tmp_path schreibt."""

    def _baue(llm=None, freigabe=nie_freigeben, max_runden=3):
        monitor = Monitor()
        agent = Agent(llm or FakeLLM(), Guardrail(freigabe), monitor, DATEN, tmp_path, max_runden, log=lambda _t: None)
        return agent, monitor

    return _baue
