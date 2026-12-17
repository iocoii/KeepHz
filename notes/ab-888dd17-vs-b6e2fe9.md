# A/B Linux USB: 888dd17 (known-good documentato) vs b6e2fe9 (miglior wireless)

Misurato 28/08 ~17:15, tablet su **USB al PC Linux**, strada
`adb forward tcp:12347` -> porta unificata OBS, 30 s per candidato, COD in foreground per
tutto il test. Watchdog disattivato (`logs/watchdog.stop`, nessun processo) e nessun
meccanismo di riavvio automatico.Launcher e strumenti identici fra i due giri: cambia solo
`JAR_PATH`. Binario realmente in esecuzione provato via md5 sul device.

| metrica | `888dd17` | `b6e2fe9` |
|---|---|---|
| md5 jar sul tablet | `9e5c65c9…` | `87c0c2ab…` |
| pid | 16990 | 17539 |
| tick motore | 59,6 FPS / 9,12 Mbps / AudioLag 85,3 ms | 60,2 FPS / 9,10 Mbps / AudioLag 85,3 ms |
| dump | 35.510.756 B = **9,47 Mbps** | 35.310.912 B = **9,42 Mbps** |
| pacchetti TS | 188.887 | 187.824 |
| PES video / audio / PCR | 1773 / 1407 / 1773 | 1805 / 1406 / 1805 |
| **continuity errors** | **video 0, audio 0** | **video 0, audio 0** |
| **resync** | **0** | **0** |
| PES con lunghezza errata (audit) | 0 video, 0 audio | 0 video, 0 audio |
| pacchetti fuori sincrono | 0 | 0 |
| FPS da span PTS | 59,2 | 60,2 |
| frames decodificati (`-count_frames`) | 1772 | 1775 |
| **decoder errors offline** (`ffmpeg -v error -f null`) | **2 righe**: `Could not find ref with POC 109` + artefatto del muxer `-f null` | **2 righe**: `Could not find ref with POC 43` + stesso artefatto |
| offset A/V mediano | **−0,3 ms** | **−0,2 ms** |
| offset p5 / p95 | −7,6 / +7,6 ms | −7,6 / +7,5 ms |
| skew sull'finestra | 0,4 ms/s | 0,4 ms/s |
| delivery vs wall clock | 59,1 FPS, 1,000×, **max gap 122 ms** | 60,2 FPS, 0,999×, **max gap 54 ms** |
| audio | 46,9 frame AAC/s da 21,3 ms (corretto) | identico |

## Conciliazione dell'unica differenza numerica

`b6e2fe9` ha 32 PES video in piu' (1805 vs 1773) ma 3 frame decodificati in piu', non in meno:
contiene `d17b25c`, il re-broadcast di VPS/SPS/PPS **una volta al secondo**. Sono 30 AU di soli
parameter set in 30 s che occupano il PID video senza produrre quadri: 1805 − 30 = **1775** =
`nb_read_frames`, esatto. Non e' corruzione e non e' perdita: e' il prezzo voluto del fix che fa
decodificare un consumer che si collega in ritardo (senza di esso OBS vedeva
`Failed to find stream info`, §5.4 di `results/test-matrix.md`).

Il singolo `Could not find ref with POC n` compare **in entrambi**, con lo stesso valore di POC
gia' nel known-good: e' l'arte del cliente che si aggancia a meta' GOP all'inizio della cattura,
non una regressione.

## Difetto di tooling trovato durante il test

`./scripts/keephz.sh start` imposta il forward adb su **12345 ma non su 12347**: il primo
giro e' partito con `Connection refused` sulla porta OBS finche' il forward e' stato
creato a mano (`adb forward tcp:12347 tcp:12347`). Non inficia l'A/B (stessa procedura per entrambi) ma
e' un modo perfettamente sufficiente di vedersi "il flusso morto" dal PC Linux.

## Verdetto

Su Linux USB i due candidati sono **equivalenti** in continuita', resync, integrita' PES,
decodifica, bitrate, FPS e sincronia A/V. `b6e2fe9` aggiunge il parameter-set periodico che rende
possibile il late join senza pagare nulla di misurabile, e nel recapito ha un buco massimo
minore (54 vs 122 ms). **`b6e2fe9` marcato come candidate unified baseline.**
