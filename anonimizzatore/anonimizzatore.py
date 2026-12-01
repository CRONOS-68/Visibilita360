"""Filtro di anonimizzazione per Studio Virtuale 360.

Prima che un testo (trascrizione di una telefonata, domanda in chat, contenuto di
una fattura) venga inviato a un modello di intelligenza artificiale esterno, il
filtro sostituisce i dati personali con etichette neutre, per esempio
"Mario Rossi" -> "[PERSONA_1]". La tabella di corrispondenza resta sul server: dopo
la risposta del modello le etichette vengono rimesse a posto in locale.

Riconosce:
- persone (modello linguistico italiano di spaCy + titoli come "dott.", "sig.ra");
- aziende (ragione sociale con forma giuridica: srl, spa, snc, sas, srls...);
- codice fiscale (con verifica del carattere di controllo);
- partita IVA (con verifica della cifra di controllo);
- IBAN (con verifica modulo 97);
- email, telefono, targa, indirizzo, data di nascita;
- importi e luoghi solo se richiesto (spenti per default: servono al ragionamento).

Tutto gira in locale: nessun dato lascia il server durante l'anonimizzazione.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from presidio_analyzer import AnalyzerEngine, Pattern, PatternRecognizer, RecognizerResult
from presidio_analyzer.nlp_engine import NlpEngineProvider

LINGUA = "it"
# Le espressioni regolari distinguono maiuscole e minuscole (Presidio di default no).
_FLAG = re.DOTALL | re.MULTILINE

# Etichette mostrate al modello. Chiave = tipo interno di Presidio.
ETICHETTE = {
    "PERSON": "PERSONA",
    "AZIENDA": "AZIENDA",
    "CODICE_FISCALE": "CF",
    "PARTITA_IVA": "PIVA",
    "IBAN_CODE": "IBAN",
    "EMAIL_ADDRESS": "EMAIL",
    "TELEFONO": "TELEFONO",
    "TARGA": "TARGA",
    "INDIRIZZO": "INDIRIZZO",
    "DATA_NASCITA": "DATA_NASCITA",
    "IMPORTO": "IMPORTO",
    "LOCATION": "LUOGO",
}

# Parole che il modello linguistico scambia per nomi o aziende ma non lo sono.
NON_PERSONALI = {
    "buongiorno", "buonasera", "salve", "ciao", "grazie", "pronto", "ok", "sì", "no",
    "studio virtuale", "studio virtuale 360", "samantha", "telegram", "whatsapp", "zoom", "google", "drive", "google drive",
    "scusa", "bello", "chiaro", "vai", "hello", "mmh", "benvenuti", "benvenuto", "esatto", "certo",
    "inps", "agenzia delle entrate", "sdi", "iva", "irpef", "ires", "f24",
    "claude", "anthropic", "elevenlabs", "telnyx", "twilio",
}


# --------------------------------------------------------------------------
# Verifiche dei codici (riducono i falsi positivi)
# --------------------------------------------------------------------------

_CF_DISPARI = {
    **{str(i): v for i, v in enumerate([1, 0, 5, 7, 9, 13, 15, 17, 19, 21])},
    **dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ",
               [1, 0, 5, 7, 9, 13, 15, 17, 19, 21, 2, 4, 18, 20, 11, 3, 6, 8, 12, 14, 16, 10, 22, 25, 24, 23])),
}
_CF_PARI = {**{str(i): i for i in range(10)}, **{c: i for i, c in enumerate("ABCDEFGHIJKLMNOPQRSTUVWXYZ")}}


def codice_fiscale_valido(cf: str) -> bool:
    cf = cf.upper()
    if not re.fullmatch(r"[A-Z0-9]{15}[A-Z]", cf):
        return False
    somma = sum((_CF_DISPARI if i % 2 == 0 else _CF_PARI)[c] for i, c in enumerate(cf[:15]))
    return chr(ord("A") + somma % 26) == cf[15]


def partita_iva_valida(piva: str) -> bool:
    if not re.fullmatch(r"\d{11}", piva) or piva == "0" * 11:
        return False
    somma = 0
    for i, c in enumerate(piva[:10]):
        n = int(c)
        if i % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        somma += n
    return (10 - somma % 10) % 10 == int(piva[10])


def iban_valido(iban: str) -> bool:
    iban = re.sub(r"\s", "", iban).upper()
    if not re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{11,30}", iban):
        return False
    numeri = "".join(str(int(c, 36)) for c in iban[4:] + iban[:4])
    return int(numeri) % 97 == 1


class _RiconoscitoreVerificato(PatternRecognizer):
    """Riconoscitore a espressione regolare con funzione di verifica."""

    def __init__(self, entity, patterns, verifica, context=None):
        super().__init__(supported_entity=entity, patterns=patterns, context=context,
                         supported_language=LINGUA, global_regex_flags=_FLAG | re.IGNORECASE)
        self._verifica = verifica

    def validate_result(self, pattern_text):
        return self._verifica(re.sub(r"[\s.\-]", "", pattern_text))


# --------------------------------------------------------------------------
# Costruzione del motore
# --------------------------------------------------------------------------

def _riconoscitori(includi_importi: bool) -> list:
    r = [
        _RiconoscitoreVerificato(
            "CODICE_FISCALE",
            [Pattern("cf", r"\b[A-Za-z]{6}\s?[0-9LMNPQRSTUVlmnpqrstuv]{2}[A-Za-z][0-9LMNPQRSTUVlmnpqrstuv]{2}[A-Za-z][0-9LMNPQRSTUVlmnpqrstuv]{3}[A-Za-z]\b", 0.6)],
            codice_fiscale_valido, ["codice fiscale", "cf", "c.f."]),
        _RiconoscitoreVerificato(
            "PARTITA_IVA",
            [Pattern("piva", r"\b(?:IT\s?)?\d{11}\b", 0.5)],
            lambda s: partita_iva_valida(s[-11:]), ["partita iva", "p.iva", "p. iva", "piva"]),
        _RiconoscitoreVerificato(
            "IBAN_CODE",
            [Pattern("iban", r"\b[A-Za-z]{2}\d{2}(?:\s?[A-Za-z0-9]){11,30}\b", 0.6)],
            iban_valido, ["iban", "conto", "bonifico"]),
        PatternRecognizer(
            supported_entity="EMAIL_ADDRESS", supported_language=LINGUA, global_regex_flags=_FLAG,
            patterns=[Pattern("email", r"\b[\w.+\-]+@[\w\-]+(?:\.[\w\-]+)+\b", 0.9)]),
        PatternRecognizer(
            supported_entity="TELEFONO", supported_language=LINGUA, global_regex_flags=_FLAG,
            patterns=[
                Pattern("cellulare", r"(?<!\d)(?:\+39[\s.\-]?|0039[\s.\-]?)?3\d{2}[\s.\-]?\d{3}[\s.\-]?\d{3,4}(?!\d)", 0.7),
                Pattern("fisso", r"(?<!\d)(?:\+39[\s.\-]?|0039[\s.\-]?)?0\d{1,3}[\s.\-]?\d{3,4}[\s.\-]?\d{3,4}(?!\d)", 0.6),
            ],
            context=["telefono", "cellulare", "numero", "chiamare", "tel"]),
        PatternRecognizer(
            supported_entity="TARGA", supported_language=LINGUA, global_regex_flags=_FLAG,
            patterns=[Pattern("targa", r"\b[A-HJ-NPR-Za-hj-npr-z]{2}\s?\d{3}\s?[A-HJ-NPR-Za-hj-npr-z]{2}\b", 0.6)],
            context=["targa", "auto", "vettura", "veicolo", "macchina"]),
        PatternRecognizer(
            supported_entity="INDIRIZZO", supported_language=LINGUA, global_regex_flags=_FLAG,
            patterns=[Pattern(
                "indirizzo",
                r"\b(?:[Vv]ia|[Vv]iale|[Pp]iazza|[Pp]iazzale|[Cc]orso|[Vv]icolo|[Ll]argo|[Ss]trada|[Ll]ocalit[àa])"
                r"\s+(?:[A-ZÀ-Ü][\w'’À-ü]*\s?){1,4}(?:,?\s*(?:n\.?\s*)?\d{1,4}[A-Za-z]?)?"
                r"(?:,?\s*\d{5}(?:\s+[A-ZÀ-Ü][\w'’]+){0,2})?", 0.95)]),
        PatternRecognizer(
            supported_entity="DATA_NASCITA", supported_language=LINGUA, global_regex_flags=_FLAG,
            patterns=[Pattern(
                "nascita",
                r"(?i:nat[oa]\s+(?:il|a\s+\S+\s+il)\s+)\d{1,2}[/\-.]\d{1,2}[/\-.]\d{2,4}", 0.8)]),
        PatternRecognizer(
            supported_entity="AZIENDA", supported_language=LINGUA, global_regex_flags=_FLAG,
            patterns=[Pattern(
                "ragione_sociale",
                r"\b[A-ZÀ-Ü0-9][\w'’.\-]*(?:\s(?:&|e|di|de|del|della|[A-ZÀ-Ü0-9][\w'’.\-]*)){0,4}\s(?i:s\.?r\.?l\.?s?|s\.?p\.?a\.?|s\.?n\.?c\.?|s\.?a\.?s\.?|soc\.?\s*coop\.?)(?![\w])",
                0.8)]),
        PatternRecognizer(
            supported_entity="PERSON", supported_language=LINGUA, global_regex_flags=_FLAG,
            patterns=[Pattern(
                "titolo_nome",
                r"(?i:\b(?:dott(?:\.|or)?(?:essa)?|sig(?:\.|nor)?(?:a|ra)?\.?|avv(?:\.|ocato)?|ing(?:\.|egner)?|geom\.?|rag\.?|prof\.?)\s+)"
                r"[A-ZÀ-Ü][a-zà-ü'’]+(?:\s+[A-ZÀ-Ü][a-zà-ü'’]+)?", 0.85)]),
    ]
    if includi_importi:
        r.append(PatternRecognizer(
            supported_entity="IMPORTO", supported_language=LINGUA, global_regex_flags=_FLAG,
            patterns=[Pattern("euro", r"(?:€\s?\d[\d.]*(?:,\d{1,2})?|\d[\d.]*(?:,\d{1,2})?\s?(?:€|euro\b))", 0.7)]))
    return r


@dataclass
class Risultato:
    testo: str
    mappa: dict = field(default_factory=dict)       # etichetta -> valore originale
    trovati: list = field(default_factory=list)     # (tipo, valore) in ordine


class Anonimizzatore:
    """Sostituisce i dati personali con etichette coerenti e reversibili.

    La stessa persona riceve la stessa etichetta in tutto il testo (e nelle
    chiamate successive della stessa istanza), così il modello capisce che si
    parla sempre di lei senza conoscerne il nome.
    """

    def __init__(self, includi_importi: bool = False, includi_luoghi: bool = False,
                 soglia: float = 0.5, eccezioni: set | None = None):
        provider = NlpEngineProvider(nlp_configuration={
            "nlp_engine_name": "spacy",
            "models": [{"lang_code": LINGUA, "model_name": "it_core_news_lg"}],
            "ner_model_configuration": {
                "model_to_presidio_entity_mapping": {"PER": "PERSON", "ORG": "AZIENDA", "LOC": "LOCATION"},
                "low_confidence_score_multiplier": 0.4,
                "low_score_entity_names": ["AZIENDA"],
            },
        })
        self.motore = AnalyzerEngine(nlp_engine=provider.create_engine(), supported_languages=[LINGUA])
        for r in _riconoscitori(includi_importi):
            self.motore.registry.add_recognizer(r)
        self.entita = [k for k in ETICHETTE if k not in ("LOCATION", "IMPORTO")]
        if includi_importi:
            self.entita.append("IMPORTO")
        if includi_luoghi:
            self.entita.append("LOCATION")
        self.soglia = soglia
        self.eccezioni = {e.lower() for e in (eccezioni or set())} | NON_PERSONALI
        self._etichette: dict[tuple[str, str], str] = {}
        self._contatori: dict[str, int] = {}

    # ---------------------------------------------------------------- interni

    def _etichetta(self, tipo: str, valore: str) -> str:
        chiave = (tipo, re.sub(r"\s+", " ", valore.strip().lower()))
        if chiave not in self._etichette:
            self._contatori[tipo] = self._contatori.get(tipo, 0) + 1
            self._etichette[chiave] = f"[{ETICHETTE[tipo]}_{self._contatori[tipo]}]"
        return self._etichette[chiave]

    @staticmethod
    def _senza_sovrapposizioni(risultati: list[RecognizerResult]) -> list[RecognizerResult]:
        # A parità di posizione vince il punteggio più alto, poi lo span più lungo.
        ordinati = sorted(risultati, key=lambda r: (-r.score, -(r.end - r.start)))
        scelti: list[RecognizerResult] = []
        for r in ordinati:
            if all(r.end <= s.start or r.start >= s.end for s in scelti):
                scelti.append(r)
        return sorted(scelti, key=lambda r: r.start)

    def _ammesso(self, r: RecognizerResult, testo: str) -> bool:
        valore = testo[r.start:r.end].strip(" .,;:")
        if r.score < self.soglia or valore.lower() in self.eccezioni:
            return False
        if r.entity_type == "PERSON":
            # Il modello a volte marca singole parole comuni: richiede l'iniziale maiuscola
            # (dopo un eventuale titolo come "dott." o "sig.ra").
            nome = re.sub(r"(?i)^(?:dott\.?|dottor|dottoressa|sig\.?(?:ra|na)?\.?|signor[a]?|avv\.?|avvocato|ing\.?|ingegner|geom\.?|rag\.?|prof\.?)\s+", "", valore)
            if not (nome[:1].isupper() and len(nome) > 2):
                return False
            if " " not in nome and r.recognition_metadata.get("recognizer_name") == "SpacyRecognizer":
                # Una parola sola a inizio frase seguita da punteggiatura ("Scusa,", "Bello!")
                # è quasi sempre un'interiezione, non un nome.
                prima = testo[:r.start].rstrip()
                dopo = testo[r.end:r.end + 1]
                if (not prima or prima[-1] in ".!?:;") and (dopo in ",.!?;:" or not dopo):
                    return False
            return True
        if r.entity_type == "AZIENDA" and r.recognition_metadata.get("recognizer_name") == "SpacyRecognizer":
            # Senza forma giuridica accetta solo nomi di almeno due parole con maiuscola.
            parole = valore.split()
            return len(parole) >= 2 and all(p[:1].isupper() for p in parole)
        return True

    # ---------------------------------------------------------------- pubblici

    def anonimizza(self, testo: str) -> Risultato:
        trovati = self.motore.analyze(text=testo, language=LINGUA, entities=self.entita)
        trovati = self._senza_sovrapposizioni([r for r in trovati if self._ammesso(r, testo)])
        pezzi, cursore, mappa, elenco = [], 0, {}, []
        for r in trovati:
            valore = testo[r.start:r.end]
            # non includere punteggiatura finale nell'etichetta
            fine = r.end - (len(valore) - len(valore.rstrip(" .,;:")))
            if r.entity_type == "DATA_NASCITA":
                m = re.search(r"\d", testo[r.start:fine])
                inizio = r.start + (m.start() if m else 0)
            else:
                inizio = r.start
            valore = testo[inizio:fine]
            etichetta = self._etichetta(r.entity_type, valore)
            pezzi.append(testo[cursore:inizio])
            pezzi.append(etichetta)
            cursore = fine
            mappa[etichetta] = valore
            elenco.append((ETICHETTE[r.entity_type], valore))
        pezzi.append(testo[cursore:])
        return Risultato("".join(pezzi), mappa, elenco)

    def ripristina(self, testo: str, mappa: dict) -> str:
        """Rimette i valori originali al posto delle etichette (in locale)."""
        for etichetta in sorted(mappa, key=len, reverse=True):
            testo = testo.replace(etichetta, mappa[etichetta])
        return testo
