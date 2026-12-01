# Anonimizzatore – Studio Virtuale 360

Filtro che toglie i dati personali da un testo **prima** che venga mandato a un modello di intelligenza artificiale esterno, e li rimette **dopo**, sul nostro server.

```
Cliente: "Sono Mario Rossi, CF RSSMRA80A01F205X, la fattura della Bianchi Costruzioni srl è stata scartata"
   │
   ▼  anonimizza()          (sul server, in Germania)
"Sono [PERSONA_1], CF [CF_1], la fattura della [AZIENDA_1] è stata scartata"
   │
   ▼  modello AI            (vede solo etichette)
"Gentile [PERSONA_1], la fattura di [AZIENDA_1] va riemessa entro 5 giorni..."
   │
   ▼  ripristina()          (sul server)
"Gentile Mario Rossi, la fattura di Bianchi Costruzioni srl va riemessa entro 5 giorni..."
```

## Cosa riconosce

| Dato | Come | Etichetta |
|---|---|---|
| Persone | modello linguistico italiano (spaCy) + nomi preceduti da titolo (dott., sig.ra, avv., ...) | `[PERSONA_n]` |
| Aziende | ragione sociale con forma giuridica (srl, spa, snc, sas, srls, soc. coop.) | `[AZIENDA_n]` |
| Codice fiscale | forma + verifica del carattere di controllo | `[CF_n]` |
| Partita IVA | 11 cifre + verifica della cifra di controllo | `[PIVA_n]` |
| IBAN | forma + verifica modulo 97 | `[IBAN_n]` |
| Email, telefono (fisso e cellulare), targa | espressioni regolari | `[EMAIL_n]` `[TELEFONO_n]` `[TARGA_n]` |
| Indirizzo | via/piazza/corso... + civico + CAP + città | `[INDIRIZZO_n]` |
| Data di nascita | "nato/nata il gg/mm/aaaa" | `[DATA_NASCITA_n]` |
| Importi, luoghi | **spenti per default** (servono al ragionamento): `Anonimizzatore(includi_importi=True, includi_luoghi=True)` | `[IMPORTO_n]` `[LUOGO_n]` |

La stessa persona riceve sempre la stessa etichetta, così il modello capisce che si parla di lei senza saperne il nome. Le verifiche dei codici (codice fiscale, partita IVA, IBAN) evitano di cancellare numeri qualsiasi.

**Nessuna chiamata di rete**: modello e regole girano in locale. Né il testo né la tabella delle corrispondenze escono dal server.

## Uso

```python
from anonimizzatore import Anonimizzatore

anon = Anonimizzatore()                 # una istanza per conversazione o pratica
r = anon.anonimizza(domanda_cliente)    # r.testo va al modello, r.mappa resta sul server
risposta = chiama_modello(r.testo)
testo_finale = anon.ripristina(risposta, r.mappa)
```

Punti di inserimento nell'orchestratore di Studio Virtuale 360:
1. subito dopo la trascrizione della telefonata e prima di ogni chiamata al modello (smistamento, parere, scelta della risposta pre-registrata);
2. prima di mandare il contenuto delle fatture al modello che le classifica;
3. `ripristina()` solo per il testo che va al commercialista (Telegram/WhatsApp). La **risposta vocale** al cliente deve restare senza dati personali: altrimenti il servizio di sintesi vocale li riceve.

## Installazione

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
python -m spacy download it_core_news_lg
python -m pytest -q
```

Gira su CPU (circa 0,5 GB di RAM per il modello italiano). Nessuna scheda grafica richiesta.

## Limiti noti

- **Il riconoscimento dei nomi non è perfetto.** Su una trascrizione reale di 1 ora e 44 minuti ha trovato tutti i nomi di persona citati, ma ha marcato anche una ventina di parole che non lo sono (nomi di prodotti, parole storpiate dalla trascrizione). Per la privacy un falso positivo costa poco (una parola in meno al modello); un nome sfuggito costa di più. Va controllato con dati veri dei commercialisti prima di andare in produzione.
- **Non copre la voce.** Il filtro lavora sul testo: la telefonata e la trascrizione vengono prima. Per quelle servono un servizio di trascrizione in UE o un modello installato sul server.
- **Non sostituisce i contratti.** Servono comunque gli accordi per il trattamento dei dati con ogni fornitore e una valutazione d'impatto (DPIA).

## Prossimi passi

1. Raccogliere 50-100 domande vere (anonimizzate a mano) dai commercialisti pilota e misurare nomi sfuggiti e falsi positivi.
2. Valutare un secondo modello specializzato nei dati personali (per esempio un modello multilingue per entità PII) affiancato a spaCy.
3. Integrare nell'orchestratore e registrare nei log solo testo anonimo.
