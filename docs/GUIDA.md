# HONOR MagicPad 2 (ROD2-W09) — KeepHz: note tecniche storiche

> **Documento storico.** Riassume il percorso tecnico seguito sul tablet di riferimento
> (MagicPad 2, MagicOS 10, Snapdragon 8s Gen 3). Alcune parti descrivono l'engine **prima del
> 23/10/2026** (intra-refresh e re-iniezione periodica dei parameter set); oggi l'encoder emette
> un IDR ogni 2 s e il config viaggia dentro ogni IDR — vedi
> [ENGINE_CONVERGENCE.md](ENGINE_CONVERGENCE.md). Per l'uso quotidiano parti da [../README.md](../README.md)
> e [START_HERE.md](START_HERE.md); i limiti misurati sono nel README.

## 1. Perché la cattura fa scendere il pannello a 60 Hz

Due meccanismi diversi lavorano insieme:

- **AOSP `DisplayModeDirector`.** Un `VirtualDisplay` di mirroring appartiene al gruppo del display
  fisico; quando la sincronizzazione del refresh è attiva, i voti globali 11/12
  (`PRIORITY_SYNCHRONIZED_REFRESH_RATE` / `PRIORITY_SYNCHRONIZED_RENDER_FRAME_RATE`) confinano
  pannello e render a ~60 Hz.
- **HONOR `AGPService` / `libagp.so`.** Il servizio nativo riconosce gli eventi di display virtuale;
  se il nome del display non è nella whitelist (`EncodeVirtualTest`, `g_unControlVdList`,
  `virtual_display_whitelist`), notifica lo stato di registrazione a `GFrsStatusControl` e
  `SolutionManager`, che impongono `isForceLCD` e target 60 FPS.

KeepHz usa un display virtuale con nome `EncodeVirtualTest` e flag `OWN_DISPLAY_GROUP | AUTO_MIRROR`
(2064). Dettagli, indirizzi e controprove sono in [research/BYPASS_CANDIDATES.md](research/BYPASS_CANDIDATES.md)
e [../notes/investigation.md](../notes/investigation.md).

**Cosa misurare davvero.** L'indicatore osservabile è `activeFrameRateMode={fps=120.00 Hz, modePtr id=2}`
con assenza dei voti `PRIORITY_SYNCHRONIZED_*`. Su MagicOS 10 `OWN_DISPLAY_GROUP` non crea un gruppo
separato (`displayGroupId 0`): il criterio è l'assenza dei voti, non il group id.

## 2. Pipeline

```text
Gioco (target 120 FPS)
  -> VirtualDisplay "EncodeVirtualTest" (flags 2064)
  -> MediaCodec HEVC hardware (c2.qti.hevc.encoder), max-bframes 0, IDR ogni 2 s
  -> MediaCodec AAC-LC 48 kHz stereo dall'audio loopback (AudioPolicy, UID shell)
  -> MPEG-TS unico (PID 0x101 HEVC + PCR, 0x102 AAC) su TCP 12347
  -> OBS / ffplay / registrazione sul PC
```

Il socket raw HEVC su TCP `12345` resta per `view` e `measure`. L'audio è **solo playback**:
nessun microfono, tap post-volume, filtro per UID (o `-1` per tutto l'audio del dispositivo).

## 3. Uso da terminale

```bash
./scripts/keephz.sh doctor          # diagnosi read-only, report in results/devices/
./scripts/keephz.sh start 60        # engine sul dispositivo (default 60 FPS)
./scripts/keephz.sh view 60         # anteprima low-latency sul PC
./scripts/keephz.sh record 60       # registrazione in recordings/
./scripts/keephz.sh status          # Hz del pannello, stato SurfaceFlinger, temperature
./scripts/keephz.sh stop            # teardown e ripristino impostazioni
./scripts/keephz.sh ui              # dashboard locale su http://127.0.0.1:8120
```

Oppure `python -m tools.keephz_ui` (Python 3.10+, solo libreria standard). Il comportamento della
dashboard è descritto in [UI.md](UI.md).

**OBS:** Media Source, *Local File* disattivato, Input `tcp://127.0.0.1:12347?listen=0`, formato
`mpegts`, decodifica hardware se disponibile. Video e audio condividono la stessa timeline.

**Gain audio:** il tap è post-volume. `AUDIO_GAIN_DB` (o il campo Advanced della dashboard, −24…+24 dB)
alza la traccia prima dell'encoder AAC; default 0 dB.

## 4. Modalità wireless (WIP)

Lo stato attuale è **WIP**: il trasporto Wi-Fi porta A/V sincronizzato corretto, ma il relay locale
non fa decodificare il video a OBS (audio sì). Un singolo client che chiama direttamente il tablet
(`tcp://<ip_tablet>:12347`, `mpegts`) funziona. Dossier con artefatti, ipotesi escluse e piano di
ripresa: [../results/wireless-wip/README.md](../results/wireless-wip/README.md).

Il `WirelessSink` copia i pacchetti TS in un ring e lascia il socket a un thread dedicato, così la
generazione del flusso (e i suoi PTS) non cambia; il relay rigira i pacchetti su `127.0.0.1:12347`
conservando la configurazione OBS. Il push richiede una regola firewall in ingresso sul PC; il pull
no.

## 5. Misure e verifica

Comandi utili sul flusso:

```bash
./tools/avsync_probe.py 12347 10 --dump /tmp/check.ts   # sync A/V (usare sempre --dump/--file)
./tools/audio_level.py 12347 10                          # livelli L/R, correlazione, clip
./tools/ts_diag.py audit /tmp/check.ts                   # continuità e lunghezze PES
./scripts/benchmark-frames.sh --arm matrix --seconds 20  # frame-ID: PWM Gray-coded, 5 bracci
```

La misurazione onesta delle immagini distinte è in [EVIDENCE.md](EVIDENCE.md); i risultati storici
sono in [../results/test-matrix.md](../results/test-matrix.md) e
[findings-20260828.md](findings-20260828.md).

## 6. Errori noti e cose da non ripetere

- **FPS del gioco ≠ FPS del file.** Il file può stare a 30 o 60 FPS mentre il pannello resta a 120 Hz.
- **USB resta necessario per il lifecycle.** Su questo firmware MagicOS termina i processi shell
  quando l'USB viene scollegato, anche con ADB wireless/Shizuku. Il media può viaggiare via Wi-Fi,
  ma l'engine va avviato/fermato via cavo.
- **Non disattivare le protezioni termiche.** Skin ~40 °C attiva Thermal Status 2; il 90 Hz
  persistente del benchmark non-PASS è comparso vicino a 47,5 °C/T3. I test confrontabili partono
  freddi, con ambiente e luminosità controllati.
- **VirtualDisplay richiesto a 30 Hz** viene creato ma non produce frame di mirroring: si usa il
  mirror legacy con encoder limitato a 30 FPS.
- **L'unico 30 minuti PASS** ha usato 30 FPS, 4 Mbps, USB, ventola e luminosità 131/255:
  [../results/BENCHMARK_20260831_213124.md](../results/BENCHMARK_20260831_213124.md). Altri profili
  lunghi non sono stati verificati con lo stesso dettaglio.
