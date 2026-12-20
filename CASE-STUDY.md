# Caso studio: dashboard Garmin e WHOOP

## Domanda di prodotto

Quando cambia il carico di allenamento, voglio capire come cambiano sonno e recupero senza ricostruire ogni settimana a mano. La dashboard confronta fino a otto settimane complete. Ogni settimana usa come riferimento la mediana delle quattro precedenti; una copertura insufficiente non viene scambiata per un valore zero.

## Decisioni tecniche

La corsa viene conteggiata da Garmin e palestra, sonno e recupero da WHOOP. La demo genera entrambe le sorgenti da fixture: una corsa sintetica di **5 km** compare nei due dispositivi, ma contribuisce **una volta** ai chilometri della settimana. Il progetto usa DuckDB per le viste locali, FastAPI e React per l'interfaccia, Firestore con snapshot versionati per la dashboard privata. L'[architettura](ARCHITECTURE.md) descrive i confini.

L'import iniziale WHOOP era da CSV. Prima di attivare l'API v2, la riconciliazione ha associato in modo univoco **449 cicli, 448 recuperi, 452 sonni e 426 allenamenti** CSV. Nei 244 sonni e 239 allenamenti con orari distanti un'ora, inizio e fine si spostavano insieme e l'offset CSV differiva di un'ora da quello API. Questo confronto ha evitato di creare duplicati nello storico. Tre nomi di attività differiscono tra API e CSV, pur con durata e Strain coincidenti nei record associati. L'API è la fonte della dashboard privata; il CSV resta per rollback.

## Prove osservate

| Prova | Risultato | Ambito |
| --- | --- | --- |
| Test automatizzati | **65 passati** | Fixture e client simulati, nessun account reale |
| Build frontend | Riuscita con Vite | Codice pubblico |
| Demo a due sorgenti | UI e viste API rispondono; 5 km, una corsa nel totale | Solo dati sintetici |
| Primo snapshot WHOOP API privato | 452 cicli, 451 recuperi, 455 sonni, 429 allenamenti | Solo conteggi aggregati |
| Primo run automatico WHOOP, 20 dicembre 2026 | Un task riuscito; nuova versione attiva, conteggi invariati | Cloud privato; nessun record o token pubblicato |

## Decisione sull'AI

Ho confrontato un template deterministico con una variante che usa Ollama locale per scegliere la priorità editoriale, mantenendo calcolo dei numeri e rendering dei fatti nel codice. Su **12 scenari sintetici**, entrambe le varianti hanno riportato **36/36 fatti numerici corretti**. Il template ha scelto la priorità attesa in **5/12** casi, la variante AI in **6/12**; la latenza mediana è stata rispettivamente **0,011 ms** e **273,8 ms** nella prova locale. Il template resta la scelta predefinita. Il [benchmark offline](portfolio/index.html) e i [risultati per caso](portfolio/benchmark.json) rendono visibili esempi, errori e metodo.

## Limiti aperti

- Un allenamento API storico non compare nel CSV e non è ancora classificato. I record API successivi alla data dell'export sono attesi; questo caso storico resta documentato separatamente.
- L'accesso privato è stato provato con l'account proprietario e contro richieste anonime. Manca una prova esplicita con un secondo utente autenticato non autorizzato.
- I costi cloud effettivi e una prova operativa con il Mac spento sono ancora da registrare. La demo pubblica non dipende dal cloud.
- Il confronto AI richiede una baseline deterministica che applichi la stessa rubrica editoriale, oltre al template a ordine fisso già misurato.

La repo pubblica contiene il codice e le fixture per riprodurre le prove sintetiche. Date, conteggi e risultati del cloud personale sono riportati solo in forma aggregata.
