> The two `.ts` captures named below are local evidence and are not included in this repository or its public snapshot; the measurements in this dossier come from those captures. Commands referencing them work only where the author kept the files.


# Wireless relay — stato WIP e bug rimasto (per riprendere senza rifare l'indagine)

Ambito: i commit da 888dd17 a HEAD. La modalità wireless **trasporta** già A/V sincronizzato
corretto (misurato: 60 FPS, 9,4 Mbps, `continuity errors 0`, offset A/V −0,0/+0,2 ms), ma il
**relay** non è ancora in grado di far decodificare il video a un client locale. USB non è
mai stata toccata: resta il percorso della live.

## 0. Soluzione pratica già verificata (zero codice, zero firewall)

Il client chiama il muxer del tablet in diretta, esattamente come fa via `adb forward` su USB:

```
OBS/TikTok input:  tcp://192.0.2.10:12347?listen=0   formato: mpegts
```

Misurato qui, con `TRANSPORT=pull` attivo:

```
$ ffprobe -v error -show_entries stream=codec_name,width,height -of csv "tcp://192.0.2.10:12347?listen=0"
stream,hevc,1920,1200
stream,aac
```

Quindi: **un solo consumer wireless funziona oggi**. Il relay serve solo per (a) più consumer
locali contemporaneamente, (b) `--record`, (c) mascherare l'IP del tablet con `127.0.0.1`.

## 1. Sintomo del bug rimasto

Client locale del relay (`127.0.0.1:12347`) che si aggancia a flusso già partito:

* OBS: `[Media Source 'Media']: MP: Could not initialize audio or video` → poi
  `MP: Failed to find stream info` → **video nero, meter audio che si muove**;
* `ffprobe` → `stream,unknown` per lo stream 0, `stream,aac` per l'audio;
* stesso stream, stesso istante, preso **direttamente dal tablet** → `stream,hevc,1920,1200`.

## 2. Cosa è stato corretto durante la caccia (già in HEAD, NON annullare)

| # | Correzione | Perché |
|---|---|---|
| 1 | Engine: re-iniezione di VPS/SPS/PPS nel TS ogni 1 s (`KeepHz.java`, `lastConfigBroadcastUs`) | l'encoder è in **intra-refresh**: non emette mai un IDR e il config usciva una sola volta all'attacco del primo client. Un join tardivo non poteva inizializzare il decoder. Stessa PTS del frame successivo (un parameter set non è un'immagine). |
| 2 | Relay: coda consumer 8192 → **32768 pacchetti** | OBS si autoregola: smette di leggere per frazioni di secondo; con 1,5 s di coda il relay **bucava** il flusso (misurato `drop=479693` sul solo consumer locale, `drops=0` sul link). |
| 3 | Relay: **fase di sincronizzazione** (`Consumer.awaiting_unit_start`) | un consumer nuovo ereditava la coda di un AU a metà: PES troncato → `PES packet size mismatch` → AU scartato da ffmpeg. Ora si salta al primo `payload_unit_start_indicator` del PID video. |
| 4 | Relay: **pacchetto di config sintetizzato** in testa a ogni consumer (`build_config_packet`) | il config *deve* essere il primo PES video del client: ffmpeg sonda i primi pacchetti e se non trova i parameter set dice "probed stream 0 failed" e molla. CC = `(cc_del_frame − 1)`, PTS = frame−1 con **bit marker corretti** (byte2 LSB = 1), PCR copiato dal frame che segue. |
| 5 | Relay: `queue.clear()` (non `del deque[:]`) + `try/except` nell'accept loop | un `TypeError` su un singolo client **ammazzava l'intero listener locale**: OBS non riusciva più a riconnettersi e il sintomo sembrava un guasto del trasporto. |
| 6 | Strumento: `tools/ts_diag.py` | `head/nals/audit/probe/bisect/live`: è quello che ha localizzato il difetto. Da qui in poi, ripartire da `bisect`. |

Bug trovato e corretto lungo la strada (documentato perché ricorrente): il primo byte dopo
lo start code del **PES** è lo `stream_id` `0xE0`, che decodificato come header NAL dà **tipo 48**.
Confrontarlo con un NAL HEVC ha reso per un po' "veri" falsi negativi. L'header NAL comincia a
`9 + PES_header_data_length`.

## 3. Il difetto rimasto, esattamente

Confronto `probe` (output reale di `tools/ts_diag.py` su questi due file):

```
GOOD results/wireless-wip/good-direct-1.5mb.ts   (tardo join, dal muxer del tablet, via USB)
  Probe with size=193279, packets=5 detected hevc with score=51
  probed stream 0
  -> stream,hevc,1920,1200

BAD  results/wireless-wip/bad-relay-500k.ts      (tardo join, dal relay, stesso secondo)
  PES packet size mismatch
  Packet corrupt (stream = 0, dts = 95042379).
  probed stream 0 failed
  -> stream,unknown
```

Nel file "buono" il `PES packet size mismatch` **esiste comunque**, ma arriva *dopo* che la
sonda ha già accumulato 193279 byte e identificato HEVC. Nel file "cattivo" lo stesso evento
capita **prima** della soglia (~181 KB): ffmpeg passa a `MPEGTS_SKIP`, butta il PES accumulato e
non sonda più lo stream video. È una questione di **allineamento di fase**, non di trasporto.

Localizzazione con `bisect` (primi K pacchetti del cattivo + resto del buono):

```
K =   2 .. 768  -> hevc   (il config sintetizzato dal relay è corretto: hyb2 passa)
K >= 966        -> unknown
```

Il confine cade tra il pacchetto **966 e il 972** di `bad-relay-500k.ts`
(offset 181 608 .. 182 736): normali pacchetti di continuazione del PID video
(`PUSI=0`, `AFC=1`, CC continuo 0→9).

## 4. Ipotesi **escluse** con prove (da non perdere di vista)

* framing/trasporto: `audit` → `lunghezza errata 0`, `buchi di continuity 0`, `fuori sincrono 0`
  su tutti i 2659 pacchetti del file cattivo;
* PMT/PAT: **byte identici** fra i due file (`02 b0 17 00 01 c1 00 00 e1 01 f0 00 24 e1 01 f0 00 0f e1 02 f0 00 76 1e c8 8d`; `24`=HEVC, `0f`=AAC, PCR_PID=0x101);
* contenuto del config: i 99 byte del PES di config sono **identici** fra diretto e relay, e il
  pacchetto TS ricostruito è identico nella forma a quello del tablet (differiscono solo PCR/PTS);
* PTS duplicato config==frame: **non** è quello (patchato a −1 e a +100 s, il probe fallisce ugualmente);
* quantità di dati: 12 MB e 25 MB dal relay falliscono, 1,5 MB da diretto passano;
* config "troppo tardi": escluso, anche partendo **esattamente** dal config (`fromcfg.ts`, 24 MB
  di seguito) il probe fallisce;
* codec/muxer: USB è intatta e OBS via `adb forward` mostra il video (riferimento: `stream,hevc,1920,1200`).

## 5. Da dove ripartire (in ordine)

1. `./tools/ts_diag.py probe results/wireless-wip/bad-relay-500k.ts` per reprodure, poi
   `./tools/ts_diag.py bisect results/wireless-wip/bad-relay-500k.ts results/wireless-wip/good-direct-1.5mb.ts`.
2. Confrontare **l'AU che contiene il pacchetto 966** con l'equivalente del file buono: stampare
   `declared PES_packet_length` vs byte effettivamente seguiti *con la regola di ffmpeg*
   (`pes->pkt_len` confrontato col totale **dopo i 6 byte di testata PES**, inclusi i 2 flag e
   l'`PES_header_data_length`), non con la formula usata nell'audit (`length - 3 - hdlen` vs sola ES). Se il muxer
   considera lo **stuffing dell'adaptation field** in modo diverso nei due casi, è lì il difetto.
3. Ipotizzare che il colpevole sia l'`adaptation_length` dell'ultimo pacchetto di un AU (il muxer
   chiude l'AU con stuffing 0xFF e ffmpeg può leggere oltre il dichiarato).
4. Se nulla torna: **non riparare il relay, toglierlo dal percorso critico** — in `pull` OBS
   chiama `tcp://<tablet>:12347` e basta (vedi §0), e il relay resta solo per `--record`.
   In quella configurazione servirebbe al più un `--record` che apra un **secondo** socket verso
   il tablet (il muxer broadcast supporta N client: `Clients: raw=… unified=…`).
5. Verificare infine il **push via etere** (mai fatto: il firewall in ingresso blocca e la sessione
   non aveva privilegi sudo). Il codice del sink è validato solo via `adb reverse`.
   Regola necessaria sul PC: consentire in ingresso TCP 12348 dal tablet.

## 6. Comandi per rimettere in piedi la scena

```bash
./scripts/keephz.sh config                      # mostra il profilo risolto
./scripts/keephz.sh start 60                    # pull: il tablet ascolta su :12347
python3 tools/keephz_relay.py --connect 192.0.2.10:12347   # relay (qui il video non passa)
./tools/ts_diag.py live 127.0.0.1:12347 500000     # dump di un join tardivo
./tools/ts_diag.py probe /tmp/ts_diag_live.ts
```

Artefatti in questa cartella: `bad-relay-500k.ts` (500 KB, fallisce), `good-direct-1.5mb.ts`
(1,5 MB, passa). Un `good-direct-*.ts` fresco si rifà con un `adb forward tcp:12399 tcp:12347`
seguito da `ts_diag.py live 127.0.0.1:12399 1500000`, senza toccare la porta 12347 di OBS.
