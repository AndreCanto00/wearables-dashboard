"""Generate an offline portfolio page from a measured benchmark."""

from html import escape

LABELS = {
    "gym": "Palestra", "sleep": "Sonno", "recovery": "Recupero",
    "coverage": "Copertura", "stable": "Indicatori stabili", None: "Risposta invalida",
}


def report_card(label, data):
    report = data["report"]
    claims = "".join(f"<li>{escape(claim['text'])}</li>" for claim in report["claims"])
    return f"<article><h3>{label}</h3><p><strong>{escape(report['heading'])}</strong></p><ul>{claims}</ul></article>"


def case_panel(row):
    ai = row["ai"]
    template = row["template"]
    fallback = " · fallback attivato" if ai["fallback"] else ""
    return f"""<details>
    <summary>{escape(row['case'].replace('-', ' ').capitalize())}
      <small>Atteso: {LABELS[row['expected_lead']]} · AI: {LABELS[ai['raw_lead']]}{fallback}</small>
    </summary>
    <div class="reports">{report_card('Template', template)}{report_card('AI', ai)}</div>
    </details>"""


def write_showcase(path, result):
    ai, template, env, method = (result[key] for key in ("ai", "template", "environment", "method"))
    metrics = [
        ("Fatti corretti / richiesti",
         f"{template['correct_claims']}/{template['required_claims']}", f"{ai['correct_claims']}/{ai['required_claims']}"),
        ("Priorità corretta",
         f"{template['correct_leads']}/{template['cases']}", f"{ai['correct_leads']}/{ai['cases']}"),
        ("Latenza p50", f"{template['p50_ms']:.3f} ms", f"{ai['p50_ms']:.1f} ms"),
        ("Latenza p95", f"{template['p95_ms']:.3f} ms", f"{ai['p95_ms']:.1f} ms"),
        ("Tariffa API / report", "€0 (locale)", "€0 (locale)"),
        ("Energia stimata / report",
         f"€{template['estimated_energy_eur_per_report']:.10f}", f"€{ai['estimated_energy_eur_per_report']:.8f}"),
    ]
    table = "".join(
        f"<tr><th scope='row'>{label}</th><td>{left}</td><td>{right}</td></tr>" for label, left, right in metrics
    )
    cases = "".join(case_panel(row) for row in result["examples"])
    path.write_text(f"""<!doctype html>
<html lang="it">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Report settimanale · Benchmark</title>
<style>
* {{ box-sizing: border-box }}
body {{ margin: 0; background: #f5f6f1; color: #242a24; font: 16px/1.5 system-ui, sans-serif }}
main {{ max-width: 930px; margin: auto; padding: 48px 22px }}
h1 {{ font-size: clamp(2.2rem, 5vw, 3.5rem); margin: 0; line-height: 1.05; letter-spacing: -.05em }}
h2 {{ margin: 2rem 0 .65rem }}
p {{ margin: .65rem 0 }}
a {{ color: #245537 }}
table {{ border-collapse: collapse; width: 100%; background: white; font-variant-numeric: tabular-nums }}
th, td {{ text-align: left; padding: .65rem .8rem; border-bottom: 1px solid #dce1d7 }}
thead {{ background: #e7eee2 }}
small {{ color: #4a574d }}
details {{ border: 1px solid #dce1d7; border-radius: 8px; background: white; margin-bottom: 8px }}
summary {{ padding: .9rem; cursor: pointer; font-weight: 650 }}
summary small {{ margin-left: .5rem; font-weight: 450 }}
.reports {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; padding: 0 12px 12px }}
article {{ padding: 12px; background: #f5f6f1; border-radius: 6px }}
article h3 {{ margin: 0 }}
article ul {{ padding-left: 1.2rem }}
@media (max-width: 600px) {{ .reports {{ grid-template-columns: 1fr }} }}
</style></head>
<body><main>
<h1>Report settimanale</h1>
<p>Confronto tra template fisso e selezione AI della priorità su {ai['cases']} casi sintetici.</p>
<h2>Risultati</h2>
<table><thead><tr><th scope="col">Misura</th><th scope="col">Template</th><th scope="col">AI</th></tr></thead>
<tbody>{table}</tbody></table>
<p>Il modello {escape(env['model'])} ha scelto la priorità attesa in {ai['raw_correct_leads']}/{ai['cases']} casi prima della validazione.
Fallback attivati in {ai['fallbacks']}/{ai['cases']} casi. Totale token · {ai['total_input_tokens']} in ingresso e {ai['total_output_tokens']} in uscita.</p>
<p><small>Una richiesta per caso dopo una di riscaldamento. La latenza include generazione, validazione e formattazione dal momento in cui i fatti sono pronti. L'energia è una stima a {method['energy_assumption_watts']:g} W e €{method['energy_price_eur_per_kwh']:g}/kWh, senza misurazione elettrica.</small></p>
<h2>Casi e report</h2>
{cases}
<p><a href="benchmark.json">Dati del benchmark per caso</a></p>
</main></body></html>""", encoding="utf-8")
