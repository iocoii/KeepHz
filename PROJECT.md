# Conclusioni durevoli del progetto

## Descrizione
- KeepHz cattura e registra lo schermo e l'audio interno di un dispositivo HONOR senza root; il percorso shell isolato mira a conservare pannello e gameplay a 120 Hz/FPS mentre il file resta a 30, 60 o 120 FPS.
- La cattura audio usa un loopback `AudioPolicy` con UID shell: di default tutto l'audio del dispositivo (filtro UID `-1`), con modalità opzionale per isolare una singola app.

## Struttura
- `src/` contiene il motore Android; `tools/` gli strumenti PC (relay, probe, dashboard in `tools/keephz_ui/`); `scripts/` i launcher operativi, build e analisi termica; `docs/`, `notes/` e `results/` le procedure e le evidenze; `recordings/` ospita gli output locali non versionati. `snapshots/`, i `.ts` di `results/wireless-wip/` e `results/sessions/` sono evidenze locali, ignorate da git e non pubblicate.

## Stato attuale (2026-12-17)
- **Compatibilità:** HONOR MagicPad 2 (ROD2-W09, SM8635, MagicOS 10) è l'unico dispositivo con benchmark completo. HONOR 200 Pro (ELP-NX9, SM8635, MagicOS 11.0.0): "Quick smoke test confirmed (10s capture + 120 Hz panel on MagicOS 11.0.0); full soak & frame-ID benchmark pending". Nessun altro risultato è dichiarato.
- **Engine candidate:** dal 2026-10-23 c'è una sola linea (IDR ogni 2 s + gate e replay dell'IDR cache nel muxer + join su IRAP nel relay). `tools/keephz.jar` (44417 B, sha256 `4920a3487f3d50330bd9be28b2c02bdc587797255c8619a51ce2544f82a4a603`) è un candidate non rimisurato sul tablet dopo il merge; dettagli in `docs/ENGINE_CONVERGENCE.md`.
- **Build e manifest:** JDK 21.0.2, android-35, build-tools 35.0.0 producono l'hash sopra; `packaging/runtime-manifest.json` ha tutti i 5 sha256 popolati (anche FFmpeg Linux) e `python3 packaging/update-runtime-manifest.py --check` è un controllo di formato locale.
- **Test:** `python3 -m pytest -q -rs tests/python` = 246 passed, 2 skipped (FFmpeg/ffprobe); `./tests/mux/run.sh` = 16 controlli OK.
- **Misura distinta:** la frame-ID non è ancora misurata; il benchmark e i suoi limiti sono in `docs/EVIDENCE.md`.

## Convenzioni e decisioni
- Per gameplay a 120 il lifecycle shell richiede USB; HEVC/AAC possono viaggiare via Wi‑Fi per l'anteprima oppure sullo stesso USB tramite `adb forward` per il profilo termico minimo. L'app MediaProjection cable-free forza MagicOS a 60 Hz e viene arrestata dal launcher.
- Il profilo termico 1280×800@30 4 Mbps + AAC, media USB, un client, senza anteprima ha tenuto 30 min a 120 Hz (86,9%) con ventola sul retro, luminosità ~130 e bypass di carica; resta da validare lo stesso risultato sul percorso con anteprima.
- `scripts/benchmark-tablet.sh` è il percorso di misura controllato con telemetria; `record-wireless-preview.sh` resta il percorso con anteprima/REC e `record-wireless-direct.sh` quello minimo senza anteprima.
- Il profilo diventa stabile solo con un PASS reale di almeno 20 minuti: gioco e pannello ≥119 FPS/Hz dopo il warm-up, MKV valido, verificati con FPS del layer di gioco, telemetria e analisi file.
- La cattura del file a 120 FPS/30 Mbps non è adatta alle sessioni lunghe; non migliora gli FPS del gioco e aumenta il carico termico.
- La dashboard è locale e usa solo la libreria standard Python: audio di default "All device audio", single app opzionale con lista app (`GET /api/apps`), preset accessibili, cartella registrazioni con `POST /api/open-folder` (solo directory configurata), grafico in `chart.js`, badge REC, "Last saved"/"Last seen", fascia di stato sempre esplicita (fermo/anteprima/registrazione/errore) e vista dello schermo del tablet nel browser (`/api/screen`, `/api/screen/frame`) che legge il flusso già prodotto dal motore senza avviare una seconda cattura. Dettagli in `docs/UI.md`.

## Errori da non ripetere
- Non confondere FPS del gioco/pannello con FPS del file: il file a 60 FPS può accompagnare gameplay a 120 FPS.
- Su questo firmware MagicOS termina i processi shell scollegando USB anche con ADB wireless/Shizuku; il cable-free non è il percorso affidabile per gameplay a 120.
- Skin 40 °C attiva Thermal Status 2; nell'ultimo benchmark il 90 Hz persistente è comparso vicino a 47,5 °C/T3. I test confrontabili devono partire ≤35–37 °C, con ambiente/luminosità/SOC controllati, senza disattivare protezioni termiche.
- Su MagicOS il VirtualDisplay richiesto a 30 Hz viene creato ma non produce frame mirroring: mantenere il mirror legacy e limitare l'encoder a 30 FPS.
- Non dare per scontato che l'audio del PC o di una singola app arrivi sempre: il tap è post-volume e il filtro è per UID; con UID non trovato l'engine ricade su `-1`.
