"""Avvisi su Discord per i tentativi Oracle. Gira dopo ogni tentativo.
- se il tentativo e' andato in errore e quello prima no: avvisa che si e' bloccato
- se torna a funzionare dopo un errore: avvisa che e' ripartito
- una volta al giorno: avvisa che e' ancora attivo, con il numero di tentativi
- se lanciato a mano con "prova Discord": manda un messaggio di prova"""
import datetime as dt
import json
import os
import urllib.parse
import urllib.request

REPO = os.environ["GITHUB_REPOSITORY"]
TOKEN = os.environ["GITHUB_TOKEN"]
ESITO = os.environ.get("ESITO", "")          # success / failure del tentativo
EVENTO = os.environ.get("EVENTO", "")
CRON = os.environ.get("CRON", "")
PROVA = os.environ.get("PROVA", "") == "true"
CRON_GIORNALIERO = "17 8 * * *"
LINK = f"https://github.com/{REPO}/actions/runs/{os.environ.get('GITHUB_RUN_ID', '')}"


def github(percorso):
    req = urllib.request.Request(
        f"https://api.github.com/repos/{REPO}/{percorso}",
        headers={"Authorization": f"Bearer {TOKEN}", "Accept": "application/vnd.github+json"},
    )
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)


def discord(msg):
    url = os.environ.get("DISCORD_WEBHOOK", "").strip()
    if not url:
        print("Nessun webhook Discord impostato:", msg)
        return
    req = urllib.request.Request(
        url,
        data=json.dumps({"content": msg}).encode(),
        headers={"Content-Type": "application/json", "User-Agent": "oracle-retry"},
    )
    urllib.request.urlopen(req, timeout=15)
    print("Inviato su Discord:", msg)


def esito_precedente():
    """Esito dell'ultimo tentativo concluso prima di questo (None se non ce ne sono)."""
    runs = github("actions/workflows/tentativi.yml/runs?status=completed&per_page=1").get("workflow_runs", [])
    return runs[0]["conclusion"] if runs else None


def main():
    if PROVA:
        discord("🧪 Messaggio di prova dei tentativi Oracle: gli avvisi arrivano correttamente.")

    prima = esito_precedente()
    guasto = ESITO != "success"   # "skipped" = il tentativo non e' nemmeno partito
    if guasto and prima != "failure":
        discord(f"⚠️ **Tentativi Oracle bloccati**: l'ultimo tentativo e' andato in errore. "
                f"Continuero' a riprovare ma non ti riscrivo finche' non riparte. Dettagli: <{LINK}>")
    elif not guasto and prima == "failure":
        discord("✅ Tentativi Oracle ripartiti: l'errore di prima si e' risolto.")

    if EVENTO == "schedule" and CRON == CRON_GIORNALIERO:
        da = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
        tot = github(f"actions/workflows/tentativi.yml/runs?created=" + urllib.parse.quote(">=" + da) + "&per_page=1").get("total_count", 0)
        stato = "ultimo tentativo andato in errore ⚠️" if guasto else "Osaka ancora piena"
        discord(f"🔄 Tentativi Oracle ancora attivi: {tot} tentativi nelle ultime 24 ore, {stato}.")


if __name__ == "__main__":
    main()
