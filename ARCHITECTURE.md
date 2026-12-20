# Architettura e confini

```mermaid
flowchart LR
    GC[Garmin Personal API] --> GJ[Job Garmin]
    WA[WHOOP API v2] --> WJ[Job WHOOP]
    GJ --> FS[(Firestore privato)]
    WJ --> FS
    FS --> WEB[FastAPI + React, accesso privato]
    CSV[Export WHOOP storico] --> R[Import e riconciliazione]
    R --> FS
    FIX[Fixture sintetiche] --> DB[(DuckDB demo)] --> API[FastAPI + React demo]
    DB --> BM[Benchmark template / Ollama locale]
```

## Modello e invarianti

- **Una sorgente per metrica.** Garmin determina i chilometri di corsa; WHOOP determina palestra, sonno e recupero. Una corsa registrata da entrambi contribuisce una sola volta al totale di corsa.
- **Identità stabile.** Gli ID API WHOOP e Garmin guidano gli upsert cloud. Un replay può aggiornare i campi mutabili, ma non aggiunge una seconda copia dello stesso ID. Il CSV storico usa chiavi composte solo nel percorso di import manuale e nella presentazione degli orari già riconciliati.
- **Tempo e provenienza.** Istante UTC e offset WHOOP vengono conservati separatamente. Il sonno è attribuito al giorno locale del risveglio. La riconciliazione del CSV ha rilevato scarti di un'ora legati agli offset osservati, inclusi cambi d'ora e un soggiorno in un altro fuso; il sync API non applica una correzione globale di un'ora.
- **Pubblicazione atomica.** I job validano paginazione, schema, ID, dimensione e checksum prima di pubblicare. Snapshot, cursore e puntatore attivo sono aggiornati insieme; un errore lascia consultabile la versione precedente. L'assenza di un ID in una finestra di replay non lo cancella.
- **Separazione dei dati.** La demo genera record inventati in DuckDB. Il benchmark AI riceve solo fatti derivati da fixture. Snapshot personali, OAuth, account e autorizzazioni cloud restano fuori da repo e CI.

## Percorsi nel codice

| Area | Moduli principali |
| --- | --- |
| Import e metriche locali | `backend/import_whoop.py`, `backend/import_garmin.py`, `backend/weekly.py`, `backend/devices.py` |
| API e dashboard | `backend/api.py`, `frontend/src/` |
| Identità e snapshot WHOOP API | `backend/whoop_api_identity.py`, `backend/whoop_api_window.py`, `backend/whoop_api_snapshot.py` |
| Sync cloud e lettura privata | `backend/cloud_sync_garmin.py`, `backend/cloud_sync_whoop.py`, `backend/cloud_web.py` |
| Demo e benchmark | `portfolio_demo/synthetic_dashboard.py`, `portfolio_demo/fixtures.py`, `portfolio_demo/reports.py` |

Il codice cloud è incluso per mostrare le scelte implementative e i test sintetici. Il deploy personale e la sua configurazione Terraform sono esclusi da questa copia pubblica. Avvia la [demo locale](README.md#prova-la-dashboard-senza-account-o-credenziali) per un percorso riproducibile senza provider esterni.
