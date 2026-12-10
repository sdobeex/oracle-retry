# oracle-retry

Prova ogni 5 minuti a creare un server Oracle Cloud partendo da uno stack di Resource Manager,
finché Oracle non ha capacità libera. Quando ci riesce avvisa su Discord e si disattiva da solo.

I dati di accesso stanno nei Secrets del repository (Settings → Secrets and variables → Actions):
`OCI_USER`, `OCI_TENANCY`, `OCI_FINGERPRINT`, `OCI_REGION`, `OCI_KEY`, `OCI_STACK`, `DISCORD_WEBHOOK` (facoltativo).

Avvisi su Discord (`notifiche.py`): server creato, tentativi bloccati da un errore (una sola volta finché non riparte),
tentativi ripartiti, e ogni mattina alle 9:17 un messaggio "ancora attivo". Per provare gli avvisi:
Actions → Tentativi Oracle → Run workflow → spunta "Manda anche un messaggio di prova su Discord".
