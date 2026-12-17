# Perché l'engine è tornato a una sola linea

Data: 2026-10-23. Stato: **convergenza completata nel codice, jar candidato non ancora misurato sul tablet.**

## Il problema

Il repository aveva due linee divergenti e nessuna delle due era "vera" da sola:

| | linea `master` (28/08) | linea `wip-idr-20260831` (30–31/08) |
|---|---|---|
| Encoder | intra-refresh `period=fps`, `i-frame-interval=-1` | IDR hardware ogni 2 s (`i-frame-interval=2`) |
| Late join (muxer) | gate per client: trattiene gli AU finché non vede un NAL IRAP, timeout 3 s | assente (base più vecchia) |
| Sorgente ferma | replay dell'ultimo IDR cache (`catchUpThread`, target 400 KB, max 8 ripetizioni) | assente |
| Parameter set | re-iniezione ogni 2 s sotto il PTS del frame successivo | nessuna re-iniezione: viaggiano dentro ogni IDR |
| Relay wireless | inietta i parameter set come PES separato | attende un vero access unit IRAP prima di agganciare il consumer |
| Scritture TS | `write()` da 188 byte | `BufferedOutputStream` da 64 KiB, flush per access unit |
| Host | `setsid`+`nohup`, watchdog, launcher Windows | `WIDTH`/`HEIGHT` da ambiente, force-stop dell'app MediaProjection |

La linea `wip-idr-20260831` era nata perché con intra-refresh l'anteprima locale mostrava bande verticali persistenti: senza IDR non esiste un punto di ingresso casuale, e i parameter set da soli non ricostruiscono le reference mancanti. La re-iniezione dei parameter set come PES separato, inoltre, produceva DTS duplicati e MKV a scatti dopo lo stream copy.

Ma la linea `master` conteneva due correzioni misurate che la linea IDR non aveva: il **gate** sul late join (A/B: 3/3 join puliti contro 0/3, vedi `notes/ab-gate-off-vs-on-join.md`) e il **replay dell'IDR** per una sorgente ferma, cioè quando l'encoder non emette nulla e nessun timer di frame può salvare il client.

## La decisione

Unione, non scelta: la cadenza IDR risolve la decodificabilità, il gate e il replay risolvono i due casi che la cadenza da sola non copre (client che entra a metà GOP e client che entra su schermo fermo).

**Tenuto da master:** `Client.awaitingIdr`, `SYNC_GATE_TIMEOUT_US = 3 s`, cache `lastIdrAu`, `catchUpPending`/`sendCatchUp()` con `CATCH_UP_TARGET_BYTES = 400 KB` e `CATCH_UP_MAX_REPEATS = 8`, thread `keephz-catchup` a 10 Hz.

**Preso dalla linea IDR:** `i-frame-interval = 2` (fallback 3), rimozione del rebroadcast dei parameter set e della loro scrittura come PES a sé, attesa di un IRAP nel relay, `BufferedOutputStream` 64 KiB, `WIDTH`/`HEIGHT` con precedenza env > file > default, `am force-stop com.honor.keephzapp` prima dell'engine.

**Coerenza verificata:** `broadcastVideo` fa già `flush()` per access unit, quindi il buffer accorpa le ~200 `write()` di un frame senza aggiungere latenza oltre il frame stesso. `removeClient(OutputStream)` non è chiamato da nessuna parte: resta codice morto, ma ora un'eventuale chiamata con lo stream del socket non troverebbe il client wrappato — se servirà, va passato l'oggetto `Client`.

## Toolchain e artefatto

Il jar validato sul tablet era compilato con **android-35 / build-tools 35.0.0**; `scripts/build.sh` ora li preferisce esplicitamente (`KEEPHZ_ANDROID_PLATFORM`, `KEEPHZ_BUILD_TOOLS`) invece di prendere l'ultimo SDK installato, così un rebuild è confrontabile.

```
7 sorgenti Java -> javac -> d8 -> classes.dex 44.156 B -> tools/keephz.jar 44.417 B
sha256 4920a3487f3d50330bd9be28b2c02bdc587797255c8619a51ce2544f82a4a603
classi: Force120Hz, MpegTsMuxer(+$Client), PlaybackAudioCapture(+$ReadResult),
        ShellContext, KeepHz(+lambda), TestVirtualDisplay, WirelessSink
```

Toolchain: **JDK 21.0.2**, android-35, build-tools 35.0.0. Questo è l'hash attuale di
`tools/keephz.jar`; il jar del merge precedente (40.997 B, `ede114e8…`) resta solo come
riferimento storico.

## Build ripetibile

La prima versione di questo script produceva jar **diversi a ogni esecuzione** pur con lo stesso sorgente: `d8` è deterministico (lo stesso `classes.dex`, verificato per hash), mentre il tool `jar` timbra le entry con l'orologio e inietta `Created-By` con la versione del JDK locale. Il packaging ora avviene con `zipfile`, date fisse (1980-01-01), manifest fisso e compressione `STORED` per non dipendere nemmeno dalla versione di zlib.

Verifica: tre build consecutive danno lo stesso `sha256` (oggi `4920a348…`). Costo: il jar passa da ~22 KB a ~44 KB perché il dex non è compresso — irrilevante per un `adb push` e in cambio l'hash di una release è riproducibile da chiunque esegua lo script.

## Stato: candidato, non verificato

Nessuna delle due correzioni è stata rimisurata **insieme** sul dispositivo: il merge è compilato e ispezionato, non osservato. Per promuovere il jar da *candidate* a *verified* serve, in una sola sessione:

1. `./scripts/keephz.sh start 60` e aggancio OBS **dopo 20 s** (late join): il video deve partire entro 2 s, senza bande verticali.
2. Schermo fermo con OBS già agganciato: il replay deve mostrare un fermo immagine, non un nero.
3. `./tools/avsync_probe.py 12347 10 --dump /tmp/check.ts`: `continuity errors video=0 audio=0`, `resyncs 0`, offset mediano entro ±1 frame, FPS dedotti dai PTS ≈ target.
4. Campione a pannello fermo e in partita: `dumpsys display | grep activeFrameRateMode` deve restare 120.00 Hz.
5. Solo dopo: benchmark a 30 minuti per escludere che la cadenza IDR peggiori la tenuta termica rispetto al PASS dell'08/31.

Il rischio noto del nuovo assetto è il picco di bitrate sugli IDR: a 4 Mbps e 30 FPS un IDR ogni 2 s è una frazione piccola del budget, ma a 120 FPS e 30 Mbps il picco è più frequente e il Wi-Fi è il punto debole già misurato. Va guardato con `avsync_probe` e col contatore `drops` del relay, non a impressione.
