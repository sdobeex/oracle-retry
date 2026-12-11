# oracle-retry

Prova a creare un server Oracle Cloud partendo da uno stack di Resource Manager, finché Oracle non ha capacità libera.

Come gira: un giro lanciato con **Run workflow** resta acceso circa 5 ore e mezza, riprova ogni 5 minuti
e alla fine lancia da solo il giro successivo. Quando il server viene creato avvisa su Discord e si disattiva.

Avvisi su Discord: server creato, tentativi bloccati da un errore (una volta per giro), tentativi ripartiti,
e ogni mattina verso le 9:17 un messaggio "ancora attivi". Per provare gli avvisi:
Actions → Tentativi Oracle → Run workflow → spunta "Manda anche un messaggio di prova su Discord".

Per fermare tutto: Actions → Tentativi Oracle → ⋯ → Disable workflow (e annulla il giro in corso con "Cancel run").

I dati di accesso stanno nei Secrets del repository (Settings → Secrets and variables → Actions):
`OCI_USER`, `OCI_TENANCY`, `OCI_FINGERPRINT`, `OCI_REGION`, `OCI_KEY`, `OCI_STACK`, `DISCORD_WEBHOOK` (facoltativo).
