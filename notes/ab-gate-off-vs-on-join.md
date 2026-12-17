# A/B late join, headless: `b6e2fe9` (gate OFF) vs `26bfc93` (gate ON)

Stesso setup dell'A/B USB: tablet su USB al PC Linux, stesso launcher, cambia solo `JAR_PATH`,
watchdog spento, un client alla volta, `unified` tornato a 0 tra i join. Ogni join e' un processo
fresco: `ffprobe` (rilevamento) poi `ffmpeg -t 10 -f null` con `probesize 5000000
analyzeduration 1000000`, e si contano **solo le righe `[hevc`** escludendo gli artefatti
`[null …] non monotonically increasing dts` prodotti dal muxer `-f null` nostro.

| | gate OFF `b6e2fe9` (md5 `87c0c2ab`) | gate ON `26bfc93` (md5 `c6f78cd6`) |
|---|---|---|
| join 1 | `Could not find ref with POC -11` (1 riga hevc) | **0 righe hevc** |
| join 2 | `Could not find ref with POC -7` (1 riga hevc) | **0 righe hevc** |
| join 3 | `Could not find ref with POC -4` (1 riga hevc) | **0 righe hevc** |
| streams rilevati | `stream,video,stream,audio` | `stream,audio,stream,video` |
| tick durante il test | 60,2 FPS / 9,04 Mbps / AudioLag 85,3 | 59,9 FPS / 9,11 Mbps / AudioLag 85,3 |

## Cosa dimostra

- Il gate fa esattamente il suo lavoro: **3 join su 3 puliti**, zero riferimenti mancanti, contro
  **3 su 3 sporchi** senza gate. Il POC negativo e' il classico aggancio a meta' GOP.
- Il costo del gate e' visibile nella firma del rilevamento: **l'ordine dei track si inverte**
  (`audio` prima di `video`), perche' il primo byte video di un client nuovo arriva piu' tardi -
  il gate trattiene gli AU fino al primo IRAP. Con `probesize 5000000` questo non cambia niente:
  il video viene rilevato comunque, con 0 errori di decodifica.
- **Predizione falsificabile per il test Windows:** se una finestra resta nera con probe **basso**
  (< ~193279 byte di roba utile) e' il probe, non il gate; se resta nera con probe a 5 MB e audio
  presente, il gate non c'entra niente e il sospetto si sposta sulla presentazione del player.
- `1250ca0` (cache/replay dell'IDR) **non e' in questo confronto**, per scelta di sessione: significa
  che con gate ON un client che si aggancia mentre il display non compone nulla riceve solo i
  parameter set e resta in attesa del primo IRAP. E' il prezzo deliberato di quel giro, e la
  decisione se pagarlo o no va presa dopo, non durante la live.
