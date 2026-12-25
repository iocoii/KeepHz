# Inizia qui: KeepHz

KeepHz invia al PC lo schermo e l'audio di gioco di un dispositivo HONOR, cercando di mantenerne il display a 120 Hz. La dashboard si apre nel browser: usando una release non devi compilare nulla.

[English](START_HERE.md)

## Cosa serve

- Uno smartphone o tablet HONOR con MagicOS, un cavo USB **dati** e un PC Windows 10/11 o Linux.
- Una connessione Internet per il primo avvio. Il cavo USB deve restare collegato durante la cattura.
- OBS Studio se vuoi trasmettere o registrare con OBS, da installare separatamente.
- Su Linux, Python 3.10 o successivo. Al primo avvio FFmpeg viene scaricato se manca, per anteprima, registrazione e vista dello schermo nel browser; OBS può ricevere il flusso anche senza FFmpeg sul PC.

**Compatibilità:** HONOR MagicPad 2 (ROD2-W09, SM8635, MagicOS 10) è l'unico dispositivo con un benchmark completo. HONOR 200 Pro (ELP-NX9, SM8635, MagicOS 11.0.0) ha "Quick smoke test confirmed (10s capture + 120 Hz panel on MagicOS 11.0.0); full soak & frame-ID benchmark pending". Nessun altro dispositivo ha un risultato completo; i chip diversi da SM8635 non sono stati provati e sono più incerti. Il pulsante **Run doctor** controlla i prerequisiti in circa un minuto: un esito positivo non garantisce la cattura né il mantenimento dei 120 Hz. Gli aggiornamenti del firmware possono cambiare la compatibilità.

## 1. Abilita il debug USB su HONOR

1. Apri **Impostazioni > Info sul dispositivo** e tocca **Numero build** sette volte. Inserisci il codice di sblocco se richiesto.
2. Apri **Impostazioni > Sistema e aggiornamenti > Opzioni sviluppatore** e attiva **Debug USB**.
3. Attiva anche **Consenti debug ADB in modalità solo ricarica**, se presente. Nomi e posizione delle voci possono variare leggermente con la versione di MagicOS.
4. Collega il dispositivo al PC con il cavo USB dati, sblocca lo schermo e accetta **Consentire debug USB?**. Seleziona **Consenti sempre da questo computer** soltanto su un PC di cui ti fidi.

Quando non usi più KeepHz puoi disattivare nuovamente il debug USB.

## 2. Scarica e apri

1. Vai alle [release su GitHub](../../../releases/latest). Scarica `KeepHz-<version>-windows.zip` per Windows oppure `KeepHz-<version>-linux.tar.gz` per Linux. Scegli l'archivio della release, non gli archivi “Source code” di GitHub.
2. Estrai **tutti** i file in una cartella in cui puoi scrivere, per esempio dentro Documenti. Non avviare il programma dall'interno dell'archivio compresso.
3. Su Windows fai doppio clic su **KeepHz.cmd**. Su Linux fai doppio clic su **Start-KeepHz.sh** e scegli **Esegui nel terminale**, se richiesto. Se il gestore file non lo esegue, apri le Proprietà del file, consenti l'esecuzione come programma e riprova. In alternativa apri un terminale nella cartella estratta ed esegui `./Start-KeepHz.sh`.

Al primo avvio vengono scaricati gli strumenti Android, se necessari. Su Windows vengono scaricati anche Python portatile ufficiale e FFmpeg. Tutto resta nella cartella `runtime/` accanto al programma, senza installazioni da amministratore. Lascia aperta la finestra di avvio. Gli avvii successivi riutilizzano i file scaricati.

Linux usa Python di sistema. Se FFmpeg non è installato, al primo avvio viene scaricato in `runtime/ffmpeg`, senza permessi di amministratore. Se preferisci il pacchetto della distribuzione, installa FFmpeg dal gestore software; KeepHz usa la copia di sistema quando c'è. Se il launcher segnala Python mancante, installa Python 3.10 o successivo dal gestore software della distribuzione.

Il browser dovrebbe aprire **http://127.0.0.1:8120**. Se non si apre, visita tu questo indirizzo: è una pagina locale sul tuo PC.

## 3. Controlla e avvia la cattura

1. Premi **Run doctor** e leggi i risultati. Se il dispositivo non compare, sbloccalo e accetta la richiesta di debug USB.
2. Scegli una card di qualità: **Cool** (30 FPS · 4 Mbps), **Balanced** (60 FPS · 10 Mbps, consigliato) oppure **Max** (120 FPS · 30 Mbps). Gli FPS di cattura sono distinti dagli Hz del display: puoi registrare a 30 FPS mentre il pannello rimane a 120 Hz. **Advanced** permette di impostare FPS, bitrate e audio gain.
3. L'audio è di default su **All device audio**. Usa **Single app (isolated audio)** solo se vuoi isolare un'app: scegli l'app aperta sul dispositivo, selezionala dalla lista di app recenti/in esecuzione oppure digita il package.
4. Premi **Start engine**. Usa **Preview** per una finestra sul PC, **Show tablet screen** per vedere il tablet nel browser oppure collega OBS come descritto sotto. La dashboard mostra frequenza osservata del pannello, temperature e FPS dell'app in primo piano da SurfaceFlinger; non misura l'identità dei frame.
5. La riga **Recordings folder** mostra dove vengono salvati i file e ha il pulsante **Open folder**. Premi **Record** dopo aver avviato il motore per salvare `keephz_<date>_<time>_<fps>fps.mp4` lì. Durante la registrazione un badge **REC** mostra tempo e dimensione; al termine compare `Last saved: <file>`. La fascia di stato in alto dice sempre se KeepHz è fermo, in anteprima, in registrazione o in errore.

**Attenzione al calore.** Le sessioni lunghe possono causare surriscaldamento, limitazioni delle prestazioni e calo della frequenza del display. Mantieni il dispositivo ventilato, usa impostazioni di cattura più leggere e fai una pausa se le temperature salgono. I 120 Hz continuativi non sono garantiti. Il test riuscito di 30 minuti del progetto usava raffreddamento attivo e cattura a 30 FPS.

## Collega OBS

Avvia prima il motore di KeepHz. In OBS:

1. In **Fonti**, premi **+ > Fonte multimediale** e crea una fonte.
2. Disattiva **File locale**.
3. Come **Ingresso** inserisci `tcp://127.0.0.1:12347?listen=0`.
4. Come **Formato ingresso** inserisci `mpegts` e attiva la decodifica hardware, se disponibile.
5. Conferma. La stessa fonte contiene video e audio di gioco: normalmente non serve correggere manualmente la sincronizzazione.

## Come chiudere

Termina eventuali anteprime o registrazioni con **Finish current task** (il pulsante nomina l'attività in corso), poi premi **Stop engine** per ripristinare le impostazioni di cattura del dispositivo. Nella finestra di avvio premi **Ctrl+C** per fermare la dashboard. Chiudere soltanto il browser non interrompe la cattura.

## Problemi comuni

| Cosa succede | Cosa fare |
|---|---|
| Nessun dispositivo o “unauthorized” | Sblocca il dispositivo, controlla il debug USB e accetta la richiesta di autorizzazione. Prova un altro cavo USB dati o un'altra porta. Per la prima prova collega un solo dispositivo. |
| Windows continua a non vedere il dispositivo | Cerca aggiornamenti del driver USB in Windows Update oppure segui le istruzioni dell'assistenza ufficiale HONOR. KeepHz non include un driver del dispositivo. |
| Linux: “no permissions” | Il tuo utente deve poter accedere al dispositivo USB. Su Debian/Ubuntu installa `android-sdk-platform-tools-common` dal gestore software o con `sudo apt install android-sdk-platform-tools-common`, poi scollega e ricollega il dispositivo. Su altre distribuzioni installa il pacchetto delle regole udev Android previsto dalla distribuzione o segui la sua documentazione udev. Dopo modifiche ai gruppi può servire uscire e rientrare nella sessione. Non avviare la dashboard come root. |
| Download non riuscito | Controlla Internet e riprova. Se compare un errore di integrità, il file non va usato: ripara il runtime come indicato sotto. |
| “No verified checksum” | Il launcher non ha potuto verificare uno strumento scaricato rispetto al manifest bloccato. Scarica una release completa e riprova; se si ripete, ripara il runtime come indicato sotto. |
| Motore mancante, “Engine missing” | Scarica ed estrai l'archivio della release. L'archivio dei sorgenti di GitHub non contiene il motore compilato. Gli sviluppatori possono compilarlo con `scripts/build.sh`: vedi [BUILD.md](BUILD.md). |
| Anteprima o registrazione non disponibili su Linux | Chiudi il launcher, esegui `./Start-KeepHz.sh --repair` e riaprilo, così FFmpeg viene scaricato in `runtime/ffmpeg`. La ricezione con OBS non richiede FFmpeg sul PC. |
| Il browser non si apre | Lascia in esecuzione il launcher e apri http://127.0.0.1:8120. Se l'indirizzo è già occupato, chiudi l'altro launcher KeepHz e riprova. |
| Doctor segnala prerequisiti mancanti oppure OBS resta nero | Leggi prima i dettagli del doctor. La compatibilità dipende dal dispositivo e dal firmware. Verifica che il motore sia avviato e controlla indirizzo e formato di OBS indicati sopra. |
| Il display scende sotto 120 Hz | Controlla le temperature, riduci FPS/bitrate di cattura e lascia raffreddare il dispositivo. La dashboard indica gli Hz del pannello e non garantisce che il gioco giri a 120 FPS. |

Per riparare gli strumenti scaricati, ferma il motore e chiudi il launcher, poi apri un terminale nella cartella estratta ed esegui `KeepHz.cmd --repair` (Windows) oppure `./Start-KeepHz.sh --repair` (Linux). Puoi anche eliminare soltanto la cartella `runtime/` mentre KeepHz è chiuso e riaprire il launcher con un doppio clic. Al prossimo avvio gli strumenti verranno scaricati di nuovo.
