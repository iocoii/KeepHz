# HONOR MagicPad 2 — dossier tecnico per bypass del lock a 60 Hz durante screen recording / streaming

**Data ricerca:** 27 agosto 2026  
**Dispositivo bersaglio:** HONOR MagicPad 2  
**Piattaforma PC:** Linux  
**Vincolo principale:** niente root, niente bootloader unlock, niente flashing finché non esiste una ragione tecnica molto forte e una procedura sicura.

---

# 1. Obiettivo

L'obiettivo del progetto è capire e, se possibile, bypassare la policy di MagicOS che porta il display e/o il gioco da circa 120 FPS / alto refresh rate a 60 Hz quando viene avviata una cattura dello schermo, un mirroring o uno streaming.

Scenario bersaglio:

- Call of Duty Mobile gira normalmente a 120 FPS sul MagicPad 2.
- Il tablet rimane a 120/144 Hz durante il gioco.
- Sul PC viene ricevuto un flusso video sufficientemente fluido, idealmente 120 FPS o comunque >60 FPS.
- Il bypass deve essere non-root se possibile.
- Qualunque modifica deve essere reversibile e documentata.
- Il sistema deve essere diagnosticato prima di essere modificato.
- Non bisogna assumere che un comando trovato per un altro HONOR abbia gli stessi Binder transaction ID o lo stesso comportamento sul MagicPad 2.

Il progetto NON consiste semplicemente nel trovare “un altro screen recorder”. Le evidenze raccolte indicano che il problema è probabilmente una policy a livello di MagicOS / gestione display, che viene attivata quando il sistema rileva la cattura.

---

# 2. Fatti hardware e software già stabiliti

Il MagicPad 2 dispone di:

- Snapdragon 8s Gen 3.
- display OLED 3000×1920.
- refresh rate massimo dichiarato di 144 Hz.
- MagicOS originariamente 8.0; la versione effettiva installata sul dispositivo va rilevata con ADB.
- HONOR dichiara esplicitamente che il refresh effettivo può variare in base all'interfaccia/applicazione e alla schermata di gioco.

Fonte ufficiale HONOR:
https://www.honor.com/it/tablets/honor-magicpad-2/

Questa specifica è importante perché conferma che la frequenza non è semplicemente fissata dall'hardware: MagicOS applica policy dinamiche.

---

# 3. Problema confermato: HONOR forza 60 Hz durante la registrazione

Esistono numerose segnalazioni HONOR in cui:

1. un gioco/app funziona a 120 Hz;
2. viene avviata la registrazione dello schermo;
3. il sistema passa immediatamente a 60 Hz;
4. usare un recorder di terze parti non risolve necessariamente il problema.

Una delle conferme più importanti viene direttamente dal forum ufficiale HONOR. In un thread intitolato sostanzialmente “perché appena registro si blocca a 60”, un membro del team di supporto HONOR risponde che è il comportamento progettato dal sistema (“系统设计如此”).

Fonte:
https://club.honor.com/cn/thread-29269147-1-1.html

Altre pagine ufficiali HONOR contengono numerose richieste degli utenti per:

- rimuovere il lock a 60 Hz;
- poter registrare a 90/120 fps;
- mantenere il pannello a 120 Hz anche se il recorder produce 60 fps;
- evitare che la registrazione influenzi il gioco.

Fonti:
https://club.honor.com/cn/opinion_thread-list.html?fid=455&filter=dateline&mobile=no&page=17&status=5&type=5
https://club.honor.com/cn/opinion_thread-list.html?fid=5347&filter=joinvotes&page=14
https://club.honor.com/cn/opinion_thread-list.html?filter=lastpost&mobile=no&page=53&status=5&type=5

Nell'agosto 2026 esistono ancora segnalazioni analoghe sui tablet HONOR.

Fonte:
https://club.honor.com/cn/opinion_thread-list.html?fid=4529&filter=dateline&mobile=no&page=1&type=18

La conclusione più importante è quindi:

**non bisogna partire dall'ipotesi che Snapdragon 8s Gen 3 non abbia abbastanza potenza. Il passaggio netto e immediato a 60 è compatibile molto più fortemente con una policy software deliberata.**

Questo non prova che il SoC possa codificare il flusso desiderato a qualunque risoluzione/bitrate senza conseguenze termiche; prova però che esiste un comportamento software HONOR indipendente dal semplice carico.

---

# 4. Anche scrcpy da solo non risolve il lock

Il progetto ufficiale scrcpy supporta:

- Linux;
- nessun root;
- mirroring USB o TCP/IP;
- 30–120 fps a seconda del dispositivo;
- H.264/H.265 e altre modalità;
- registrazione;
- bassa latenza.

Repository ufficiale:
https://github.com/Genymobile/scrcpy

La documentazione ufficiale dichiara esplicitamente prestazioni nell'ordine di 30–120 fps.

Esistono però utenti HONOR che riferiscono che, appena parte qualunque screen capture — incluso scrcpy — il display viene comunque bloccato a 60 Hz.

Esempio:
https://www.reddit.com/r/Honor/comments/1ts3wq7/please_honor_let_us_record_at_120fps_without/

Conclusione:

**scrcpy è probabilmente un buon trasporto finale, ma non è necessariamente il bypass.**

Prima bisogna impedire a MagicOS di abbassare il refresh/frame rate; poi scrcpy può diventare il mezzo per portare il flusso al PC.

---

# 5. Come funziona normalmente la cattura Android

L'API standard Android per la cattura dello schermo è MediaProjection.

La pipeline concettuale è:

display/app reale
→ MediaProjection
→ VirtualDisplay
→ Surface
→ encoder / consumer
→ file o stream.

Fonte Android ufficiale:
https://developer.android.com/media/grow/media-projection

Questo è importante perché permette di distinguere tre fenomeni diversi:

## Caso A — il pannello fisico viene portato a 60 Hz

COD potrebbe anche produrre frame più velocemente, ma il display fisico viene configurato a 60.

## Caso B — MagicOS ordina all'app/Surface di produrre 60 FPS

Qui COD stesso può iniziare a renderizzare a 60.

## Caso C — gioco e pannello restano a 120, ma la cattura è a 60

Questo sarebbe un semplice limite della pipeline encoder/VirtualDisplay.

Il test deve identificare quale dei tre casi sta avvenendo.

Non basta osservare il contatore FPS visualizzato da scrcpy.

---

# 6. DisplayManager / SurfaceFlinger: cosa osservare

Android possiede un'infrastruttura esplicita per:

- refresh rate del display;
- cambiamenti della frequenza;
- modalità del display;
- matching del frame rate del contenuto;
- virtual display.

Documentazione Android:
https://developer.android.com/reference/android/hardware/display/DisplayManager.html

Il coding agent deve quindi osservare contemporaneamente:

- `dumpsys display`
- `dumpsys SurfaceFlinger`
- eventuali frame-rate override
- active display mode
- refresh rate
- logcat
- stato del processo di COD
- eventuali servizi HONOR coinvolti

prima, durante e dopo la cattura.

---

# 7. Pista HONOR: iAware e HnAps

La community HONOR ha individuato da tempo due componenti legati alle ottimizzazioni e alle policy di refresh:

- `iAware`
- `HnAps`

Esistono casi in cui utenti HONOR congelano `iAware` tramite Shizuku + tool con privilegi shell e successivamente riescono ad abilitare refresh elevato per applicazioni prima limitate.

Discussione:
https://www.reddit.com/r/Honor/comments/1kqy6mh/force_120hz_in_all_apps_for_honor_devices/

Esistono segnalazioni anche su tablet HONOR più recenti secondo cui congelare `iAware` e `HnAps` rende disponibili modalità di refresh più alte:
https://www.reddit.com/r/Honor/comments/1sm163m/honor_magicpad_4_issue_60hz/

Ci sono inoltre discussioni sul forum ufficiale HONOR che citano esplicitamente `hnaps` e `iaware` nel contesto delle limitazioni a 60/120 Hz:
https://club.honor.com/cn/thread-28840591-1-1.html

ATTENZIONE:

questa non è una soluzione chirurgica.

Alcuni utenti che disabilitano iAware riferiscono:

- aumento del consumo RAM;
- perdita di gestione aggressiva delle app in background;
- lag;
- comportamento generale peggiore.

Per questo:

**non disabilitare iAware/HnAps come prima mossa.**

Prima verificare se sono presenti, se reagiscono all'avvio della cattura e se compaiono nei log.

La loro disabilitazione va considerata un esperimento diagnostico temporaneo e reversibile.

---

# 8. Pista più interessante: AGPService / FrameRateManager

Nel 2026 sono emerse discussioni relative a dispositivi HONOR recenti in cui i normali valori Android:

- `peak_refresh_rate`
- `min_refresh_rate`
- `user_refresh_rate`

non sono sufficienti, perché MagicOS applica una gestione proprietaria ulteriore.

Una pista emersa è un servizio Binder chiamato:

`AGPService`

Discussione principale:
https://www.reddit.com/r/Honor/comments/1s36yq9/global_185hz_on_all_apps_including_the_launcher/

Gli utenti riferiscono che HONOR può ignorare i normali setting ADB e che alcune policy possono essere modificate interagendo direttamente con AGPService.

Questo va verificato sul MagicPad 2.

PRIMA DI QUALUNQUE MODIFICA:

```bash
adb shell service list | grep -i agp
```

Poi:

```bash
adb shell dumpsys -l | grep -i agp
```

e qualsiasi forma supportata di:

```bash
adb shell dumpsys AGPService
```

Se il servizio non espone dumpsys, osservarlo tramite logcat e Binder.

Cercare:

```bash
adb shell logcat | grep -iE "AGPService|FrameRateManager|FrameRate|targetFps|settingFps"
```

### Regola fondamentale

Non assumere che un transaction ID come `402`, trovato in rete per un altro dispositivo/firmware HONOR, abbia lo stesso significato sul MagicPad 2.

Le transazioni Binder possono cambiare.

Prima identificare:

- interface descriptor;
- transaction disponibili se ricostruibili;
- parametri;
- package target;
- effetti della chiamata;
- comportamento su reboot.

Una chiamata Binder trovata online deve essere trattata come informazione di reverse engineering, NON come comando pronto da eseguire.

---

# 9. I normali comandi ADB vanno comunque testati

Anche se potrebbero essere sovrascritti, bisogna raccogliere e testare i valori standard.

Baseline:

```bash
adb shell settings get system peak_refresh_rate
adb shell settings get system min_refresh_rate
adb shell settings get global user_refresh_rate
adb shell settings list system | grep -iE "refresh|fps|frame"
adb shell settings list global | grep -iE "refresh|fps|frame"
adb shell settings list secure | grep -iE "refresh|fps|frame"
adb shell getprop | grep -iE "refresh|fps|frame"
```

Se appropriato e solo dopo aver salvato gli originali, si possono provare valori temporanei come:

```bash
adb shell settings put system peak_refresh_rate 120
adb shell settings put system min_refresh_rate 120
```

o 144, se la semantica del firmware lo supporta.

MA:

il test importante non è “il comando non dà errore”.

Il test importante è:

**MagicOS mantiene davvero il valore quando inizia MediaProjection?**

Leggere nuovamente i settings e soprattutto il display reale immediatamente dopo l'avvio della cattura.

---

# 10. Test sperimentale fondamentale

Creare una procedura ripetibile.

## Fase 1 — baseline senza COD

Raccogliere:

```bash
adb devices
adb shell getprop
adb shell dumpsys display
adb shell dumpsys SurfaceFlinger
adb shell service list
adb shell settings list system
adb shell settings list global
adb shell settings list secure
```

Salvare tutto in file timestampati.

## Fase 2 — COD aperto a 120 FPS, senza cattura

Raccogliere di nuovo:

- display
- SurfaceFlinger
- logcat
- frame-rate correlati
- thermal status
- CPU/GPU state se accessibile
- package COD

Individuare il package esatto di COD installato.

Esempi possibili possono cambiare tra versioni/regioni: non hardcodarlo; rilevarlo.

## Fase 3 — avvio screen recorder HONOR

Nel preciso istante dell'avvio raccogliere:

```bash
adb shell dumpsys display
adb shell dumpsys SurfaceFlinger
adb shell logcat -d
```

e confrontare con la baseline.

## Fase 4 — scrcpy

Ripetere il test con scrcpy, per esempio:

```bash
scrcpy --max-fps=120 --print-fps
```

Se la versione installata supporta le relative opzioni.

Testare eventualmente H.264/H.265 e risoluzioni inferiori solo DOPO aver stabilito se il sistema sta imponendo 60 Hz.

L'obiettivo in questa fase non è trovare la qualità migliore; è identificare l'evento che cambia la policy.

---

# 11. Logcat: filtri iniziali

Eseguire anche una cattura completa, perché filtri troppo aggressivi possono nascondere il colpevole.

Filtro iniziale utile:

```bash
adb shell logcat | grep -iE \
"AGP|FrameRate|refresh|fps|display|SurfaceFlinger|MediaProjection|VirtualDisplay|record|screenrec|game|iaware|hnaps|thermal"
```

Ma conservare anche logcat completo.

Quando l'utente avvia la registrazione, marcare il timestamp.

Cercare variazioni entro ±5 secondi.

Stringhe particolarmente interessanti:

- `AGPService`
- `FrameRateManager`
- `targetFps`
- `settingFps`
- `MediaProjection`
- `VirtualDisplay`
- `DisplayManager`
- `SurfaceFlinger`
- `RefreshRate`
- `modeId`
- `iAware`
- `HnAps`
- `game`
- package name COD
- `thermal`
- `perf`
- `power`

---

# 12. Diagnosi: distinguere policy da throttling

Non confondere una policy con thermal throttling.

Una policy è suggerita da:

- passaggio immediato e ripetibile 120 → 60 esattamente quando parte la cattura;
- temperatura bassa;
- ritorno immediato a 120 quando la cattura finisce;
- stesso effetto con recorder differenti;
- log che mostrano esplicitamente un cambio modalità/policy.

Thermal throttling è suggerito da:

- degradazione progressiva;
- temperature elevate;
- riduzione clock GPU/CPU;
- comportamento dipendente dal tempo/carico;
- mancato ritorno immediato al frame rate massimo.

Vanno comunque registrati i dati termici per non costruire una conclusione sbagliata.

Possibili comandi:

```bash
adb shell dumpsys thermalservice
adb shell dumpsys battery
adb shell cat /sys/class/thermal/thermal_zone*/temp 2>/dev/null
```

L'accesso ai nodi sysfs può essere limitato senza root; gestire gli errori senza insistere.

---

# 13. Possibile architettura del colpevole

Ipotesi da testare, non fatti certi:

### H1 — MediaProjection fa scattare direttamente una policy display HONOR

Evento:

`MediaProjection active`
→ servizio HONOR
→ display mode max 60 Hz.

Questa è una delle ipotesi più forti.

### H2 — AGPService / FrameRateManager riceve lo stato di recording

Evento:

recording=true
→ AGPService
→ target/setting fps = 60.

Se confermata dai log, questa sarebbe la pista migliore per un bypass chirurgico.

### H3 — iAware/HnAps impone una policy generale

Potrebbe essere una regola interna a uno dei moduli di ottimizzazione.

### H4 — encoder/VirtualDisplay impone una compatibilità 60 Hz al display fisico

Meno elegante ma possibile.

### H5 — il recorder HONOR è irrilevante: è il semplice fatto che esista un display virtuale di cattura

Questo spiegherebbe perché anche scrcpy o altre app causano lo stesso effetto.

Il coding agent deve cercare di falsificare queste ipotesi, non limitarsi a sceglierne una.

---

# 14. Esperimenti non-root in ordine consigliato

## Livello 0 — sola osservazione

Nessuna modifica.

Obiettivo: sapere esattamente cosa cambia.

## Livello 1 — settings Android reversibili

Provare i valori refresh standard dopo averli salvati.

Verificare se vengono sovrascritti.

## Livello 2 — package/app refresh policy HONOR

Verificare se MagicOS espone impostazioni per-app, database/settings o servizi che controllano il refresh.

Analizzare i package correlati.

## Livello 3 — AGPService

Solo quando è stato identificato.

Provare a ricostruire interfaccia e semantics.

Non usare transaction ID ciechi.

## Livello 4 — Shizuku

Shizuku dà ad applicazioni autorizzate la possibilità di eseguire operazioni con privilegi shell ADB senza root.

Può essere utile per:

- automatizzare comandi;
- congelare temporaneamente package;
- creare un toggle sul tablet;
- evitare il PC dopo aver trovato il metodo.

Shizuku non “crea root”: eredita privilegi shell.

## Livello 5 — freeze temporaneo iAware/HnAps

Solo come test.

Prima:

- identificare package/service reali sul MagicPad 2;
- salvare stato originale;
- capire come ripristinarli;
- non disinstallare permanentemente.

Se il freeze elimina esattamente il lock durante recording, è una prova forte del componente coinvolto anche se poi servirà un bypass meno brutale.

---

# 15. Cose da NON fare all'inizio

Non:

- sbloccare il bootloader;
- flashare immagini;
- patchare boot;
- usare Magisk;
- cancellare package di sistema;
- usare `pm uninstall --user 0` su componenti sconosciuti;
- modificare file in `/system`;
- eseguire transaction Binder casuali;
- installare APK cinesi sconosciuti senza analizzarli;
- credere che “command returned success” significhi che la policy è cambiata;
- cambiare dieci cose contemporaneamente.

Ogni esperimento deve modificare idealmente una sola variabile.

---

# 16. HDMI / USB-C: non confondere i problemi

Se il MagicPad 2 non espone DisplayPort Alt Mode sulla porta USB-C, un normale adattatore USB-C → HDMI non può trasformarlo magicamente in un'uscita video nativa.

Questa strada è concettualmente diversa dal mirroring Android.

Se non esiste segnale DisplayPort fisico, ADB/AI/software non può crearlo.

Una soluzione DisplayLink USB sarebbe invece una forma di rendering/cattura software con hardware USB dedicato, non una vera attivazione dell'HDMI nativo; inoltre potrebbe reintrodurre lo stesso tipo di overhead/policy e non va considerata automaticamente superiore.

Non investire tempo nel reverse engineering del DP Alt Mode a meno che emergano prove concrete che l'hardware supporti la modalità ma HONOR la disabiliti via firmware.

---

# 17. Possibili strategie alternative se il bypass della policy fallisce

## A. Capture tramite hardware esterno non basato su MediaProjection

Solo se si trova un percorso di output video realmente supportato dal tablet.

## B. DisplayLink

Da studiare come ultima alternativa. Richiede hardware/adattatore compatibile e software Android.

Non equivale a HDMI Alt Mode.

Va misurato il frame rate reale e verificato se MagicOS tratta comunque il percorso come mirroring.

## C. Streaming integrato nel gioco

Se COD Mobile possedesse una pipeline streaming/capture differente sul firmware installato, testarla separatamente.

## D. Remote display proprietario HONOR

Verificare se HONOR Connect / multi-screen / PC collaboration usa un percorso privilegiato differente da MediaProjection e se mantiene refresh superiore.

Potrebbe essere particolarmente interessante perché un componente di sistema HONOR può avere permessi non concessi a scrcpy/app normali.

## E. Encoder diretto da Surface privilegiata

Molto più complesso senza root/system UID, ma da considerare solo dopo aver ricostruito la pipeline.

---

# 18. Come valutare se il bypass ha davvero vinto

Non basta vedere “120” in un setting.

Una soluzione è valida solo se tutte o quasi tutte queste verifiche concordano:

1. display fisico >60 Hz durante cattura;
2. COD realmente >60 FPS;
3. cattura ricevuta dal PC >60 FPS se questo è l'obiettivo;
4. nessun comportamento termico catastrofico;
5. nessun degrado enorme di RAM/processi;
6. soluzione ripetibile dopo reboot;
7. procedura reversibile;
8. latenza accettabile;
9. qualità video accettabile.

Registrare per ogni test:

- refresh pannello;
- FPS gioco;
- FPS stream;
- risoluzione;
- codec;
- bitrate;
- temperatura;
- CPU/GPU load se disponibile;
- latenza percepita/misurata;
- modifica attiva.

---

# 19. Deliverable finale desiderato dal coding agent

Una volta trovato il bypass, creare una cartella di progetto pulita, per esempio:

```text
magicpad-120-capture/
├── README.md
├── research/
│   └── honor_magicpad2_120hz_research.md
├── logs/
├── snapshots/
├── scripts/
│   ├── diagnose.sh
│   ├── capture-baseline.sh
│   ├── enable-120-capture.sh
│   └── restore.sh
└── config/
    └── original-values.txt
```

`diagnose.sh`:

- verifica ADB;
- identifica modello/firmware;
- rileva servizi rilevanti;
- salva dumpsys/settings/getprop.

`capture-baseline.sh`:

- acquisisce stato display e log con timestamp;
- permette confronto before/after.

`enable-120-capture.sh`:

- applica SOLO il bypass verificato;
- non contiene hack non necessari;
- mostra cosa cambia.

`restore.sh`:

- ripristina esattamente i valori originali;
- deve poter essere eseguito indipendentemente.

---

# 20. Priorità di ricerca per l'agente

Ordine consigliato:

1. rilevare versione firmware/MagicOS esatta;
2. dimostrare sperimentalmente il cambio 120 → 60;
3. stabilire se cambia pannello, rendering del gioco o solo encoder;
4. identificare evento nei log;
5. identificare AGPService/iAware/HnAps/altri servizi effettivamente presenti;
6. correlare il servizio alla variazione;
7. provare settings Android reversibili;
8. reverse engineering AGPService se rilevante;
9. prova temporanea iAware/HnAps soltanto se serve a confermare la causalità;
10. bypass minimo;
11. scrcpy configurato a >60 FPS;
12. automazione;
13. benchmark e validazione.

---

# 21. Fonti principali raccolte

## HONOR ufficiale — MagicPad 2

https://www.honor.com/it/tablets/honor-magicpad-2/

Conferma:

- Snapdragon 8s Gen 3;
- display massimo 144 Hz;
- refresh variabile in funzione di app/scenario;
- MagicOS.

## HONOR forum — lock a 60 dichiarato “design del sistema”

https://club.honor.com/cn/thread-29269147-1-1.html

È una delle fonti più importanti: il supporto HONOR risponde che il comportamento è progettato così.

## HONOR forum — richieste continue per rimuovere screen-recording lock

https://club.honor.com/cn/opinion_thread-list.html?fid=455&filter=dateline&mobile=no&page=17&status=5&type=5

https://club.honor.com/cn/opinion_thread-list.html?filter=lastpost&mobile=no&page=53&status=5&type=5

https://club.honor.com/cn/opinion_thread-list.html?fid=5347&filter=joinvotes&page=14

https://club.honor.com/cn/opinion_thread-list.html?fid=4529&filter=dateline&mobile=no&page=1&type=18

## HONOR forum — iAware/HnAps e refresh

https://club.honor.com/cn/thread-28840591-1-1.html

## Community — screen capture inclusa scrcpy porta a 60

https://www.reddit.com/r/Honor/comments/1ts3wq7/please_honor_let_us_record_at_120fps_without/

## Community — altri dispositivi HONOR, recording → 60

https://www.reddit.com/r/Honor/comments/1vfof0n/honor_screen_recording_problem/

https://www.reddit.com/r/Honor/comments/1stegvm/can_anyone_help_me_with_removing_the_fps_cap_when/

## Community — iAware / Shizuku

https://www.reddit.com/r/Honor/comments/1kqy6mh/force_120hz_in_all_apps_for_honor_devices/

## Community — MagicPad 4 / iAware + HnAps

https://www.reddit.com/r/Honor/comments/1sm163m/honor_magicpad_4_issue_60hz/

## Community — AGPService

https://www.reddit.com/r/Honor/comments/1s36yq9/global_185hz_on_all_apps_including_the_launcher/

Questa fonte va trattata come reverse engineering community, non documentazione ufficiale.

## scrcpy ufficiale

https://github.com/Genymobile/scrcpy

Supporta mirroring senza root e dichiara 30–120 FPS a seconda del dispositivo.

## Android — MediaProjection

https://developer.android.com/media/grow/media-projection

Spiega la pipeline MediaProjection → VirtualDisplay → Surface.

## Android — DisplayManager

https://developer.android.com/reference/android/hardware/display/DisplayManager.html

Riferimento per refresh rate, display events e virtual display.

---

# 22. Conclusione operativa

La ricerca disponibile al 27 agosto 2026 rende improbabile che il problema principale sia semplicemente “il tablet non è abbastanza potente”.

Le evidenze sostengono fortemente l'esistenza di una policy HONOR che riduce il refresh durante la cattura.

La vera domanda tecnica è ora:

**quale componente del firmware del MagicPad 2 applica la policy e può essere neutralizzato con privilegi ADB/shell senza root?**

Le piste più importanti sono:

1. AGPService / FrameRateManager;
2. iAware;
3. HnAps;
4. una policy DisplayManager/SurfaceFlinger modificata da HONOR;
5. un trigger legato a MediaProjection/VirtualDisplay.

Il primo compito del coding agent NON è “forzare 120”.

È:

**osservare il momento preciso in cui MagicOS decide 60, identificare il responsabile e poi attaccare soltanto quello.**

Se la policy è controllabile tramite Binder, settings o package/service accessibili alla shell ADB, esiste una possibilità concreta di ottenere un bypass non-root e trasformarlo successivamente in uno script automatico.
