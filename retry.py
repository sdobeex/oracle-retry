"""Prova a creare il server Oracle partendo dallo stack salvato.

Lanciato a mano (o dal giro precedente) resta acceso circa 5 ore e mezza e riprova
ogni 5 minuti; poi il workflow lo rilancia da solo. I dati di accesso arrivano dai
Secrets del repository e non vengono mai stampati.

Avvisi su Discord: server creato, tentativi bloccati da un errore (una volta per giro),
tentativi ripartiti, e ogni mattina verso le 9:17 un messaggio "ancora attivi"."""
import datetime as dt
import json
import os
import re
import sys
import time
import urllib.request

import oci

M = oci.resource_manager.models
INTERVALLO = 5 * 60                      # secondi tra un tentativo e l'altro
ORA_SALUTO = dt.time(8, 17)              # 8:17 UTC = 9:17 in Italia (10:17 con l'ora legale)


def ora():
    return dt.datetime.now(dt.timezone.utc)


def stampa(msg):
    print(ora().strftime("%H:%M UTC"), msg, flush=True)


def sistema_chiave(testo):
    """Rimette in ordine la chiave privata incollata nei Secrets: righe a capo di Windows,
    spazi al posto degli a capo, la riga "OCI_API_KEY" che Oracle aggiunge in fondo al file."""
    testo = testo.replace("\r", "").strip()
    m = re.search(r"-----BEGIN ([A-Z ]+)-----(.*?)-----END \1-----", testo, re.S)
    if not m:
        raise ValueError("OCI_KEY non sembra una chiave: devono esserci anche le righe -----BEGIN e -----END.")
    tipo = m.group(1)
    if "PUBLIC" in tipo:
        raise ValueError("In OCI_KEY e' stata incollata la chiave PUBBLICA: serve quella PRIVATA.")
    corpo = re.sub(r"\s+", "", m.group(2))
    righe = [corpo[i:i + 64] for i in range(0, len(corpo), 64)]
    return f"-----BEGIN {tipo}-----\n" + "\n".join(righe) + f"\n-----END {tipo}-----\n"


def pulisci(testo):
    """Toglie gli OCID dai messaggi, perche' i log di un repository pubblico sono visibili."""
    return re.sub(r"ocid1\.[\w.\-]+", "ocid1…", testo)


def discord(msg):
    url = os.environ.get("DISCORD_WEBHOOK", "").strip()
    if not url:
        stampa("(nessun webhook Discord) " + msg)
        return
    try:
        req = urllib.request.Request(
            url,
            data=json.dumps({"content": msg}).encode(),
            headers={"Content-Type": "application/json", "User-Agent": "oracle-retry"},
        )
        urllib.request.urlopen(req, timeout=15)
    except Exception as e:  # l'avviso e' un extra, non deve far fallire i tentativi
        stampa("Avviso Discord non inviato: " + type(e).__name__)


def fermati(motivo):
    """Segnala al workflow di disattivarsi e di non rilanciarsi."""
    stampa(motivo)
    with open(os.environ["GITHUB_OUTPUT"], "a") as f:
        f.write("stop=true\n")


def tentativo(rm, stack):
    """Un tentativo. Restituisce (esito, messaggio) con esito tra:
    salta, riprova, creato, stop."""
    ultimi = rm.list_jobs(stack_id=stack, sort_by="TIMECREATED", sort_order="DESC", limit=1).data
    if ultimi:
        u = ultimi[0]
        if u.lifecycle_state in ("ACCEPTED", "IN_PROGRESS"):
            return "salta", "C'e' gia' un tentativo in corso, salto questo giro."
        if u.operation == "APPLY" and u.lifecycle_state == "SUCCEEDED":
            return "creato", "Il server risulta gia' creato."

    dettagli = M.CreateJobDetails(
        stack_id=stack,
        job_operation_details=M.CreateApplyJobOperationDetails(execution_plan_strategy="AUTO_APPROVED"),
    )
    try:
        job = rm.create_job(dettagli).data
    except oci.exceptions.ServiceError as e:
        if e.status in (409, 429) or e.status >= 500:
            return "riprova", f"Oracle occupato ({e.status} {e.code}), riprovo."
        return "stop", f"Richiesta rifiutata: {e.status} {e.code} - {pulisci(str(e.message))}"

    stato = job.lifecycle_state
    scadenza = time.time() + 15 * 60
    while stato in ("ACCEPTED", "IN_PROGRESS") and time.time() < scadenza:
        time.sleep(15)
        stato = rm.get_job(job.id).data.lifecycle_state

    if stato == "SUCCEEDED":
        return "creato", "SERVER CREATO!"
    if stato in ("ACCEPTED", "IN_PROGRESS"):
        return "riprova", "Il tentativo e' ancora in corso dopo 15 minuti, lo ricontrollo dopo."

    log = rm.get_job_logs_content(job.id).data or ""
    if "capacity" in log.lower():
        return "riprova", "Out of capacity, riprovo tra 5 minuti."
    righe = [pulisci(r) for r in log.splitlines() if "error" in r.lower()][-5:]
    return "stop", f"Errore diverso ({stato}):\n" + "\n".join(righe)


def tentativi_ultime_24_ore(rm, stack):
    soglia = ora() - dt.timedelta(days=1)
    n = 0
    for j in oci.pagination.list_call_get_all_results_generator(
            rm.list_jobs, "record", stack_id=stack, sort_by="TIMECREATED", sort_order="DESC"):
        if j.time_created < soglia:
            break
        n += 1
    return n


def e_ora_del_saluto(prima, adesso):
    """Vero se tra il tentativo precedente e questo e' passata l'ora del messaggio giornaliero."""
    for giorno in (adesso.date(), adesso.date() - dt.timedelta(days=1)):
        momento = dt.datetime.combine(giorno, ORA_SALUTO, tzinfo=dt.timezone.utc)
        if prima < momento <= adesso:
            return True
    return False


def main():
    inizio = time.time()
    durata = float(os.environ.get("MINUTI", "0")) * 60   # 0 = un solo tentativo

    if os.environ.get("PROVA") == "true":
        discord("🧪 Messaggio di prova dei tentativi Oracle: gli avvisi arrivano correttamente.")

    try:
        stack = os.environ["OCI_STACK"].strip()
        config = {
            "user": os.environ["OCI_USER"].strip(),
            "tenancy": os.environ["OCI_TENANCY"].strip(),
            "fingerprint": os.environ["OCI_FINGERPRINT"].strip(),
            "region": os.environ["OCI_REGION"].strip(),
            "key_content": sistema_chiave(os.environ["OCI_KEY"]),
        }
        oci.config.validate_config(config)
        rm = oci.resource_manager.ResourceManagerClient(config)
    except Exception as e:
        discord("⚠️ **Tentativi Oracle fermati**: c'e' un problema con i dati di accesso nei Secrets di GitHub. "
                "Scrivi a Claude.")
        fermati(f"Dati di accesso non validi: {type(e).__name__} - {pulisci(str(e))[:300]}")
        return

    in_errore = False
    prima = ora() - dt.timedelta(minutes=10)
    while True:
        t0 = time.time()
        try:
            esito, msg = tentativo(rm, stack)
            stampa(msg)
            if in_errore:
                discord("✅ Tentativi Oracle ripartiti: l'errore di prima si e' risolto.")
                in_errore = False
            if esito == "creato":
                discord("🎉 **Server Oracle creato!** Apri la console Oracle per vedere l'indirizzo IP, "
                        "poi scrivi a Claude.")
                fermati("Smetto di riprovare.")
                return
            if esito == "stop":
                discord("⚠️ **Tentativi Oracle fermati** per un errore diverso da 'out of capacity'. "
                        "Scrivi a Claude.")
                fermati("Smetto di riprovare.")
                return
        except Exception as e:
            stampa(f"Errore imprevisto: {type(e).__name__} - {pulisci(str(e))[:300]}")
            if not in_errore:
                discord("⚠️ **Tentativi Oracle bloccati** da un errore imprevisto. Continuo a riprovare "
                        "e ti riscrivo quando riparte.")
                in_errore = True

        adesso = ora()
        if durata and e_ora_del_saluto(prima, adesso):
            try:
                n = tentativi_ultime_24_ore(rm, stack)
                stato = "l'ultimo tentativo e' andato in errore ⚠️" if in_errore else "Osaka ancora piena"
                discord(f"🔄 Tentativi Oracle ancora attivi: {n} tentativi nelle ultime 24 ore, {stato}.")
            except Exception as e:
                stampa("Messaggio giornaliero non inviato: " + type(e).__name__)
        prima = adesso

        if not durata or time.time() - inizio + INTERVALLO > durata:
            stampa("Fine di questo giro: il workflow ne lancia subito un altro.")
            return
        time.sleep(max(30, INTERVALLO - (time.time() - t0)))


if __name__ == "__main__":
    main()
