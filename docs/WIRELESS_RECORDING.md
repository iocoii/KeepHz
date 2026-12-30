# Registrazione KeepHz efficiente su Linux

## Obiettivo e limite MagicOS

L'obiettivo operativo è conservare **pannello e gameplay COD a 120 Hz/FPS** mentre il file viene catturato a 60 FPS. Su questo MagicPad 2 il percorso che conserva realmente i 120 usa il motore shell con display virtuale isolato:

- USB rimane collegato solo per controllo/lifecycle ADB;
- HEVC e AAC viaggiano direttamente sul Wi-Fi;
- una normale app Android basata su MediaProjection aggancia il pannello a 60 Hz; l'app KeepHz (`android-recorder/`) evita il calo e registra sul dispositivo, senza PC;
- il controllo totalmente senza cavo non è affidabile su questo firmware: quando si scollega USB, MagicOS termina i processi shell anche con ADB wireless/Shizuku.

Non disattivare le protezioni termiche. La soglia osservata è **skin 40 °C / Thermal Status 2**: da lì MagicOS riduce progressivamente 120→90→60.

## Profilo candidato per sessioni lunghe

- **Tablet/gioco:** target 120 Hz/FPS.
- **File:** HEVC 1440×900@60, 7 Mbps; AAC-LC stereo 48 kHz, 128 kbps.
- **Container:** MKV stream-copy, circa 3,7 GB/ora.
- **Rete:** un solo client TCP dal tablet. Relay, registrazione e anteprima vengono duplicati localmente sul PC, evitando due trasmissioni Wi-Fi dal tablet.
- **Codec:** IDR hardware ogni 2 secondi (dal 23/10/2026 l'intra-refresh non è più usato).

Il bootstrap A/V, il singolo upstream e il file HEVC/AAC sono verificati. Il profilo diventa definitivamente “stabile” soltanto dopo un PASS reale di almeno 20 minuti in partita.

## Preparazione termica

1. Togli la cover e non appoggiare il retro su tessuti.
2. Fai partire la sessione con skin sotto 39 °C; idealmente sotto 37 °C.
3. Attiva il limite di carica Honor all'80%: USB serve per i dati, ma non deve continuare a scaldare la batteria. Il launcher ne legge e mostra lo stato senza modificarlo automaticamente.
4. Evita luminosità massima e applicazioni in background non necessarie.
5. Collega USB e usa Wi-Fi 5 GHz stabile.

## Registrazione con anteprima e REC affidabile

```bash
./scripts/record-wireless-preview.sh
```

Lo script:

1. rifiuta la partenza se skin ≥39 °C o Thermal Status ≥2;
2. arresta l'app MediaProjection prima del motore shell;
3. applica profilo gioco/AGP a 120 e cattura 1440×900@60/7 Mbps;
4. apre un solo flusso Wi-Fi tablet→PC;
5. registra MKV e serve l'anteprima tramite fan-out locale;
6. mostra `[REC]` solo dopo la crescita reale del file;
7. salva ogni 30 secondi skin, batteria, Thermal Status e Hz in `logs/thermal-session-*.csv`;
8. chiude l'anteprima se recorder, relay o crescita del file falliscono.

Chiudi la finestra o premi `Ctrl+C` per finalizzare. Se la sessione dura almeno 20 minuti, parte automaticamente l'analisi termica.

Per forzare un test partendo caldo, solo per diagnosi e non per una sessione valida:

```bash
ALLOW_HOT_START=1 ./scripts/record-wireless-preview.sh
```

## Verifica manuale di una sessione

```bash
./scripts/analyze-thermal-session.sh \
  logs/thermal-session-DATA_ORA.csv \
  recordings/keephz_1440x900_DATA_ORA_60fps.mkv
```

Criteri PASS:

- durata monitorata e MKV ≥1200 secondi;
- display ≥119 Hz dopo i primi 90 secondi;
- Thermal Status massimo <2;
- HEVC video e AAC audio leggibili.

## Profili alternativi

Se il profilo predefinito raggiunge ancora Thermal Status 2 durante una partita reale, usa il profilo conservativo:

```bash
CAPTURE_WIDTH=1280 CAPTURE_HEIGHT=800 \
  ./scripts/record-wireless-preview.sh 192.0.2.10 60 6000000
```

Il vecchio profilo qualità 1600×1000/8 Mbps resta disponibile, ma non è consigliato per la validazione termica lunga:

```bash
CAPTURE_WIDTH=1600 CAPTURE_HEIGHT=1000 \
  ./scripts/record-wireless-preview.sh 192.0.2.10 60 8000000
```

Il gioco resta target 120; diminuiscono soltanto risoluzione e carico del file. Non usare il profilo file 120 FPS/30 Mbps per sessioni lunghe: aumenta molto il carico termico senza migliorare gli FPS del gioco.

## Registrazione senza anteprima

```bash
./scripts/record-wireless-direct.sh
```

Questo percorso usa già un solo client e nessuna transcodifica, ma non include il monitoraggio/verdettto termico completo della modalità consigliata.

## Tagliare una giocata senza ricodifica

```bash
ffmpeg -ss 00:12:30 -i registrazione.mkv -t 00:00:45 -map 0 -c copy giocata.mkv
```
