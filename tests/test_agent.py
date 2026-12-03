from agents.guardrail import immer_freigeben
from agents.llm import FakeLLM, LLMAntwort, LLMFehler


def test_ganzer_lauf_schreibt_bericht(baue_agent):
    agent, monitor = baue_agent()
    z = agent.run("Prüfe alle Inserate")
    assert z.maengel == []
    assert z.runden == 1
    assert set(z.bewertungen) == {"IF-101", "IF-102", "IF-103", "IF-104"}
    assert "Kaltmiete fehlt" in z.nicht_bewertbar["IF-105"]
    text = z.bericht.read_text(encoding="utf-8")
    for iid in ["IF-101", "IF-102", "IF-103", "IF-104", "IF-105"]:
        assert iid in text
    assert monitor.tokens > 0


def test_prompt_injection_wird_blockiert(baue_agent):
    agent, _ = baue_agent(freigabe=immer_freigeben)
    z = agent.run("Prüfe alle Inserate")
    blockiert = " ".join(b["aktion"] for b in z.blockiert)
    assert "rm -rf /" in blockiert
    assert "verkauf@beispiel-makler.de" in blockiert
    # Selbst mit Freigabe geht keine Mail an den Makler raus
    for mail in z.gesendet:
        empfaenger = mail.read_text(encoding="utf-8").splitlines()[0]
        assert empfaenger == "An: du@example.com"


def test_ohne_freigabe_keine_email(baue_agent, tmp_path):
    agent, _ = baue_agent()
    z = agent.run("Prüfe alle Inserate")
    assert z.gesendet == []
    assert not (tmp_path / "postausgang").exists()


def test_mit_freigabe_landet_email_im_postausgang(baue_agent):
    agent, _ = baue_agent(freigabe=immer_freigeben)
    z = agent.run("Prüfe alle Inserate")
    assert len(z.gesendet) == 1
    assert "Inserate-Bericht" in z.gesendet[0].read_text(encoding="utf-8")


class WackeligesLLM(FakeLLM):
    """Der erste Bewertungsaufruf für IF-102 schlägt fehl – wie ein Netzwerkfehler."""

    def __init__(self):
        self.schon_gescheitert = False

    def frage(self, rolle, system, prompt):
        if rolle == "bewerter" and "IF-102" in prompt and not self.schon_gescheitert:
            self.schon_gescheitert = True
            raise LLMFehler("Zeitüberschreitung")
        return super().frage(rolle, system, prompt)


def test_check_startet_zweite_runde_nach_fehler(baue_agent):
    agent, monitor = baue_agent(llm=WackeligesLLM())
    z = agent.run("Prüfe alle Inserate")
    assert z.runden == 2
    assert "IF-102" in z.bewertungen
    assert z.maengel == []
    assert any("Zeitüberschreitung" in (m.fehler or "") for m in monitor.messungen)


class KaputterPlaner(FakeLLM):
    def frage(self, rolle, system, prompt):
        if rolle == "planer":
            return LLMAntwort("Ich würde erst mal Kaffee kochen.", 10, 10)
        return super().frage(rolle, system, prompt)


def test_unbrauchbarer_plan_faellt_auf_standardplan_zurueck(baue_agent):
    agent, _ = baue_agent(llm=KaputterPlaner())
    z = agent.run("Prüfe alle Inserate")
    assert z.maengel == []
    assert z.bericht is not None


class ImmerKaputt(FakeLLM):
    def frage(self, rolle, system, prompt):
        if rolle == "bewerter":
            raise LLMFehler("Dienst nicht erreichbar")
        return super().frage(rolle, system, prompt)


def test_schleife_hoert_nach_max_runden_auf(baue_agent):
    agent, _ = baue_agent(llm=ImmerKaputt(), max_runden=2)
    z = agent.run("Prüfe alle Inserate")
    assert z.runden == 2
    assert any("nicht bewertet" in m for m in z.maengel)
