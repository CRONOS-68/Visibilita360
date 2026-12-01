"""Prove del filtro con dati inventati (nessun dato reale)."""

import pytest

from anonimizzatore import (
    _CF_DISPARI, _CF_PARI, Anonimizzatore, codice_fiscale_valido, iban_valido, partita_iva_valida,
)


def _cf(primi15: str) -> str:
    somma = sum((_CF_DISPARI if i % 2 == 0 else _CF_PARI)[c] for i, c in enumerate(primi15))
    return primi15 + chr(ord("A") + somma % 26)


def _piva(primi10: str) -> str:
    return next(primi10 + str(d) for d in range(10) if partita_iva_valida(primi10 + str(d)))


def _iban(bban: str = "X0542811101000000123456") -> str:
    controllo = 98 - int("".join(str(int(c, 36)) for c in bban + "IT00")) % 97
    return f"IT{controllo:02d}{bban}"


CF = _cf("RSSMRA80A01F205")
PIVA = _piva("0123456789")
IBAN = _iban()


@pytest.fixture(scope="module")
def anon():
    return Anonimizzatore()


def test_verifiche_codici():
    assert codice_fiscale_valido(CF)
    assert not codice_fiscale_valido(CF[:-1] + ("A" if CF[-1] != "A" else "B"))
    assert partita_iva_valida(PIVA)
    assert not partita_iva_valida(PIVA[:-1] + str((int(PIVA[-1]) + 1) % 10))
    assert iban_valido(IBAN)
    assert not iban_valido(IBAN[:-1] + "7")


@pytest.mark.parametrize("testo,dato,etichetta", [
    (f"Sono Mario Rossi, codice fiscale {CF}.", "Mario Rossi", "[PERSONA_"),
    (f"Il mio codice fiscale è {CF}.", CF, "[CF_"),
    (f"La partita IVA è {PIVA}, posso dedurre l'auto?", PIVA, "[PIVA_"),
    (f"Accreditate il rimborso sull'IBAN {IBAN}.", IBAN, "[IBAN_"),
    ("Scrivetemi a mario.rossi@example.it per favore.", "mario.rossi@example.it", "[EMAIL_"),
    ("Il mio cellulare è 347 123 4567.", "347 123 4567", "[TELEFONO_"),
    ("L'auto aziendale targata AB 123 CD è a noleggio.", "AB 123 CD", "[TARGA_"),
    ("Abito in via Giuseppe Verdi 12, 20025 Legnano.", "Giuseppe Verdi", "[INDIRIZZO_"),
    ("Sono nata il 15/03/1978.", "15/03/1978", "[DATA_NASCITA_"),
    ("La fattura della Bianchi Costruzioni srl è stata scartata.", "Bianchi Costruzioni", "[AZIENDA_"),
    ("Il dott. Paolo Neri mi ha detto di chiamarvi.", "Paolo Neri", "[PERSONA_"),
])
def test_dato_sostituito(anon, testo, dato, etichetta):
    r = anon.anonimizza(testo)
    assert dato not in r.testo, r.testo
    assert etichetta in r.testo, r.testo


def test_parole_utili_restano(anon):
    testo = "Ho una fattura scartata dallo SdI: devo pagare l'IVA o l'IRPEF entro il 16?"
    assert anon.anonimizza(testo).testo == testo


def test_stessa_persona_stessa_etichetta():
    a = Anonimizzatore()
    r = a.anonimizza("Mario Rossi ha chiamato. Poi Mario Rossi ha scritto a Laura Gialli.")
    assert r.testo.count("[PERSONA_1]") == 2
    assert "[PERSONA_2]" in r.testo


def test_ripristino(anon):
    r = anon.anonimizza(f"Sono Mario Rossi, codice fiscale {CF}.")
    etichetta = next(e for e, v in r.mappa.items() if v == "Mario Rossi")
    risposta = f"Gentile {etichetta}, la sua pratica è in lavorazione."
    assert anon.ripristina(risposta, r.mappa) == "Gentile Mario Rossi, la sua pratica è in lavorazione."


def test_importi_opzionali():
    a = Anonimizzatore(includi_importi=True)
    assert "[IMPORTO_" in a.anonimizza("La fattura è di 1.200,50 €.").testo
