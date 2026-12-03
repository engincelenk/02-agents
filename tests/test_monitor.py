import json

import pytest

from agents.monitor import Monitor


def test_zaehlt_tokens_und_fehler(tmp_path):
    m = Monitor()
    with m.messe("a") as x:
        x.input_tokens, x.output_tokens = 100, 20
    with pytest.raises(ValueError):
        with m.messe("b"):
            raise ValueError("kaputt")
    assert m.tokens == 120
    assert len(m.fehler) == 1 and "kaputt" in m.fehler[0].fehler
    m.speichern(tmp_path / "monitor.json")
    assert json.loads((tmp_path / "monitor.json").read_text())["fehler"] == 1
