# KeepHz — Obiettivi del Progetto

## Obiettivo generale

Trasformare `KeepHz` da proof of concept funzionante su HONOR MagicPad 2 in una soluzione stabile, comoda, riproducibile e utilizzabile per registrazione e streaming ad alto refresh rate senza root.

Il progetto riguarda esclusivamente la pipeline di cattura/streaming e la sua integrazione con PC, OBS e modalità wireless.

> **Fuori scope:** le ottimizzazioni generali di Call of Duty Mobile / “COD Mode” per processi, batteria, thermal tuning e performance di gioco. Quello sarà eventualmente un progetto separato.

---

## 1. Stabilizzare la cattura a 30 / 60 / 120 FPS

- Lasciare display e gioco a 120 Hz/FPS.
- Permettere a KeepHz di catturare a:
  - 30 FPS
  - 60 FPS
  - 120 FPS
- Usare **60 FPS come default consigliato**.
- Correggere definitivamente eventuali problemi di:
  - timestamp;
  - PTS/DTS;
  - timebase;
  - riproduzione rallentata o accelerata;
  - frame pacing.
- Verificare che abbassare il framerate della cattura riduca realmente carico, bitrate e consumo senza compromettere il bypass.

---

## 2. Aggiungere l'audio del tablet

- Catturare l'audio interno del gioco/tablet.
- Sincronizzare correttamente audio e video.
- Evitare drift durante sessioni lunghe.
- Rendere la pipeline audio compatibile sia con:
  - registrazione;
  - OBS;
  - streaming live.

---

## 3. Registrazione vera su file

Aggiungere una modalità dedicata alla registrazione locale.

Obiettivo ideale:

```bash
keephz record
```

Requisiti:

- salvataggio automatico in una cartella `recordings/`;
- nomi timestampati;
- supporto preferibilmente MKV e/o MP4;
- mantenere qualità originale;
- evitare ricodifiche inutili quando possibile;
- gestione pulita di start/stop;
- mostrare sempre all'utente il percorso del file creato.

---

## 4. Integrazione OBS

KeepHz deve poter diventare una sorgente semplice e affidabile per OBS Studio.

Obiettivi:

- video;
- audio;
- sincronizzazione A/V;
- bassa latenza;
- configurazione semplice;
- niente procedure manuali assurde.

OBS dovrà occuparsi di:

- Twitch;
- YouTube;
- TikTok;
- multistream;
- microfono;
- webcam;
- scene;
- overlay;
- alert;
- registrazione finale.

KeepHz deve rimanere principalmente il **capture engine**, non trasformarsi inutilmente in una copia di OBS.

---

## 5. Modalità wireless

Eliminare la necessità del cavo USB durante il gioco.

Prima versione:

- ADB Wireless;
- trasmissione video/audio via Wi-Fi;
- PC e tablet sulla stessa rete;
- mantenimento del bypass 120 Hz.

Obiettivi:

- stessa stabilità della modalità USB;
- latenza sufficientemente bassa per streaming;
- riconnessione semplice;
- configurazione iniziale minima;
- USB ancora disponibile come fallback affidabile.

---

## 6. App companion sul tablet

Creare un'app KeepHz per controllare il sistema direttamente dal MagicPad.

Possibili funzioni:

- Start / Stop;
- scelta FPS: 30 / 60 / 120;
- risoluzione;
- bitrate;
- codec;
- modalità USB / Wireless;
- indirizzo del PC;
- stato della connessione;
- temperatura / statistiche essenziali;
- eventuale integrazione Shizuku per ottenere i privilegi shell necessari senza root.

Obiettivo finale: usare KeepHz senza dover aprire manualmente terminali ogni volta.

---

## 7. Modalità standalone opzionale

Studiare, solo dopo che la modalità PC è stabile, la possibilità di trasmettere direttamente dal tablet.

Possibili destinazioni:

- RTMP;
- SRT;
- server personale;
- Twitch;
- YouTube;
- TikTok, se tecnicamente e contrattualmente supportato.

Questa modalità è secondaria perché:

- aumenta il carico sul tablet;
- OBS sul PC rimane molto più flessibile;
- il PC può occuparsi meglio di scene, overlay, transcodifica e multistream.

---

## 8. Rendere il repository GitHub serio e riproducibile

Il progetto deve poter essere usato anche da persone che non hanno partecipato al reverse engineering originale.

Requisiti:

- README chiaro;
- spiegazione tecnica del bypass;
- guida installazione;
- guida rapida;
- troubleshooting;
- struttura ordinata;
- nessun path hardcoded specifico del PC originale;
- script riproducibili;
- licenza;
- changelog;
- releases;
- issue template;
- compatibilità dichiarata con precisione;
- distinzione chiara tra:
  - verificato;
  - sperimentale;
  - teoricamente compatibile.

Il repository deve essere clonabile e comprensibile senza conoscere la conversazione originale.

---

## 9. Installer / setup automatico

Ridurre al minimo il lavoro manuale dell'utente.

Possibili forme:

```bash
./install.sh
```

oppure un piccolo host desktop.

L'installer dovrebbe:

- verificare ADB;
- verificare Java;
- verificare FFmpeg / player necessari;
- verificare OBS quando richiesto;
- rilevare il dispositivo;
- controllare versione Android / MagicOS;
- compilare o scaricare il DEX corretto;
- configurare la pipeline;
- verificare i permessi;
- preparare wireless debugging quando richiesto;
- fornire messaggi d'errore comprensibili.

---

## 10. Benchmark e validazione finale

Prima di considerare KeepHz stabile, creare test riproducibili per:

- 30 FPS capture;
- 60 FPS capture;
- 120 FPS capture;
- USB;
- Wi-Fi;
- H.264;
- H.265/HEVC;
- diverse risoluzioni e bitrate.

Misurare:

- FPS del gioco;
- refresh rate del display;
- FPS reali della cattura;
- frame pacing;
- latenza;
- bitrate;
- temperatura;
- utilizzo CPU/GPU;
- consumo batteria;
- stabilità su sessioni da almeno 30–60 minuti;
- sincronizzazione audio/video.

L'obiettivo è scegliere configurazioni predefinite basate su dati reali, non su supposizioni.

---

## 11. Portabilità su altri dispositivi HONOR — DA FARE ALLA FINE

Questo obiettivo va affrontato **solo quando KeepHz è già stabile e ben documentato sul MagicPad 2**.

Testare progressivamente:

- altri giochi sul MagicPad 2;
- altre versioni di MagicOS;
- altri tablet HONOR;
- smartphone HONOR;
- SoC Qualcomm differenti;
- eventualmente MediaTek.

Per ogni dispositivo verificare separatamente:

- comportamento di `OWN_DISPLAY_GROUP`;
- presenza e ruolo di `AGPService`;
- presenza del token `EncodeVirtualTest` o equivalenti;
- comportamento di `GFrsStatusControl`;
- encoder hardware disponibile;
- eventuali differenze nei Binder transaction ID;
- compatibilità dell'app companion;
- compatibilità USB e wireless.

Non dichiarare mai compatibilità generale con HONOR finché non è stata verificata sperimentalmente.

---

# Ordine sintetico

1. Cattura 30/60/120 FPS stabile.
2. Audio.
3. Registrazione su file.
4. OBS.
5. Wireless.
6. App companion.
7. Standalone opzionale.
8. GitHub serio.
9. Installer automatico.
10. Benchmark finale.
11. **Solo alla fine:** portabilità su altri dispositivi HONOR.

