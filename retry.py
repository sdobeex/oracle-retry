"""Prova a creare il server Oracle partendo dallo stack salvato.
Gira su GitHub Actions ogni 5 minuti. I dati di accesso arrivano dai Secrets
del repository e non vengono mai stampati."""
import json
import os
import re
import sys
import time
import urllib.request

import oci

def sistema_chiave(testo):
    """Rimette in ordine la chiave privata incollata nei Secrets: righe a capo di Windows,
    spazi al posto degli a capo, la riga "OCI_API_KEY" che Oracle aggiunge in fondo al file."""
    testo = testo.replace("\r", "").strip()
    m = re.search(r"-----BEGIN ([A-Z ]+)-----(.*?)-----END \1-----", testo, re.S)
    if not m:
        sys.exit("OCI_KEY non sembra una chiave: devono esserci anche le righe -----BEGIN e -----END.")
    tipo = m.group(1)
    if "PUBLIC" in tipo:
        sys.exit("In OCI_KEY e' stata incollata la chiave PUBBLICA: serve quella PRIVATA (il file .pem scaricato per primo).")
    corpo = re.sub(r"\s+", "", m.group(2))
    righe = [corpo[i:i + 64] for i in range(0, len(corpo), 64)]
    return f"-----BEGIN {tipo}-----\n" + "\n".join(righe) + f"\n-----END {tipo}-----\n"


STACK = os.environ["OCI_STACK"].strip()
CONFIG = {
    "user": os.environ["OCI_USER"].strip(),
    "tenancy": os.environ["OCI_TENANCY"].strip(),
    "fingerprint": os.environ["OCI_FINGERPRINT"].strip(),
    "region": os.environ["OCI_REGION"].strip(),
    "key_content": sistema_chiave(os.environ["OCI_KEY"]),
}
M = oci.resource_manager.models


def pulisci(testo):
    """Toglie gli OCID dai messaggi, perche' i log di un repository pubblico sono visibili."""
    return re.sub(r"ocid1\.[\w.\-]+", "ocid1…", testo)


def discord(msg):
    url = os.environ.get("DISCORD_WEBHOOK", "").strip()
    if not url:
        return
    try:
        req = urllib.request.Request(
            url,
            data=json.dumps({"content": msg}).encode(),
            headers={"Content-Type": "application/json", "User-Agent": "oracle-retry"},
        )
        urllib.request.urlopen(req, timeout=15)
    except Exception as e:  # l'avviso e' un extra, non deve far fallire il tentativo
        print("Avviso Discord non inviato:", type(e).__name__)


def fermati(motivo):
    """Segnala a GitHub di disattivare i tentativi automatici."""
    print(motivo)
    with open(os.environ["GITHUB_OUTPUT"], "a") as f:
        f.write("stop=true\n")


def main():
    oci.config.validate_config(CONFIG)
    rm = oci.resource_manager.ResourceManagerClient(CONFIG)

    ultimi = rm.list_jobs(stack_id=STACK, sort_by="TIMECREATED", sort_order="DESC", limit=1).data
    if ultimi:
        u = ultimi[0]
        if u.lifecycle_state in ("ACCEPTED", "IN_PROGRESS"):
            print("C'e' gia' un tentativo in corso (forse da Cloud Shell), salto questo giro.")
            return
        if u.operation == "APPLY" and u.lifecycle_state == "SUCCEEDED":
            fermati("Il server risulta gia' creato: smetto di riprovare.")
            return

    dettagli = M.CreateJobDetails(
        stack_id=STACK,
        job_operation_details=M.CreateApplyJobOperationDetails(execution_plan_strategy="AUTO_APPROVED"),
    )
    try:
        job = rm.create_job(dettagli).data
    except oci.exceptions.ServiceError as e:
        if e.status in (409, 429) or e.status >= 500:
            print(f"Oracle occupato ({e.status} {e.code}), riprovo al prossimo giro.")
            return
        discord(f"⚠️ Tentativi Oracle fermati: Oracle ha rifiutato la richiesta ({e.status} {e.code}). Controlla GitHub.")
        fermati(f"Richiesta rifiutata: {e.status} {e.code} - {pulisci(str(e.message))}")
        return

    stato = job.lifecycle_state
    scadenza = time.time() + 15 * 60
    while stato in ("ACCEPTED", "IN_PROGRESS") and time.time() < scadenza:
        time.sleep(15)
        stato = rm.get_job(job.id).data.lifecycle_state

    if stato == "SUCCEEDED":
        discord("🎉 **Server Oracle creato!** Apri la console Oracle per vedere l'indirizzo IP, poi scrivi a Claude.")
        fermati("SERVER CREATO!")
        return
    if stato in ("ACCEPTED", "IN_PROGRESS"):
        print("Il tentativo e' ancora in corso dopo 15 minuti, lo ricontrollo al prossimo giro.")
        return

    log = rm.get_job_logs_content(job.id).data or ""
    if "capacity" in log.lower():
        print(f"Out of capacity ({stato}), riprovo al prossimo giro.")
        return

    righe = [pulisci(r) for r in log.splitlines() if "error" in r.lower()][-5:]
    print(f"Errore diverso ({stato}), mi fermo. Ultime righe:")
    print("\n".join(righe))
    discord("⚠️ Tentativi Oracle fermati per un errore diverso da 'out of capacity'. Controlla GitHub.")
    fermati("Errore diverso.")


if __name__ == "__main__":
    main()
