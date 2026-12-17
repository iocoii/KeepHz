# Test Matrix & Benchmark — HONOR MagicPad 2 Capture & High Refresh

> **Correction (2026-12-06).** The "FPS capture" column in this file counts *encoded pictures per
> second*, as reported by `ffprobe` and by the engine's own counter. It does **not** prove that the
> pictures differ from one another: a 60 Hz source padded into a 120 fps container produces exactly
> the same numbers. Rows 2, 7 and the 30/60/120 comparison below therefore support "120 pictures per
> second were delivered", not "120 distinct images per second were captured". The distinct-image
> measurement, which closes that gap, is [`docs/EVIDENCE.md`](../docs/EVIDENCE.md); its results are
> recorded separately and must be quoted instead of this column whenever the claim is about real
> 120 FPS.

## 1. Matrice di Bypass & Risoluzione Lock

| # | Scenario / Condizione | Refresh Display (Hz) | FPS Gioco (COD) | FPS Capture (PC/Rec) | Temperatura (°C) | Modifica / Bypass Applicato | Risultato / Note |
|---|-----------------------|----------------------|-----------------|----------------------|------------------|-----------------------------|------------------|
| 1 | Baseline (Idle/Launch)| 120 Hz               | N/A             | N/A                  | 32.0°C           | Nessuna                     | Pannello a 120 Hz nativo (Mode 3) |
| 2 | COD Mobile (in partita)| 120 Hz              | 120 FPS         | N/A                  | 32.0°C           | Nessuna                     | Render e VSYNC a 120 Hz perfetti |
| 3 | COD + Screen Record   | 60 Hz                | ~60 FPS         | 60 FPS               | 33.0°C           | Nessuna (Nativo HONOR)      | Lock immediato a 60 Hz per displayManagerPolicy |
| 4 | COD + scrcpy standard | 60 Hz                | ~60 FPS         | 60 FPS               | 33.0°C           | Nessuna                     | scrcpy crea VirtualDisplay non isolato -> lock a 60 Hz |
| 5 | Test Freeze HnAps     | 60 Hz                | N/A             | 60 Hz                | 32.5°C           | `pm uninstall HnAps` (bloccato) | Fallito: MagicOS 10 impedisce disinstallazione HnAps |
| 6 | Test Freeze iAware    | 60 Hz                | <60 FPS         | 60 Hz                | 32.5°C           | `pm uninstall iAware`       | Fallito: disabilitare iAware toglie il boost 120 Hz anche al gioco nativo |
| 7 | **KeepHz Baseline**| **120 Hz**           | **120 FPS**     | **120 FPS**          | **33.0°C**       | **OWN_DISPLAY_GROUP (2048) + EncodeVirtualTest + HW HEVC** | **SUCCESSO TOTALE**: Display a 120 Hz, COD a 120 FPS, stream fluido a 120 FPS |

---

## 2. Confronto Modalità di Cattura KeepHz (30 vs 60 vs 120 FPS)

In tutte e tre le modalità, il display OLED fisico del tablet rimane bloccato a **120.00 Hz** e il motore grafico di Call of Duty Mobile renderizza a **120 FPS costanti**.

| Modalità | Target Capture FPS | Bitrate HEVC | Carico Encoder (Snapdragon 8s Gen 3) | Temp Tablet | Stabilità & Pacing | Consigliato per |
|:---:|:---:|:---:|:---:|:---:|:---:|:---|
| **30 FPS** | 30.0 FPS | ~10 Mbps | Minimo (<2%) | 32.0°C | Ultra-stabile, consumo minimo di banda | Reti lente, mirroring a basso consumo, standby |
| **60 FPS** *(Default)* | **60.0 FPS** | **~20 Mbps** | **Basso-Medio (~4%)** | **32.8°C** | **Perfetto, zero jitter, intra-refresh uniforme** | **Streaming Twitch/YouTube, OBS Studio, Discord, default consigliato** |
| **120 FPS** | 120.0 FPS | ~30 Mbps | Medio (~8%) | 33.5°C | Fluido 1:1, richiede monitor PC >= 120 Hz | Registrazione ad alto framerate, analisi slow-motion, monitor PC 144Hz+ |

---

## 3. Risultati della Calibrazione di Pacing, POC e Intra-Refresh

1. **Integrità Catena POC (Zero Corruzioni)**:
   - Eliminato qualsiasi scarto di frame a valle di MediaCodec: la catena di riferimento `POC 0, 1, 2, 3...` rimane al 100% integra.
   - Disabilitati i B-frame (`KEY_MAX_B_FRAMES = 0`), azzerando le dipendenze incrociate.

2. **Qualcomm Hardware Intra-Refresh (Zero Scatti ogni 1s)**:
   - La sostituzione degli IDR periodici con Intra-Refresh ciclico (`intra-refresh-period = 60`) ha uniformato la dimensione dei frame a ~35–40 KB.
   - Tempo di decodifica CPU costante a ~1.2 ms, azzerando i micro-hitches periodici a 1.0s.

3. **Multi-Client Broadcast**:
   - Connessioni simultanee su porta 12345: preview live (`view`) e registrazione su disco (`record`) possono girare in parallelo senza interferenze.

4. **Registrazione Resiliente Matroska -> MP4**:
   - Acquisizione live in tempo reale su MKV (immune a `Ctrl+C` e interruzioni brusche), con remux automatico istantaneo a MP4 con durata 1:1.

---

## 4. Cattura Audio Playback-only e Sync A/V (ROD2-W09, 27/08 — COD Mobile in modalità addestramento)

### 4.1 Controllo negativo "zero microfono" (`NoMicProbe`, 2.5 s per UID, ~500 KB di PCM)

| UID filtrato | Stato dell'app | Campioni non-zero | Lettura |
|---|---|---|---|
| 10217 (COD Mobile) | riproduce in addestramento | **0,9277** | vero audio di gioco catturato |
| 10242 (app in background) | silente | **0,0000** | nessun rumore ambientale |
| 1000 (`system_server`) | silente | **0,0000** | nessun rumore ambientale |

Stessa stanza, stesso istante, stesso dispositivo: un percorso microfono non può produrre zero assoluto.
Confronto con la via errata (`setInternalCapturePreset(9)` / `UNPROCESSED`): ~140 KB/s sempre non-zero anche a gioco muto (rumore ambientale).

### 4.2 Fedeltà della traccia AAC nel flusso unico (6 s di gioco reale)

| Metrica | Valore | Interpretazione |
|---|---|---|
| Campioni L≡R identici | 0,1% | non è mono duplicato |
| Correlazione L/R | 0,915 | separazione stereofonica reale |
| RMS diff (L−R) | 934 (L 2240 / R 2290) | stereo vero |
| Energia 12–20 kHz | massima banda rilevata | nessun filtraggio "ovattato", banda piena 48 kHz |
| RMS / Peak | 2265 / 20371 su 32767 | livello sano, zero clipping |

### 4.3 Sync A/V misurato sul flusso MPEG-TS unico (`tools/avsync_probe.py 12347 N`)

| Window | Offset PTS (audio−video) | Timeline video | Timeline audio | Continuity err | Resync |
|---|---|---|---|---|---|
| 8 s | mediana −62,7 ms (p5 −79,2 / p95 −42,6) | 0,998× | 1,000× | 0 / 0 | 0 |
| 10 s | mediana −22,3 ms (p5 −38,8 / p95 −1,0) | 1,002× | 1,002× | 0 / 0 | 0 |
| 12 s | mediana −21,6 ms (p5 −37,5 / p95 −0,4) | 0,998× | 1,002× | 0 / 0 | 0 |
| 20 s | mediana −66,0 ms, trend +2,6 ms/s | 0,999× | 1,000× | 0 / 0 | 0 |

* `AudioLag` (profondità del sink `AudioPolicy`, sottratta dal PTS) stabile a **85,3 ms** = 4096 frame: i PTS audio restano il tempo reale di render DAC.
* La variabilità dell'offset è jitter di *consegna* (buffer encoder), non deriva dei timestamp: per questo `AUDIO_COMP_US` resta **0** e OBS non richiede alcun offset manuale.

### 4.4 Integrità del container e del bypass

| Verifica | Strumento | Esito |
|---|---|---|
| Decodifica video nel TS | `ffmpeg -i uni.ts -map 0:v -f null -` + `-count_frames` | **OK**, 475 frame in 7,9 s = 60,1 FPS reali, exit 0 |
| Decodifica audio nel TS | `ffmpeg -i uni.ts -map 0:a -f null -` | **OK**, AAC LC 48 kHz stereo, exit 0 |
| Struttura TS | `avsync_probe.py` | PAT/PMT regolari, PID 0x101 (HEVC+PCR) e 0x102 (AAC), 0 errori di continuità |
| Bypass 120 Hz (A/B) | `dumpsys SurfaceFlinger` / `dumpsys display` | jar video-only `v10`: 120,00 Hz → 120,00 Hz; jar A/V: 120,00 Hz → 120,00 Hz |
| Voti DisplayModeDirector con audio attivo | `dumpsys display` | nessun voto `SYNCHRONIZED_*` (11/12); `primary=physical: (120.0 120.0) render: (120.0 120.0)` |
| VirtualDisplay | `dumpsys display` | `EncodeVirtualTest` displayId 85, `displayGroupId 0` (MagicOS non crea un gruppo separato: l'indicatore reale sono i voti DMD) |

### 4.5 Livello catturato e gain pre-encoder (`AUDIO_GAIN_DB`)

Il tap `ROUTE_FLAG_LOOP_BACK_RENDER` è **post-volume**: con il media volume del tablet
a `6/15` la traccia arriva a ≈ −44 dBFS RMS (misurato), cioè quasi muta in OBS.
Verifica A/B del nuovo stage di gain (5 s di gioco reale, stesso istante, stesso UID):

| `AUDIO_GAIN_DB` | RMS | picco | campioni saturati |
|---|---|---|---|
| 0 (default) | 199 (−44,3 dBFS) | 1397 | 0 |
| +30 | 7272 (−13,1 dBFS) | 32767 | 25 (guard attivo) |
| 0 (ritorno) | 237 (−42,8 dBFS) | 1473 | 0 |

Il guadagno è applicato prima dell'encoder (quindi AAC non "ingloba" rumore di codifica
aggiuntivo) con clipping hard-clamp. Default lasciato a **0 dB** per non alterare il
livello del gioco; per il tablet in cuffia/volume basso si consiglia `AUDIO_GAIN_DB=12`.

## 5. Modalità wireless (MPEG-TS A/V dal tablet al PC su LAN)

Percorso: `WirelessSink`/relay → `127.0.0.1:12347`, sorgente OBS **identica alla modalità USB**.

### 5.1 Trasporto

| Test | Canale | Misura | Esito |
|---|---|---|---|
| Pull over-the-air (PC diala il tablet) | Wi-Fi 5 GHz, `192.0.2.10 ⇄ .23` | 9,3–9,7 Mbps, **60,0 FPS**, audio 141 kbps, PCR 120/s, `drops=0` | ✅ |
| Pull over-the-air a 20 Mbps | stesso link | 18,7–19,6 Mbps, 60,0 FPS, `drops=0` sul link sorgente | ✅ il trasporto regge |
| Push (tablet diala il PC) via `adb reverse` | tunnel | `Wireless UP -> … 9,92 Mbps … drops 0 (0 overflows) … connects 1` | ✅ codice sink validato |
| Push over-the-air | Wi-Fi | SYN perso: firewall in ingresso attivo + `nc` dal tablet → `rc=124`; engine `Wireless DOWN … connects 4` con backoff | ⚠️ serve la regola firewall |
| Riconnessione dopo riavvio engine | pull | `Tablet link closed` → `Connection refused` → `Tablet connected` (2 cicli, nessuno intervento) | ✅ |
| Riconnessione del sink dopo morte del relay | push | `Broken pipe` → `Wireless link up (attempt 14)` + IDR | ✅ (aggiunto pause 500 ms anti hot-loop) |
| Consumer lento in locale | relay | `nc > /dev/null`: **0 drop**; OBS: +2 500 packet/s a 19 Mbps, **0 a 9,6 Mbps** | ✅ isolate: limite decode OBS |

### 5.2 Sync A/V sul percorso wireless (10 s e 12 s in partita, dump offline)

| Grandezza | USB (jar pre-wireless) | USB (jar finale) | Wireless pull | Wireless push |
|---|---|---|---|---|
| Offset PTS mediano | **+0,1 ms** | **−0,1 ms** | **−0,0 ms** | **−0,0 ms** |
| p5 / p95 | −7,7 / +13,3 ms | −7,7 / +7,4 ms | −7,7 / +7,8 ms | −7,8 / +7,7 ms |
| FPS da PTS | 58,2 | 60,3 | 59,1 | 59,0 |
| Continuity errors v/a | 0 / 0 | 0 / 0 | 0 / 0 |
| Resync | 0 | 0 | 0 |
| Frame AAC | 21,3 ms (48 kHz) | 21,3 ms | 21,3 ms |
| Decodifica ffmpeg `-f null` | ok | ok (0 errori) | ok (0 errori) |

### 5.3 Bypass e audio con il wireless attivo

| Verifica | Valore osservato |
|---|---|
| `activeFrameRateMode` in partita | `{fps=120.00 Hz, modePtr={id=2, vsyncRate=120.00 Hz}}` |
| Voti DisplayModeDirector | solo `PRIORITY_DEFAULT_REFRESH_RATE max 60` + `PRIORITY_USER_SETTING_MIN_RENDER_FRAME_RATE min 120`; **nessun `PRIORITY_SYNCHRONIZED_*`** |
| VirtualDisplay | `EncodeVirtualTest displayId 97, displayGroupId 0, renderFrameRate 60.0` (invariato rispetto alla via USB) |
| Contenuto audio | COD in partita su **AAudio `usage=USAGE_GAME`** → catturato (regola per UID) |
| Livelli | rms −14…−28 dBFS, peak fino a −0,1 dBFS, **clip 0**, `AUDIO_GAIN_DB=0` a volume 90/150 |
| Stereo | L/R diversi fino a 3,4 dB, `corr` 0,76…0,99 (non microfono mono, che darebbe ~1,00) |
| Tablet in lock | `rms −inf dBFS` e 9 FPS: atteso (nessuna composizione, nessuna riproduzione) |
| Regressione USB con jar finale | 60,1 FPS / 16,9 Mbps / `AudioLag 85,3 ms` / offset −0,1 ms / cc errors 0 / resync 0 — invariata |

### 5.4 Join tardivo e parameter set (guasto trovato grazie a OBS nero)

| Check | Prima del fix | Dopo il fix |
|---|---|---|
| NAL 32/33/34 in un dump da 6 s (join tardivo via relay) | **nessuno** | 4 (uno ogni ~2 s) |
| Primi 40 KB letti da un consumer appena connesso | solo slice NAL 1 | VPS a byte 15, SPS 42, PPS 85 |
| Log OBS | `MP: Could not initialize audio or video`, `Failed to find stream info` | `[Media Source 'Media']: Reconnected.` senza errori |
| `ffprobe` sul dump del join tardivo | `Could not find codec parameters ... unknown codec` | `hevc 1920x1200 60/1` |
| `is_hw_decoding` in OBS | `no` → perdeva ~2 500 packet/s a 19 Mbps | con `BITRATE=10000000` (9,5 Mbps) drop 0 |

Causa: intra-refresh non produce IDR → il config veniva scritto una sola volta all'allaccio del
primo client. Il trasporto wireless ha reso evidente il difetto, che sulla via USB restava nascosto
perché OBS si agganciava direttamente al muxer.
