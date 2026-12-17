# Technical Dossier & Investigation Notes — HONOR MagicPad 2 (ROD2-W09)

## 1. Identificazione e Specifiche del Target

* **Dispositivo:** HONOR MagicPad 2 (`ROD2-W09` / `HNROD2-Q1` / `ROD2-W09SEEA`)
* **Marketing Name:** HONOR MagicPad2
* **Build Firmware:** `ROD2-W09S 10.0.0.136(C431E3R3P1)`
* **Android OS:** Android 16 (API Level 42 MagicOS, Base `BP2A.250605.031.A2`)
* **MagicOS Version:** `MagicOS_10.0.0`
* **Security Patch:** 2026-05-01
* **SoC / Architettura:** Qualcomm Snapdragon 8s Gen 3 (`SM8635`, platform `pineapple`, hardware `qcom`, 64-bit ARMv8/ARMv9)
* **Pannello Display:** OLED nativo 1920×3000 portrait (3000×1920 landscape, densità 340 / 400 dpi)
* **Display Modes Hardware Disponibili (HWC):**
  * `Mode 1` (HWC ID 0): 1920×3000 @ 60.000004 Hz
  * `Mode 2` (HWC ID 1): 1920×3000 @ 144.00002 Hz
  * `Mode 3` (HWC ID 2): 1920×3000 @ 120.00001 Hz (Default peak)
  * `Mode 4` (HWC ID 3): 1920×3000 @ 90.0 Hz
* **Target Game Package:** `com.activision.callofduty.shooter`
* **Screen Recorder Package:** `com.hihonor.screenrecorder` (UID 10057)

---

## 2. Reverse Engineering & Analisi del Colpevole del Lock 60 Hz

### A. Livello Framework: `DisplayModeDirector.java` (`services.jar`)
Nel framework Android 16 (`com.android.server.display.mode.DisplayModeDirector`):
* Quando un `VirtualDisplay` standard di mirroring viene creato, esso appartiene a `displayGroupId 0` (lo stesso gruppo display del pannello fisico principale).
* In `DisplayObserver.java` / `DisplayModeDirector.java`:
  ```java
  private void addDisplaysSynchronizedPeakRefreshRate() {
      if (isRefreshRateSynchronizationEnabled()) {
          this.mVotesStorage.updateGlobalVote(11, Vote.forPhysicalRefreshRates(59.0f, 61.0f));
          this.mVotesStorage.updateGlobalVote(12, Vote.forRenderFrameRates(59.0f, 61.0f));
      }
  }
  ```
* **Effetto**: I voti globali 11 (`PRIORITY_SYNCHRONIZED_REFRESH_RATE`) e 12 (`PRIORITY_SYNCHRONIZED_RENDER_FRAME_RATE`) sovrascrivono qualsiasi richiesta app (priorità 5) o impostazione utente (priorità 0), forzando SurfaceFlinger a impostare:
  `displayManagerPolicy={defaultModeId=0, primaryRanges={physical=[60.00 Hz, 60.00 Hz], render=[60.00 Hz, 60.00 Hz]}}`.

### B. Livello Nativo HONOR: `AGPService` / `libagp.so`
* **Processo:** `/system/bin/AGPService` (init service `init.svc.AGPService`, UID `system` 1000).
* **Libreria Core:** `/system/lib64/libagp.so` (3.3 MB ELF, minidebuginfo estratto).
* **Componenti Identificati:**
  1. `AGP::FrameRateManager::OnVirtualDisplayEventReceived(int event, std::string const& name)` (`0x16dfd4`):
     * A `0x16e020` verifica se il nome del display contiene la stringa `"EncodeVirtualTest"` (`0xbae9b` in `.rodata`).
     * A `0x16e054` carica `g_unControlVdList` (`0x327ea8` in `.bss`). Se il display è nella whitelist o si chiama `EncodeVirtualTest`, salta il blocco (`0x16e1b8`).
     * Altrimenti, invia la notifica a `GFrsStatusControl` e `SolutionManager`.
  2. `GUE::GFrsStatusControl::OnScreenRecordingReceived(int const& status)` (`0x263b3c`):
     * Imposta `mScreenRecordingStatus = 1`.
     * Impone `isForceLCD = 1` e `targetFPS = 60`.
  3. `GUE::SolutionManager` (`0x118c58`):
     * Gestisce la policy runtime per-app di COD (`com.activision.callofduty.shooter`).
     * Quando `mScreenRecordingStatus == 1`, fissa il target di rendering a 60 FPS.

---

## 3. Dettagli della Race Condition (Perché a volte tornava a 120 e a volte restava a 60)

Durante i test con screen recorder nativo o chiusure di scrcpy:
* Nel disassemblato di `GUE::GFrsStatusControl::OnScreenRecordingReceived` a `0x263bb0`:
  ```text
  0x263ba8: ldrb w8, [x19, #0xaf]      ; carica stato attuale di recording
  0x263bac: ldr  w9, [x20]             ; carica nuovo stato
  0x263bb0: cmp  w9, w8
  0x263bb4: b.ne #0x263bc4
  0x263bb8: ldp  x20, x19, [sp, #0x10]
  0x263bbc: ldp  x29, x30, [sp], #0x20
  0x263bc0: ret                        ; se uguale, ESCE SENZA RICALCOLARE LA DECISIONE!
  ```
* **Meccanismo del Bug/Lock:**
  * Se l'evento di stop (`0`) arriva prima che `DisplayManagerService` abbia completato la rimozione del virtual display, la transizione non produce un cambio di stato valido e `doGfrsDecision()` **non viene invocato**.
  * Di conseguenza, `SolutionManager` mantiene in cache `targetFPS = 60` per la sessione di COD Mobile attiva.
* **Perché minimizzare e riaprire COD risolve:**
  * Quando l'Activity perde e riguadagna il focus (`onPause` / `onResume`), `GUE::SolutionManager::setFocusStatus(true)` (`0x11c8bc`) forza una rivalutazione completa (`checkDecision()`) indipendente dallo stato di recording precedente, reimpostando `targetFPS = 120` e inviando `SendRefreshRate(120)` a SurfaceFlinger.
  * Tramite ADB, eseguire `am start -n com.activision.callofduty.shooter/com.tencent.tmgp.cod.CODMainActivity` produce lo stesso esatto effetto di sblocco immediato.

---

## 4. Mappa Transazioni Binder Verificate

| Servizio Target | Codice Transazione | Parametri Inviati | Effetto Runtime |
|---|---|---|---|
| `AGPService` | 251 | `s16 com.activision.callofduty.shooter`, `i32 120` | Registra e approva il target 120 FPS in AGP per COD Mobile |
| `AGPService` | 154 | `i32 120` | Impone il refresh rate globale AGP a 120 Hz |
| `game` (GameManager) | `cmd game mode custom` | `com.activision.callofduty.shooter` | Abilita la modalità Custom Game |
| `game` (GameManager) | `cmd game set --fps 120` | `com.activision.callofduty.shooter` | Forza il downscaling e frame pacing Android a 120 FPS |
| `SurfaceFlinger` | 1035 | `i32 1` (DISABLE_REFRESH_RATE_SWITCHING) | Opzionale: blocca lo switch dinamico |

---

## 5. Pipeline Video: Risoluzione Pacing, POC e Intra-Refresh

### A. Causa dei Macroblocchi (`Could not find ref with POC`)
* Quando si riduceva il framerate scartando pacchetti compressi dopo l'encoder MediaCodec (`if (time - lastPts < 16ms) drop()`), venivano rimossi P-frame che fungevano da reference picture per i frame successivi. L'inconsistenza nella sequenza HEVC (Picture Order Count mismatch) distruggeva la catena predittiva, causando macroblocchi e tearing persistente.
* **Soluzione Adottata:**
  1. `MediaFormat.setFloat("max-fps-to-encoder", (float) fps)` applicato su `GraphicBufferSource` prima della codifica.
  2. `MediaFormat.setInteger("max-bframes", 0)` per forzare una struttura `IPPPPP...` rigorosa e priva di reordering.
  3. `MediaFormat.setInteger("prepend-sps-pps-to-idr-frames", 1)` e cache server-side di VPS/SPS/PPS inviata ad ogni nuova connessione client.
  4. Nessun frame compresso viene mai scartato dopo la codifica.

### B. Causa dei Micro-Scatti Periodici ogni 1.0s
* Con `i-frame-interval = 1`, l'encoder generava un keyframe IDR completo (~250 KB) ogni 60/120 frame.
* Il burst da 250 KB superava la deadline di decodifica/rendering del player (16.67 ms a 60 FPS o 8.33 ms a 120 FPS), causando un micro-congelamento esattamente ogni secondo.
* **Soluzione Adottata: Hardware Cyclic Intra-Refresh**
  * Chiavi applicate: `intra-refresh-period = 60`, `vendor.qti-ext-enc-intra-refresh.period = 60`, `vendor.qti-ext-enc-intra-refresh.mode = 1`, `i-frame-interval = -1`.
  * La rigenerazione Intra viene distribuita uniformemente colonna per colonna o macroblocco per macroblocco su tutti i frame successivi. I frame hanno una dimensione omogenea (~35 KB), azzerando completamente i burst e rendendo il flusso privo di micro-scatti.

---

## 6. Pipeline Audio: Cattura Interna Tablet & Integrazione OBS Studio

### A. Perché la via `AudioRecord` + preset interno era sbagliata
* `AudioAttributes.setInternalCapturePreset(9)` (`AudioSource.UNPROCESSED`) apre un flusso di **INPUT**: il signal processor di HONOR riceve il bus del microfono, non quello di uscita.
* Conseguenze osservate in OBS: rumore ambientale udito, timbro ovattato (filtraggio del percorso mic) e ritardo del DSP di acquisizione.
* Un `AudioRecord` "classico" non può fisicamente leggere il mix di riproduzione: serve un sink agganciato all'output di AudioFlinger.

### B. Percorso corretto: `AudioPolicy` loopback con UID shell (scrcpy 4.1)
Replicato integralmente in `PlaybackAudioCapture.java`, senza MediaProjection e senza APK da firmare:
1. `AudioMixingRule$Builder.setTargetMixRole(MIX_ROLE_PLAYERS)` + `addMixRule(RULE_MATCH_UID, uid)` (oppure `RULE_MATCH_ATTRIBUTE_USAGE` con `USAGE_MEDIA`).
2. `AudioMix$Builder.setRouteFlags(AudioMix.ROUTE_FLAG_LOOP_BACK_RENDER)` — **`ROUTE_FLAG_LOOP_BACK_RENDER` (=3) è obbligatorio**: con `ROUTE_FLAG_LOOP_BACK` (=2) il sink resta in standby e non produce byte.
3. `AudioPolicy$Builder(Context)` → `AudioManager.registerAudioPolicyStatic(policy)` (metodo statico `@hide`, accessibile da UID shell) che deve restituire `0`.
4. `policy.createAudioRecordSink(mix)` → `startRecording()` deve portare `getRecordingState() == RECORDSTATE_RECORDING (3)`.

### C. Priming `ActivityThread` obbligatorio su MagicOS 10 / Android 16
Senza questo passaggio `createAudioRecordSink()` si registra ma lo stato resta `1` e la lettura restituisce **0 byte** (era il falso "native_start -4" dei primi tentativi). `prepareShellApplication()` applica equivalentemente `Workarounds.apply()` di scrcpy:
* `ActivityThread.currentActivityThread()` (fallback `systemMain()`);
* `mSystemThread = true`;
* `mConfigurationController` costruito con `ConfigurationController(ActivityThreadInternal)` se assente;
* `mBoundApplication` = nuovo `ActivityThread$AppBindData` con `appInfo.packageName = "com.android.shell"`;
* `mInitialApplication = Instrumentation.newApplication(Application.class, fakeContext)`.
Con il priming: ~590 KB di PCM in 3 s (48 kHz stereo) e `recordingState=3`.

### D. Verifica che l'audio sia solo playback (controllo negativo)
Stesso istante, stessa stanza, tre UID filtrati in sequenza (`NoMicProbe`):

| UID filtrato | Stato | `nonzero` su ~500 KB |
|---|---|---|
| 10217 (COD Mobile, addestramento) | riproduce | **0,9277** |
| 10242 (app in background) | silente | **0,0000** |
| 1000 (`system_server`) | silente | **0,0000** |

Un percorso microfono non può restituire zero assoluto: la cattura è agganciata ai soli *players* del mix.
Fedeltà misurata sul flusso codificato: vera stereofonia (campioni L≡R identici 0,1%, correlazione 0,915), energia presente fino a 24 kHz (banda 12–20 kHz dominante → nessun filtraggio "ovattato"), picco 20371/32767 senza clipping.
**Nota d'uso:** il tap è *post-volume*: con media volume `6/15` la traccia arriva a ≈ −44 dBFS. Percepire il
livello in OBS senza alzare il tablet si regola con `AUDIO_GAIN_DB` (guadagno lineare applicato prima
dell'encoder AAC, con clamp a ±32767): misurato 0 dB → −44,3 dBFS, +30 dB → −13,1 dBFS con 25 campioni
saturati, ritorno a 0 dB → −42,8 dBFS. Default 0 dB.

### E. Timestamp e trasporto A/V unico
* PTS audio da `AudioRecord.getTimestamp(AudioTimestamp.TIMEBASE_MONOTONIC)`: `pts = nanoTime − (framePosition − framesRead)/sampleRate`. Il diagnostico `AudioLag` in `KeepHz` mostra la profondità del sink stabile a **85,3 ms** (4096 frame), interamente sottratta: il PTS quindi corrisponde all'istante reale di render DAC, non all'istante di lettura.
* Il PTS video è lo timestamp di composizione del `GraphicBufferSource`, stesso orologio `CLOCK_MONOTONIC` → le due tracce condividono un'unica timeline. `MpegTsMuxer.normalizza` alline all'origine (base 1 s) e PCR sul PID video.
* **Trasporto:** un solo MPEG-TS su porta `12347` (PAT `0x000`, PMT `0x1000`, HEVC `0x101` `stream_type 0x24` con PCR, AAC `0x102` `stream_type 0x0F`). Il socket raw HEVC `12345` resta per `view`/`measure`.
* `AUDIO_COMP_US` è lasciato a **0**: compensare sarebbe un errore, perché i PTS sono già fedeli. Lo skew di *consegna* misurato oscilla tra −66 ms e +86 ms a seconda del carico dell'encoder, ma è jitter di buffer, non deriva dei timestamp.
* Misura con `tools/avsync_probe.py 12347 10`: `0` resync, `0` errori di continuità su entrambi i PID, timeline video `1.002×`, audio `1.002×` realtime, offset mediana **−22 ms** (p5 −39 / p95 −1 ms).

### F. Percorsi MediaProjection e HONOR scartati
* `com.hihonor.android.media.projection.MediaProjectionManagerEx.createMediaProjection()`: restituisce `null` per la shell e lanciano `SecurityException: Requires MANAGE_MEDIA_PROJECTION` spoofando il package su `android`; `pm grant` fallisce ("not a changeable permission type").
* `/system/priv-app/HnScreenRecorder` possiede `CAPTURE_AUDIO_OUTPUT` e `MANAGE_MEDIA_PROJECTION` (priv-app) e usa `AudioPlaybackCaptureConfiguration` + `MediaProjectionManagerEx`: percorso non replicabile con i privilegi attuali e comunque non necessario.
* `com.hihonor.android.media.VirtualAudio$Builder` (`allowPrivilegedPlaybackCapture(false)`, `setRouteFlags(2)`) è un instradamento virtuale, non una cattura.

## 7. Verifica del bypass 120 Hz con la pipeline A/V attiva
* `dumpsys display` riporta il VirtualDisplay `EncodeVirtualTest` con `displayGroupId 0`: `OWN_DISPLAY_GROUP` **non** genera un gruppo separato su MagicOS 10 (la premessa "displayGroupId 1" dei primi appunti era un'interpretazione errata e non è mai stata osservata, nemmeno sulla baseline video congelata `v10`).
* L'indicatore reale e misurabile è l'assenza dei voti `PRIORITY_SYNCHRONIZED_REFRESH_RATE` / `PRIORITY_SYNCHRONIZED_RENDER_FRAME_RATE` (voti 11/12) in `DisplayModeDirector`: con la cattura A/V attiva i voti restano `primary=physical: (120.0 120.0) render: (120.0 120.0)` e `activeFrameRateMode={fps=120.00 Hz, modePtr={id=2, vsyncRate=120.00 Hz}}`.
* Test A/B con stessa sorgente 120 Hz (launcher in foreground): jar video-only `v10` → `120.00 Hz` prima e dopo la cattura; jar A/V attuale → `120.00 Hz` prima e dopo. Nessuna regressione.
* COD Mobile mostra 60 Hz quando è in lobby/menu (rende 60 FPS per conto suo): il valore 120 Hz va misurato con una sorgente che ne sia effettivamente capace, come confermato sopra.

## 8. Trasporto wireless (tablet → PC su LAN)
* **Punto d'innesto**: `MpegTsMuxer` fa broadcast verso `OutputStream` tenendo il proprio lock. Un
  socket Wi-Fi scritto inline avrebbe bloccato l'encoder e, con lui, anche i client USB. `WirelessSink`
  è quindi solo un `OutputStream` che **copia packet TS interi (188 B) in un ring boundato** e lascia
  che un thread dedicato possieda il socket: la generazione del flusso e i suoi PTS non cambiano di
  una virgola, e per questo la modalità via cavo resta byte-identica.
* **Politica di perdita**: su overflow del ring si scartano i packet *più vecchi* (freschezza prima
  della completezza) e si chiede un IDR con `request-sync`, debouncato a 1 ogni 500 ms — senza IDR
  il buco in mezzo a un GOP si tradurrebbe in artefatti fino al keyframe successivo. La granularità
  per-packet è garantita da uno staging buffer: anche una `write()` di dimensione arbitraria non può
  mai spezzare un packet TS e disallineare il ricevitore.
* **Due direzioni, un solo payload**: *push* (il tablet diala `WIFI_HOST:WIFI_PORT`, ciò che hai
  chiesto) e *pull* (il ricevitore diala il tablet, `--connect`). Il push richiede una regola
  firewall in ingresso sul PC; il pull no, perché le connessioni in uscita non sono mai bloccate né
  da firewall in ingresso né da Windows Defender.
* **Vincolo reale misurato**: con il firewall in ingresso attivo (regole di default) il
  SYN del tablet viene perso (`nc` dal tablet → `rc=124`). Il codice del sink è stato validato con
  `adb reverse tcp:12348 tcp:12348` (`Wireless UP … 9,92 Mbps … drops 0 (0 overflows)`); il
  trasporto Wi-Fi aereo è stato validato in pull (60,0 FPS, 9,3–9,7 Mbps, `continuity errors 0`).
  Manca solo il ciclo completo push-over-the-air, che è lo stesso codice visto con un hop in più.
* **Il relay non rimescola nulla**: incapsula i packet in unità da 188 B e li riemette su
  `127.0.0.1:12347`, così la sorgente OBS/TikTok **non cambia configurazione** fra USB e wireless.
  Un consumer lento perde solo packet interi dalla testa della propria coda (`deque(maxlen)`), e il
  `--connect` si ridiala da solo quando il tablet riparte.
* **Limite trovato lato ricevitore**: a ~19 Mbps il consumer OBS perdeva ~2 500 packet/s mentre un
  lettore veloce (`nc > /dev/null`) non perdeva nulla → è la decodifica HEVC 1920×1200@60 software
  di OBS locale, non il trasporto. Con `BITRATE=10000000` (9,6 Mbps effettivi) i drop si azzerano.
* **Fatto audio nuovo e utile**: durante la partita COD riproduce con **AAudio,
  `usage=USAGE_GAME`** (`AudioPlaybackConfiguration … type:AAudio u/pid:10217 state:started
  sampleRate=48000 channelMask=0x3`). Il loopback lo cattura perché la regola AudioMix è
  `RULE_MATCH_UID`, cioè **agnostica all'usage**: i player AAudio/MMAP del gioco passano dal tap.
  Corollario pratico: `rms -inf dBFS` con tablet in lock è comportamento corretto (il tap è
  post-volume e non c'è riproduzione), non un guasto — si distingue in 2 secondi con
  `tools/audio_level.py`.
* **Metodo di misura corretto**: l'accoppiamento dei PTS per *tempo di arrivo* è un'arma
  scarica-contro-te-stesso: un lettore Python che non tiene i 12k packet/s crea backpressure e
  inventa deriva (+48 ms/s misurati su una pipeline sana, che sul dump risultava +0,1 ms). Il probe
  ora accoppia per **ordine di flusso** e pubblica il numero autorevole solo dal dump (`--dump`,
  `--file`).
* **Porta di default 12348**: la 9000 era già occupata su quell'host; 12348 resta nella famiglia
  1234x usata dal progetto.
* **Video nero con audio vivo (causa non ovvia, misurata)**: l'encoder usa intra-refresh, quindi
  non emette mai un IDR, e `cachedCodecConfig` (VPS/SPS/PPS) finiva nel TS **solo** quando il primo
  client si agganciava al muxer. Il relay diala il tablet e tiene la connessione aperta: i suoi
  consumer locali (OBS, TikTok, `--record`) nascono *dopo*, su un flusso che ha PAT/PMT e audio ma
  nessun parameter set → OBS logga `MP: Could not initialize audio or video` e mostra nero.
  Fix su due livelli: re-iniezione del config ogni 2 s sotto il PTS del frame successivo (non è
  un'immagine, la timeline non si sposta) + cache dell'AU di config nel relay, anteposto a ogni
  nuovo consumer con PAT/PMT. Verifica oggettiva senza OBS: `head -c 40960` dal socket locale e
  `ffprobe` deve dire `hevc 1920x1200 60/1`; un join tardivo di 6 s contiene ormai 4× i NAL
  32/33/34, mentre prima non ne conteneva nemmeno uno.

## 9. wireless-wip: perché OBS vede nero attraverso il relay (aperto)

Riassunto da `results/wireless-wip/README.md`, che è il dossier autoritativo con gli artefatti.

* **Non è il trasporto.** Stesso secondo, stesso muxer: join tardivo *diretto* sul socket 12347 del
  tablet → `detected hevc with score=51` a 193279 byte; join tardivo *attraverso il relay* →
  `probed stream 0 failed`. E `tcp://192.0.2.10:12347` via etere funziona (verificato:
  `stream,hevc,1920,1200`), quindi il wireless in sé è pronto per un singolo client.
* **Meccanismo**: ffmpeg accumula i PES del PID video e li sonda; se incontra `PES packet size
  mismatch` prima di aver raccolto abbastanza dati passa a `MPEGTS_SKIP`, butta l'accumulato e
  **non riprova più** lo stream → OBS non ha un decoder e mostra nero mentre l'AAC continua.
  Nel flusso diretto il mismatch c'è, ma capita dopo la soglia.
* **Localizzazione**: bisezione dei primi K pacchetti → soglia tra K=768 (passa) e K=966 (fallisce),
  cioè nei 6 pacchetti di continuazione a offset 181 608..182 736. `audit` dichiara però
  0 lunghezze errate, 0 buchi di CC, 0 fuori-sincrono: quindi il conteggio usato da ffmpeg
  (`pkt_len` vs byte dopo i 6 byte di testata PES) **non** è quello verificato negli audit
  (`length − 3 − hdlen` contro la sola ES). È il punto esatto da riprendere.
* **Lezioni trasversali** (valgono anche per USB): (1) con intra-refresh i parameter set vanno
  ri-iniettati, altrimenti *qualsiasi* join tardivo è nero; (2) un'eccezione in un accept loop non
  deve uccidere il listener, o il guasto sembra di rete; (3) misurare sempre dal socket del
  consumer, non da quello del producer: qui la differenza era tutta nel mezzo.
