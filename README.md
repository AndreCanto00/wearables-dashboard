# Allenamento e recupero

Dashboard per confrontare corsa Garmin, allenamenti WHOOP, sonno e recupero su base settimanale. Questo repository contiene **solo codice, test e dati sintetici**. La dashboard personale e le credenziali non sono pubbliche.

[Caso studio](CASE-STUDY.md) · [Architettura](ARCHITECTURE.md) · [Benchmark offline](portfolio/index.html) · [Risultati per caso](portfolio/benchmark.json)

Codice pubblicato con [licenza MIT](LICENSE).

## Prova la dashboard senza account o credenziali

Richiede Python 3.12+, [uv](https://docs.astral.sh/uv/), Node 22+ e npm. Da questa cartella:

```sh
uv sync --locked
uv run --locked python -m portfolio_demo.synthetic_dashboard
npm --prefix frontend ci
npm --prefix frontend run build
WEARABLES_DATABASE="$PWD/.demo-dashboard/dashboard.duckdb" \
  uv run --locked uvicorn backend.api:app --host 127.0.0.1 --port 8000
```

Apri <http://127.0.0.1:8000>. Il generatore crea cinque settimane WHOOP inventate e una corsa Garmin inventata. La stessa corsa è presente anche tra le attività WHOOP: la settimana del **2 febbraio 2026** mostra **5 km e una corsa** nel totale, mentre entrambe le viste dispositivo mantengono il proprio record. Tutti i file generati stanno in `.demo-dashboard/`, esclusa da Git.

Il [benchmark HTML](portfolio/index.html) si apre anche offline e mostra i 12 report sintetici già misurati. Per **rigenerare la variante AI** serve Ollama locale con `qwen2.5:1.5b`:

```sh
ollama pull qwen2.5:1.5b
uv run --locked python -m portfolio_demo
```

Questo secondo comando scrive in `.demo/`; la dashboard e i test funzionano senza Ollama.

## Controlli

```sh
uv run --locked --extra cloud --with pytest python -m pytest -q
npm --prefix frontend ci
npm --prefix frontend run build
```

I 65 test usano fixture e client simulati. La workflow GitHub Actions esegue questi controlli e genera il database della demo; non ha segreti né accesso agli account personali.

## Come funziona

- Garmin contribuisce ai chilometri e alla durata della corsa; WHOOP contribuisce a palestra, sonno e recupero. Le viste dispositivo mostrano comunque tutti i rispettivi record.
- Una settimana si confronta con la mediana delle quattro precedenti. Le metriche del sonno e del recupero richiedono almeno cinque misure; un dato assente resta distinto dallo zero.
- La pipeline locale importa CSV WHOOP e riepiloghi attività Garmin in DuckDB. Il codice cloud mostra snapshot versionati, cursori, upsert per ID API, pubblicazione atomica e refresh token serializzato. L'API WHOOP v2 è la fonte della dashboard **privata**; il CSV storico è conservato per rollback.
- I dati reali non sono necessari per la demo e non devono essere copiati nel repository, nei log o nella CI.

La configurazione del progetto GCP personale, le credenziali, gli snapshot e le procedure operative legate all'account non fanno parte di questa distribuzione. Gli entry point cloud richiedono `WEARABLES_GCP_PROJECT`; prima di qualunque uso su un altro progetto occorre configurare identità, permessi, segreti e destinazione in modo esplicito.

## Stato e limiti

Il 20 dicembre 2026 il primo sync WHOOP programmato nel progetto privato ha completato un task e pubblicato una nuova versione dello snapshot. Il replay ha mantenuto invariati i conteggi aggregati. Il [caso studio](CASE-STUDY.md) distingue prove reali aggregate, test sintetici e punti ancora aperti. In particolare, un allenamento WHOOP API storico assente dal CSV non è ancora classificato; la demo non riproduce dati personali.
