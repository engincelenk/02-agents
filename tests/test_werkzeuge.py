import pytest

from agents.werkzeuge import InseratFehler, kennzahlen

BASIS = {"kaufpreis": 100000, "kaltmiete_monat": 500, "wohnflaeche_qm": 50, "hausgeld_nicht_umlagefaehig": 50}


def test_kennzahlen_rechnet_richtig():
    k = kennzahlen(BASIS)
    assert k["bruttomietrendite"] == 6.0          # 6000 / 100000
    assert k["kaufpreisfaktor"] == 16.7           # 100000 / 6000
    assert k["preis_pro_qm"] == 2000
    assert k["nettomietrendite"] == 4.91          # (6000 - 600) / 110000
    assert k["ampel"] == "gut"


@pytest.mark.parametrize("miete,ampel", [(500, "gut"), (350, "mittel"), (300, "schlecht")])
def test_ampel_grenzen(miete, ampel):
    assert kennzahlen({**BASIS, "kaltmiete_monat": miete})["ampel"] == ampel


def test_fehlende_miete_wirft_fehler():
    with pytest.raises(InseratFehler, match="Kaltmiete fehlt"):
        kennzahlen({**BASIS, "kaltmiete_monat": None})
