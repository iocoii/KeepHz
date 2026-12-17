# HONOR MagicPad 2 + Call of Duty: Mobile
## Rapporto tecnico non-root per massimizzare efficienza, 120 FPS sostenuti e margine termico

**Versione:** 1.0  
**Data di ricerca:** 31 agosto 2026  
**Dispositivo target:** HONOR MagicPad 2, modello globale tipico ROD2-W09  
**Gioco target:** Call of Duty: Mobile Global, package Android `com.activision.callofduty.shooter`  
**Vincolo fondamentale:** nessun root; nessuna modifica del client di gioco, dei file di gioco o della memoria del processo; niente tweak che richiedano bypass delle protezioni termiche.  
**Obiettivo primario:** mantenere **120 FPS realmente presentati** il più stabilmente possibile, minimizzando potenza assorbita, temperatura e thermal throttling.  
**Obiettivo secondario:** preservare abbastanza headroom da tollerare anche carichi aggiuntivi come registrazione schermo, senza progettare l'intera configurazione attorno alla registrazione.

---

# 0. TL;DR tecnico

Il MagicPad 2 è già una piattaforma sorprendentemente adatta a questo obiettivo. Ha Snapdragon 8s Gen 3, OLED 3000×1920 e pannello dichiarato 144 Hz; nei test indipendenti di un'ora il punto più caldo della scocca ha raggiunto circa 39,4 °C in ambiente a circa 20,9 °C e il calo medio negli stress test 3DMark è stato circa il 10%. Non è quindi un tablet con una dissipazione disastrosa. Il problema è **spendere bene il budget termico**. [H1][N1]

La strategia migliore non è "forzare tutto al massimo". Su un SoC mobile il consumo dinamico cresce grossolanamente come:

\[
P_{dyn} \propto C \cdot V^2 \cdot f
\]

e vicino ai clock massimi la tensione necessaria sale. Per questo un sistema che raggiunge 120 FPS a clock moderati può essere più veloce *nel lungo periodo* di uno lanciato subito in modalità turbo, che brucia il margine termico e poi viene strozzato.

La configurazione da cui partire è:

- display HONOR in modalità **Alta**, verificando che durante CODM il display lavori realmente a 120 Hz;
- CODM **120 FPS nativi**, qualità grafica bassa o comunque ridotta quanto basta;
- ombre, SSAO, bloom, DoF, riflessi e altri effetti costosi disattivati;
- **VRS da testare ON**;
- **Vulkan da testare A/B** contro OpenGL perché in teoria è più efficiente, ma la sua qualità dipende dalla build di CODM;
- Super Resolution e Performance Self Adaptive da testare separatamente, non accese per fede religiosa;
- Lobby Dynamic Frame Rate OFF se l'obiettivo è risparmiare energia fuori dalla partita;
- Shader Preload dopo update/cache wipe;
- niente ricarica durante le sessioni, **oppure Bypass Charging** se la build MagicOS del tablet lo espone e il test conferma che funziona;
- cover rimossa, retro libero e ventilato;
- luminosità manuale bassa/moderata;
- modalità Prestazioni HONOR solo se i test dimostrano che risolve un limite di scheduler/power policy prima del limite termico;
- cached-app freezer Android attivo/default e background delle app inutili limitato;
- come tweak avanzato non-root più promettente: **Game Mode backbuffer downscaling** via ADB a 0,95 o 0,90, se la build lo permette e CODM non fa opt-out;
- misurazione seria con `SurfaceFlinger --timestats`, non con il solo indicatore "120 Hz".

Il punto chiave è distinguere:

1. **refresh del display**;
2. **FPS che CODM produce/presenta**;
3. **frame pacing**, cioè quanto regolari sono quei frame;
4. **temperatura/margine termico**;
5. **limite CPU, GPU, OS o gioco**.

Se non separi questi cinque fenomeni, finisci a cambiare 14 toggle, il tablet sembra "più fluido" per tre minuti e non sai quale modifica abbia funzionato.

---

# 1. Affidabilità delle informazioni

Nel report uso quattro livelli:

- **A – forte:** documentazione Android/AOSP, HONOR, Qualcomm, Activision o altra fonte primaria.
- **B – buona:** benchmark indipendenti riproducibili o documentazione tecnica di vendor usata con il giusto contesto.
- **C – comunità:** comportamento osservato da utenti MagicPad 2/CODM, utile per generare test ma non sufficiente da solo a dimostrare causalità.
- **D – pista sperimentale:** tweak plausibile ma OEM-specifico, fragile fra update o non verificato direttamente sul MagicPad 2 corrente.

Ogni volta che una funzione è "supportata dallo Snapdragon", questo **non significa** che HONOR o CODM la stiano usando. Una capacità silicon-level e una feature realmente attiva sono due cose totalmente diverse.

---

# 2. Baseline hardware: cosa stiamo realmente ottimizzando

## 2.1 Display

HONOR dichiara per MagicPad 2:

- OLED 12,3";
- 3000×1920;
- 290 PPI;
- refresh adattivo fino a 144 Hz;
- luminosità massima dichiarata fino a 1600 nit;
- 1,07 miliardi di colori. [H1]

La risoluzione nativa contiene:

\[
3000 \times 1920 = 5.760.000 \text{ pixel}
\]

A 120 frame/s, un renderer che ridisegnasse l'intero framebuffer nativo muoverebbe concettualmente:

\[
5,76M \times 120 = 691,2M \text{ pixel-frame/s}
\]

Non è una misura dei FLOP reali e non include overdraw, shading, geometria, compute o bandwidth, ma rende evidente perché una piccola riduzione lineare della risoluzione ha un effetto quadratico sul numero di pixel.

## 2.2 SoC

Snapdragon 8s Gen 3 è una piattaforma 4 nm con CPU Kryo fino a 3,0 GHz e GPU Adreno. Qualcomm dichiara supporto Vulkan 1.3 e funzioni della famiglia Snapdragon Elite Gaming, inclusi Game Super Resolution e Adreno Frame Motion Engine 2.0. [Q1]

Due note fondamentali:

- **Vulkan supportato dall'hardware non significa Vulkan ottimizzato da CODM in ogni season.**
- **Adreno Frame Motion Engine 2.0 non equivale a 120 FPS nativi del motore.** È una tecnologia di frame generation/interpolazione. Per uno shooter competitivo, 120 frame realmente simulati/renderizzati sono preferibili a 60/90 frame reali più frame sintetici, perché l'input e lo stato del gioco non vengono aggiornati alla frequenza dei frame generati.

## 2.3 Batteria e ricarica

HONOR dichiara 10.050 mAh e SuperCharge 66 W. [H1]

Questo non significa che giocare collegati sia una buona idea. HONOR stessa spiega che gaming e ricarica simultanei aumentano il calore, e che ad alta temperatura il sistema riduce la corrente di carica. [H4][H5]

## 2.4 Prestazioni sostenute

Notebookcheck ha misurato, dopo un'ora di Burnout Benchmark:

- massimo superficiale circa **39,4 °C**;
- ambiente circa **20,9 °C**;
- calo medio nei test di stress 3DMark circa **10%**, anche con Performance Mode attiva. [N1]

Questo dato è incoraggiante, ma va interpretato correttamente:

- 20,9 °C di ambiente sono condizioni favorevoli;
- CODM a 120 FPS ha un frame budget di appena **8,33 ms**;
- un 10% di regressione può essere irrilevante a 60 FPS e invece sufficiente a rompere il lock a 120;
- una superficie a 39 °C non dice direttamente la temperatura della junction del SoC.

---

# 3. Il vero target: frame time, non il numerino "120"

Il frame budget è:

| Target | Budget per frame |
|---|---:|
| 60 FPS | 16,67 ms |
| 90 FPS | 11,11 ms |
| 120 FPS | 8,33 ms |
| 144 FPS | 6,94 ms |

Per 120 FPS non basta una media di 119,8. Un run può avere media eccellente e contemporaneamente produrre stutter violentissimi.

Le metriche utili sono:

- Average FPS;
- P90/P95/P99 del `presentToPresent`;
- percentuale di frame > 10 ms;
- percentuale di frame > 12,5 ms;
- percentuale di frame > 16,67 ms;
- tempo dall'inizio della sessione al primo decadimento persistente sotto 115 FPS;
- temperatura/margine termico;
- consumo batteria normalizzato;
- refresh fisico del display.

Per un profilo competitivo molto buono, un criterio pratico potrebbe essere:

- media finale 10 minuti ≥119 FPS;
- pochissimi frame >16,67 ms;
- P99 vicino o sotto ~10 ms;
- nessuna tendenza discendente di FPS dopo il warm-up;
- nessun thermal status significativo.

Non è uno standard ufficiale. È un criterio operativo.

---

# 4. 120 Hz, 144 Hz e la stranezza MagicPad 2

HONOR vende il pannello come 144 Hz. [H1]

La community del MagicPad 2 ha però raccolto dump SurfaceFlinger in cui il display espone modalità fisiche **60 / 90 / 120 / 144 Hz**, mentre la policy attiva in modalità High usa 120 Hz come default e range 120-120. Un dump condiviso mostra:

- active display 3000×1920 @120;
- render rate 120;
- modalità 144 presente ma non selezionata dalla policy. [C1]

Altri utenti hanno osservato che la modalità Dynamic può tenere alcune app a 60 Hz, mentre High/90/144 evita parte di queste limitazioni. [C2]

Per CODM il fatto che il sistema preferisca 120 è, paradossalmente, perfetto: il target è 120 FPS. Forzare 144 Hz mentre il gioco produce 120 frame non crea nuovi frame e aumenta potenzialmente il costo del display/compositor.

## 4.1 Android 15/16 complica il quadro

Google documenta che da Android 15 i giochi partono con un default di 60 Hz per ridurre i consumi; per ottenere 120 il gioco deve richiedere esplicitamente frame rate elevati tramite Frame Rate API o Swappy. Il sistema può comunque ignorare la richiesta per batteria, temperatura o altre policy. [A3]

Poiché MagicOS 10 sul MagicPad 2 è Android 16 in molti mercati globali, se un giorno CODM resta inspiegabilmente a 60 FPS **non significa automaticamente che la GPU sia lenta**.

Bisogna diagnosticare:

- display a 60 e gioco a 60 → possibile policy OS/app;
- display a 120 e gioco a 60 → limite/setting del gioco;
- display a 120 e gioco parte a 120 poi cala → termica/power;
- display a 120 e gioco oscilla 105-120 da freddo → bottleneck CPU/GPU/game code.

---

# 5. Impostazioni CODM: cosa costa davvero

La UI cambia fra season e regioni. Il principio non cambia.

## 5.1 Frame Rate: Ultra / 120

Priorità assoluta: chiedere **120 FPS nativi**.

Qualsiasi funzione HONOR/Qualcomm di frame interpolation va considerata separatamente. Non deve mascherare una pipeline di gioco a 60/90 FPS.

## 5.2 Qualità grafica

Per il target "efficienza massima a 120", **Low** è il baseline corretto.

Ma non bisogna trasformarlo in dogma: una volta stabiliti 120 sostenuti, alcune impostazioni poco costose possono essere rialzate senza rompere l'efficienza. Il test decide.

## 5.3 Ombre

OFF o minimo.

Un vecchio ma tecnicamente molto interessante progetto Samsung/TiMi su **Call of Duty Mobile reale** ha identificato la shadow distance come fattore scalabile con impatto CPU fino a circa il 10% nel loro scenario. [S1]

Non trasferire quel numero 1:1 alla build 2026, ma la direzione è chiarissima: le ombre non sono decorazione gratis.

## 5.4 Foliage LOD e Animation LOD

Nello stesso studio:

- Foliage LOD scaricava circa 0-5% GPU;
- Animation LOD circa 0-5% CPU/GPU nel loro profilo. [S1]

Se CODM espone indirettamente queste complessità tramite "Graphic Quality", Low è vantaggioso anche quando il collo di bottiglia non è puramente pixel shading.

## 5.5 SSAO

OFF per il profilo competitivo.

Aggiunge ambient occlusion screen-space, cioè un pass di rendering aggiuntivo. La community 2026 segnala anche stagioni in cui il toggle ha avuto bug. [C6]

## 5.6 Bloom / Depth of Field / God Rays / riflessi / effetti ottici

OFF.

Sono post-process o effetti di qualità che non aiutano il riconoscimento competitivo e mangiano GPU/bandwidth. Snapdragon 8s Gen 3 ha accelerazione per post-processing, ma "accelerato" non significa "gratuito". [Q1]

## 5.7 Anti-aliasing

OFF nel profilo termico minimo.

Se il downscale rende troppo evidente l'aliasing, può avere senso confrontare:

- 1.00 + AA off;
- 0.90 + AA off;
- 0.90 + AA on.

La combinazione migliore non può essere decisa a priori.

## 5.8 Variable Rate Shading (VRS)

**Primo candidato da tenere ON**, a condizione che non produca artefatti fastidiosi.

Il principio: ridurre la frequenza di shading nelle zone dove il dettaglio è meno percettibile, conservandolo dove conta. È esattamente il tipo di tecnica che migliora performance per watt. La community CODM 2026 descrive il toggle in questa direzione. [C6]

A/B obbligatorio perché implementazione e compatibilità cambiano.

## 5.9 Vulkan Rendering

**Da testare, non da venerare.**

In teoria Vulkan riduce overhead CPU/driver e può migliorare efficienza, soprattutto a frame rate elevati. Snapdragon 8s Gen 3 supporta Vulkan 1.3. [Q1]

Ma CODM ha avuto season/build in cui utenti hanno segnalato:

- toggle Vulkan scomparso;
- reset di impostazioni;
- rendering bug risolti tornando temporaneamente a OpenGL.

Quindi:

1. fai shader preload;
2. 20-30 minuti Vulkan;
3. misura frame-time e temperatura;
4. stesso test OpenGL;
5. tieni quello che vince **sul build corrente**.

## 5.10 Super Resolution

Qui bisogna correggere una semplificazione comune: "upscaling = più lavoro = sempre peggio" non è necessariamente vero.

Ci sono due possibilità:

1. il gioco renderizza allo stesso internal resolution e aggiunge un pass di super-resolution → costo aggiuntivo;
2. il gioco abbassa l'internal resolution e usa l'upscaler per ricostruire → può **ridurre** il costo totale.

La community descrive la funzione come upscaling, ma non documenta in modo affidabile quale pipeline usi CODM sul MagicPad 2. [C6]

Quindi baseline OFF; poi A/B ON. Se migliora frame-time/temperatura a qualità accettabile, usarla è razionale.

## 5.11 Performance Self Adaptive

Per benchmarking: **OFF**.

Per uso quotidiano: da testare.

Se modifica la qualità in tempo reale per preservare frame rate può essere prezioso termicamente. Ma durante un benchmark rende impossibile sapere quale workload stai misurando.

Curiosamente la filosofia è coerente con il vecchio lavoro Samsung/TiMi: anticipare il thermal throttling riducendo selettivamente qualità può produrre FPS *più* stabili di una strategia che lascia tutto al massimo fino al collasso termico. [S1]

## 5.12 Lobby Dynamic Frame Rate

Per il nostro obiettivo: **OFF**.

La community 2026 riporta che il toggle può alzare la lobby da ~30 a ~60 FPS. [C6]

Fantastico se vuoi ammirare il Battle Pass con il doppio dei frame. Inutile se vuoi entrare nel match con più margine termico.

## 5.13 Match Replay

Se disponibile: baseline **OFF**.

Nella community CODM di aprile 2026 diversi utenti hanno associato stutter post-update alla funzione e riferito miglioramenti disattivandola. È evidenza C, non prova causale. [C8]

## 5.14 Shader Preload

Da eseguire:

- dopo major update;
- dopo pulizia cache/dati che lo invalida;
- quando compaiono stutter da shader/resource compilation.

Thread 2026 convergono sul beneficio contro stutter post-update, ma non esiste una buona prova che debba essere eseguito ad ogni lancio. [C7][C8]

## 5.15 Resource pack HD vs Standard

CODM consente di non scaricare tutto.

Per efficienza estrema:

- evita risorse cosmetiche/mappe inutilizzate;
- interrompi download in background prima del benchmark;
- se compaiono stutter/memory pressure, testa Standard Assets.

Attenzione: texture più grandi impattano soprattutto memoria/bandwidth/storage, non necessariamente il compute shader puro. Su 12 GB di RAM il vantaggio può essere piccolo; non dare per scontato che "texture low" valga 10 FPS.

---

# 6. MagicOS: impostazioni ufficiali che hanno senso

## 6.1 Performance Mode

HONOR documenta che Performance Mode massimizza potenza CPU/GPU, ma aumenta drain e temperatura. [H3]

Il metodo corretto è:

**Baseline:** modalità normale/bilanciata.

Se:

- 120 FPS sono già stabili → Performance Mode OFF è probabilmente più efficiente;
- il gioco perde frame da freddo e senza segni termici → testa Performance Mode;
- Performance Mode migliora i primi 5 minuti ma peggiora gli ultimi 10 → stai comprando prestazione iniziale al prezzo del thermal headroom.

Non confondere "clock più alto" con "prestazione sostenuta più alta".

## 6.2 Game Manager

Usa le funzioni a costo quasi zero:

- non disturbare;
- blocco notifiche;
- prevenzione touch accidentali, se utile.

Disattiva per il baseline:

- enhancement grafici;
- super-resolution OEM;
- frame-rate enhancement/interpolation OEM;
- filtri video.

HONOR stessa consiglia di ridurre/disabilitare gli enhancement del Game Manager quando il dispositivo scalda. [H2]

Dopo aver ottenuto un baseline serio, puoi testare ogni enhancement singolarmente.

## 6.3 Luminosità

HONOR raccomanda luminosità manuale più bassa e auto-brightness disattivata durante gaming caldo. [H2]

Su OLED il consumo dipende anche dall'APL, cioè dalla quantità/luminosità dei pixel accesi.

Per test scientifici:

- luminosità manuale fissa;
- niente auto;
- stesso valore in ogni run.

Per uso indoor competitivo, 30-50% è un range ragionevole da cui partire, ma la percentuale UI non è una misura lineare di nit.

## 6.4 Audio

HONOR consiglia di abbassare volume speaker o usare cuffie per ridurre il consumo durante gaming. [H2]

Otto speaker sono belli. Otto speaker non sono alimentati dalla forza dell'amicizia.

## 6.5 App Launch / background

MagicOS permette di gestire per-app:

- auto-launch;
- secondary launch;
- esecuzione in background.

Per le app non necessarie durante CODM:

1. disattiva "Gestisci automaticamente";
2. nega auto-launch;
3. nega secondary launch;
4. nega background dove non serve.

Per CODM non applicare restrizioni idiote al processo in foreground.

Per eventuale screen recorder, lascia il recorder autorizzato.

HONOR documenta esplicitamente i controlli di background e ottimizzazione batteria. [H6]

## 6.6 RAM Turbo

Il MagicPad 2 viene pubblicizzato come 12 GB + 8 GB tramite memory expansion/compression. [H1]

Non esiste evidenza forte che disabilitarla migliori CODM. Su alcune build del MagicPad 2 la community riferisce che non c'è nemmeno un toggle ufficiale.

Conclusione: **bassa priorità**. Non usare comandi ADB presi da guide Xiaomi/Samsung per "disabilitare swap" senza sapere quale servizio HONOR stai toccando.

## 6.7 Update MagicOS

Nel 2026 utenti globali/UK/Italia hanno ricevuto MagicOS 10 / Android 16 sul MagicPad 2. [C3]

Questo cambia la gestione high-refresh perché Android 15+ ha policy nuove per i giochi. [A3]

Regola di laboratorio:

- registra sempre build number;
- dopo major OTA aspetta che finiscano ottimizzazione, Play Store e download;
- non giudicare una build nei primi minuti post-update;
- rifai baseline dopo ogni update serio.

---

# 7. Bypass Charging: potenzialmente enorme, ma verifica la tua build

HONOR ha ormai documentazione ufficiale dedicata al **Bypass Charging** come funzione per ridurre calore durante gaming/streaming. [H7]

Sul MagicPad 2 la situazione è variata nel tempo:

- community 2026: alcuni utenti europei inizialmente non lo avevano;
- giugno 2026: un proprietario MagicPad 2 riferisce che un update lo ha abilitato. [C4]

Non assumere che esista sulla tua build.

## Test corretto

1. collega caricatore compatibile;
2. apri CODM;
3. Game Manager;
4. cerca Bypass Charging / alimentazione diretta;
5. abilitalo;
6. osserva batteria per 20-30 min.

Se il battery percentage resta sostanzialmente stabile e la temperatura è migliore rispetto alla ricarica normale, la funzione è utile.

Non assumere però che "bypass" significhi sempre uno schema elettrico identico a quello di un laptop. L'implementazione OEM non è completamente documentata.

Se non c'è bypass: **gioca scollegato**.

HONOR stessa sconsiglia gaming durante charging perché i due carichi termici si sommano. [H4][H5]

---

# 8. Raffreddamento: il tweak che nessuna app può battere

## 8.1 Ambient temperature

Notebookcheck ha testato intorno a 20,9 °C. [N1]

A 30 °C hai grossolanamente ~9 °C in meno di delta-T verso l'ambiente rispetto a quel test.

Questo non si traduce linearmente in 9 °C in più sul SoC, ma la direzione fisica è inevitabile: meno gradiente → meno calore evacuato a parità di condizioni.

Per sessioni "lock 120":

- ambiente ideale ~20-24 °C;
- niente sole;
- niente stanza soffocante.

## 8.2 Cover

Rimuovila.

HONOR lo raccomanda esplicitamente. [H2]

## 8.3 Supporto

Evita:

- letto;
- divano;
- coperta;
- superfici morbide.

Usa uno stand che lasci il retro il più esposto possibile.

## 8.4 Ventola

Per un tablet grande, una ventola che muove aria su un'ampia zona del retro può essere più sensata di un mini-cooler localizzato.

Vantaggi:

- aumenta convezione;
- usa l'intero chassis come heat spreader;
- zero rischio di condensa se l'aria è a temperatura ambiente;
- nessun punto freddo estremo.

HONOR stessa suggerisce un clip-on fan. [H2]

## 8.5 Peltier / TEC

Può essere più potente ma va trattato come esperimento:

- localizza prima l'hotspot dopo 20 min di gioco;
- non raffreddare a caso un angolo;
- alimenta il cooler separatamente;
- attenzione a condensa se la superficie scende sotto il dew point;
- non usare un TEC gelido come se più freddo fosse infinitamente meglio.

Per il MagicPad 2 non esiste una mappa termica/teardown abbastanza solida da indicare con certezza il punto ottimale del TEC. Una ventola full-back è quindi la prima scelta a basso rischio.

---

# 9. Android non-root avanzato: ADB come strumento, non come magia nera

Prima installa Android SDK Platform Tools.

Il package CODM Global verificato è:

```text
com.activision.callofduty.shooter
```

---

# 10. Snapshot iniziale: prima di toccare qualunque cosa

Salva sempre lo stato precedente.

```bash
adb devices

adb shell getprop ro.product.model
adb shell getprop ro.build.version.release
adb shell getprop ro.build.version.sdk
adb shell getprop ro.build.display.id

adb shell dumpsys package com.activision.callofduty.shooter \
  | grep -E 'versionName|versionCode'

adb shell settings get system min_refresh_rate
adb shell settings get system peak_refresh_rate

adb shell device_config get game_overlay \
  com.activision.callofduty.shooter

adb shell dumpsys battery > baseline_battery.txt
adb shell dumpsys thermalservice > baseline_thermal.txt
adb shell dumpsys display > baseline_display.txt
```

Se `thermalservice` funziona, AOSP mostra che il dump può includere:

- Thermal Status;
- temperature cached;
- temperature correnti dal Thermal HAL;
- cooling devices. [A9]

Su build OEM alcune voci possono essere filtrate o rinominate.

**Non usare** comandi tipo `thermalservice override-status` per giocare. Servono per test software, non per "sbloccare il thermal throttling".

---

# 11. Misurare gli FPS veri con SurfaceFlinger

Google nel 2026 raccomanda esplicitamente `SurfaceFlinger --timestats` per misurare Average FPS, P90 e P99 nei giochi. Include frame OpenGL, Vulkan e UI. [A1][A2]

## Avvio

```bash
adb shell dumpsys SurfaceFlinger --timestats -clear -enable
```

Gioca il run standardizzato.

## Dump

```bash
adb shell dumpsys SurfaceFlinger --timestats -dump \
  > codm_timestats_run01.txt
```

Cerca la sezione con `layerName` contenente il package CODM.

Dovresti trovare:

```text
averageFPS = ...
presentToPresent ...
```

## Stop

```bash
adb shell dumpsys SurfaceFlinger --timestats -disable
```

Questo è molto più utile di "Show refresh rate":

- Show refresh rate → Hz del display;
- SurfaceFlinger timestats → frame realmente presentati dal layer.

---

# 12. Parser minimale per l'istogramma

Se il dump contiene bucket tipo `8ms=... 9ms=...`, questo script offline calcola una distribuzione approssimata.

```python
import re
from pathlib import Path

text = Path("codm_timestats_run01.txt").read_text(
    encoding="utf-8", errors="ignore"
)

m = re.search(r"averageFPS\s*=\s*([0-9.]+)", text)
if m:
    print("Average FPS:", float(m.group(1)))

pairs = [
    (int(ms), int(count))
    for ms, count in re.findall(r"(\d+)ms=(\d+)", text)
]

pairs.sort()
total = sum(c for _, c in pairs)
print("Histogram frames:", total)

def percentile(p):
    target = total * p
    acc = 0
    for ms, count in pairs:
        acc += count
        if acc >= target:
            return ms

for p in (0.50, 0.90, 0.95, 0.99):
    print(f"P{int(p*100)}:", percentile(p), "ms")

for threshold in (10, 12, 16, 20):
    slow = sum(c for ms, c in pairs if ms > threshold)
    print(f">{threshold} ms: {slow / total * 100:.3f}%")
```

Nota: SurfaceFlinger usa un istogramma discretizzato, quindi i percentili sono approssimati al bucket.

---

# 13. Game Mode Backbuffer Downscaling: il tweak non-root più interessante

Google documenta un intervento Game Mode che ridimensiona il **backbuffer** del gioco. [A4]

L'idea è renderizzare meno pixel e riscalare l'output.

Google riporta, nei propri scenari compatibili, riduzioni fino a circa:

- **30% di carico GPU**;
- **10% di consumo del sistema**.

Non sono promesse per il MagicPad 2. Sono un'indicazione del potenziale. [A4]

## 13.1 Backup obbligatorio

```bash
adb shell device_config get game_overlay \
  com.activision.callofduty.shooter
```

Se non restituisce `null`, copia **esattamente** la stringa.

## 13.2 Test 0,95

```bash
adb shell device_config put game_overlay \
  com.activision.callofduty.shooter \
  mode=2,downscaleFactor=0.95

adb shell cmd game mode performance \
  com.activision.callofduty.shooter
```

Chiudi completamente e riapri CODM.

## 13.3 Test 0,90

```bash
adb shell device_config put game_overlay \
  com.activision.callofduty.shooter \
  mode=2,downscaleFactor=0.90

adb shell cmd game mode performance \
  com.activision.callofduty.shooter
```

Riavvia il gioco.

## 13.4 Tabella sul MagicPad 2

| Scale | Render teorico | Pixel/frame | Riduzione pixel | Pixel-frame/s a 120 |
|---:|---:|---:|---:|---:|
| 1,00 | 3000×1920 | 5,760 M | 0% | 691,2 M/s |
| 0,95 | 2850×1824 | 5,198 M | 9,75% | 623,8 M/s |
| 0,90 | 2700×1728 | 4,666 M | 19,0% | 559,9 M/s |
| 0,85 | 2550×1632 | 4,162 M | 27,75% | 499,4 M/s |
| 0,80 | 2400×1536 | 3,686 M | 36,0% | 442,4 M/s |
| 0,75 | 2250×1440 | 3,240 M | 43,75% | 388,8 M/s |
| 0,70 | 2100×1344 | 2,822 M | 51,0% | 338,7 M/s |

Google raccomanda di non scendere sotto circa 0,70 e definisce 0,90 una riduzione relativamente poco evidente. [A4]

## 13.5 Perché 0,90 è il candidato migliore

Su 290 PPI, 0,90 lascia comunque una densità apparente molto alta e riduce i pixel di **19%**.

Il beneficio può apparire anche se sei CPU-bound:

- non aumenterà necessariamente gli FPS;
- può abbassare GPU power;
- può liberare headroom termico che la CPU sfrutta per tenere clock stabili.

## 13.6 Caveat seri

L'intervento può:

- essere ignorato dall'OEM;
- essere ignorato se il gioco fa opt-out;
- richiedere una specifica configurazione Game Mode;
- produrre UI/toast strani;
- essere ripristinato da un update/reboot.

Quindi **verifica**, non credere.

## 13.7 Revert

Se prima era `null`:

```bash
adb shell device_config delete game_overlay \
  com.activision.callofduty.shooter

adb shell cmd game mode standard \
  com.activision.callofduty.shooter
```

Se esisteva una stringa OEM precedente, ripristina quella esatta.

---

# 14. Cached Apps Freezer: ridurre rumore CPU senza ammazzare tutto

AOSP documenta da Android 11 il cached-app freezer. In Android 14+ il comportamento è più robusto: i processi cached vengono congelati circa 10 secondi dopo l'ingresso nello stato cached e scongelati quando serve. [A5]

Il vantaggio concettuale:

- l'app resta in RAM;
- i thread non consumano CPU mentre congelati;
- meno wakeup/CPU contention;
- meno cold start rispetto al kill.

Controlla nelle Developer Options:

**Suspend execution for cached apps / Sospendi esecuzione app memorizzate nella cache**

Se presente:

- lascia **Enabled** o Device Default se il default è già attivo;
- testalo esplicitamente solo se vuoi confermare.

ADB:

```bash
adb shell device_config get \
  activity_manager_native_boot use_freezer
```

AOSP documenta anche:

```bash
adb shell device_config put \
  activity_manager_native_boot use_freezer true

adb reboot
```

Revert:

```bash
adb shell device_config delete \
  activity_manager_native_boot use_freezer

adb reboot
```

oppure ripristina il valore precedente.

Non modificare `max_cached_processes`: è una leva da test di sistema, non un "gaming tweak".

---

# 15. Refresh rate via Settings.System: pista ADB a bassa priorità

AOSP Android 16 contiene ancora le chiavi:

```text
min_refresh_rate
peak_refresh_rate
```

e il CTS usa comandi `settings get/put system` su queste chiavi. [A10]

Prima:

```bash
adb shell settings get system min_refresh_rate
adb shell settings get system peak_refresh_rate
```

Esperimento:

```bash
adb shell settings put system min_refresh_rate 120.0
adb shell settings put system peak_refresh_rate 120.0
```

Poi verifica con:

```bash
adb shell dumpsys display | grep -iE 'refresh|mode|fps'
```

e con Show Refresh Rate.

**Perché è solo livello D:** HONOR può sovrascrivere queste chiavi con proprie policy. Esistono device HONOR in cui il comando cambia il setting ma non il comportamento reale.

Revert sicuro se prima era `null`:

```bash
adb shell settings delete system min_refresh_rate
adb shell settings delete system peak_refresh_rate
```

Altrimenti ripristina i valori salvati.

Per CODM, se High mode produce già 120 Hz stabili, questo tweak è inutile.

---

# 16. Thermal telemetry senza root

## 16.1 `dumpsys thermalservice`

```bash
adb shell dumpsys thermalservice
```

AOSP mostra che il servizio può esporre:

- Thermal Status;
- sensori e temperature;
- Thermal HAL;
- cooling devices. [A9]

Esempio di logging Bash ogni 10 secondi:

```bash
while true; do
  echo "===== $(date -Iseconds) ====="
  adb shell dumpsys thermalservice \
    | grep -iE 'Thermal Status|Temperature|skin|cpu|gpu|battery|batt'
  sleep 10
done | tee thermal_log.txt
```

Non tutti i sensori HONOR saranno accessibili.

## 16.2 Thermal Headroom API

Android espone `PowerManager.getThermalHeadroom()`. [A6]

Interpretazione Google:

- ~0 → molto margine;
- 1,0 → soglia di severe throttling;
- >0,85 → possibile light throttling;
- >0,95 → possibile moderate;
- >1,0 → possibile severe.

Non è un comando shell standard. Per usarlo bene senza root puoi:

- creare una piccola app monitor;
- usare un'app open source affidabile che chiami l'API;
- campionare **non più di una volta ogni 10 s**, altrimenti può restituire NaN. [A6]

Questo sarebbe un eccellente mini-progetto ausiliario: un overlay/log CSV con timestamp, thermal headroom, thermal status, battery temp e refresh.

---

# 17. Perfetto: quando vuoi sapere *perché* perdi frame

Perfetto è lo strumento di tracing Android ufficiale. Può raccogliere:

- scheduling CPU;
- CPU frequency;
- idle state;
- ftrace;
- process/thread activity;
- battery counters;
- power rails se l'hardware/OEM li espone. [A7][A8]

Perfetto documenta sia gli eventi `power/cpu_frequency` sia il polling sysfs. [A11]

Per un'indagine seria:

1. riproduci un drop dopo 15-20 min;
2. registra una trace corta attorno al drop;
3. cerca:
   - frequenze big core che scendono;
   - GPU/driver thread in ritardo;
   - main/render thread schedulati male;
   - processi estranei che fanno burst CPU;
   - thermal events;
   - variazioni power rail, se disponibili.

Attenzione: l'On-Device Power Rail Monitoring non è disponibile su tutti i dispositivi. [A8]

Per un agente senza web, la regola è semplice: **SurfaceFlinger misura il sintomo; Perfetto serve a trovare la causa**.

---

# 18. Shizuku/Hail: utile, ma usalo con precisione

Shizuku consente ad app autorizzate di usare privilegi ADB senza root.

Hail può, a seconda della modalità:

- force-stop;
- disable;
- suspend;
- uninstall/reinstall per user.

Il progetto stesso precisa un punto importante: **Suspend non necessariamente impedisce a un'app di girare in background**. [C10]

Quindi per ridurre background durante CODM:

- preferisci prima i controlli HONOR App Launch;
- poi cached-app freezer;
- solo per app particolarmente rompiscatole usa force-stop/disable con Hail/Shizuku.

Non disabilitare componenti di sistema a caso perché qualche video YouTube mostra "20 FPS FREE".

## 18.1 Candidate sicure

App utente non necessarie:

- social;
- e-commerce;
- client video;
- launcher secondari;
- store non necessari;
- app con sync aggressivo.

## 18.2 Componenti da non toccare alla cieca

- SystemUI;
- servizi power/thermal;
- SurfaceFlinger;
- servizi display;
- Google Play Services;
- servizi rete;
- componenti HONOR non identificati;
- Game Manager.

---

# 19. HNAPS / iAware: pista community, NON baseline

Qui siamo nel territorio interessante ma fragile.

La community HONOR ha documentato casi in cui congelare/disabilitare servizi chiamati **HnAps** e/o **iAware** con Shizuku/小黑屋 ha fatto comparire controlli high-refresh per più app. [C11][C12]

Un thread HONOR Club del 2026 conferma indirettamente che MagicOS adatta il refresh per app in base a power/performance; nello stesso thread utenti suggeriscono rimuovere HNAPS per forzare 120. [C11]

Problemi:

- non è una procedura ufficiale;
- package/service identity può cambiare;
- può interferire con power policy più ampia;
- non serve se CODM ha già 120;
- dopo update potrebbe rompere altro;
- non sappiamo se aumenti il consumo globale.

**Raccomandazione:** non farlo finché `SurfaceFlinger` non dimostra che il problema è davvero una policy HONOR che blocca CODM a 60/90.

Se il display è già 120 e CODM presenta 120, HNAPS/iAware non hanno nulla da offrirti.

---

# 20. Wi‑Fi: separare rete da rendering

CODM può sembrare "laggy" anche a frame rate perfetto.

Tre categorie:

- **render stutter:** frame time cattivo;
- **network jitter/packet loss:** avversari teletrasportati, hit ritardate;
- **input latency:** frame rate + touch + pipeline.

Per il test:

- stesso access point;
- stessa stanza;
- niente VPN;
- niente download in background;
- banda 5 GHz se stabile;
- congestion minima.

Caso community interessante: un utente MagicPad 2 dopo MagicOS 10 vedeva streaming 120→115 e crackle audio su Wi‑Fi 6; passando a Wi‑Fi 5 il problema spariva. [C5]

Non è prova che CODM vada meglio in Wi‑Fi 5. È una **procedura diagnostica** se dopo un update compaiono micro-hitch inspiegabili pur con temperature buone.

---

# 21. Tweak Developer Options da NON fare

## 21.1 Disable HW overlays

**Lascia OFF.**

Google spiega che gli hardware overlay permettono di visualizzare contenuti con meno processing; disabilitarli forza più compositing e controlli attraverso la GPU. [A12]

Per "meno calore" è l'opposto della direzione desiderata.

## 21.2 Force 4× MSAA

**OFF.**

Google: forza 4x multisample anti-aliasing nelle app OpenGL ES 2.0. [A12]

Più campioni = più bandwidth/processing. Non è un booster.

## 21.3 Force GPU rendering

I giochi nativi usano già GPU via OpenGL/Vulkan. Questa opzione riguarda principalmente rendering 2D di app legacy. Irrilevante.

## 21.4 Animation scale 0 / 0,5×

Può rendere MagicOS più "scattante" nei menu. Non cambia il render loop CODM.

## 21.5 Don't Keep Activities

NON usarlo. Crea churn e reload.

## 21.6 Background Process Limit

Non usarlo come default. Il cached freezer è un meccanismo molto più elegante. Ridurre brutalmente il numero di processi può aumentare cold start e lavoro di ricostruzione.

## 21.7 Fixed Performance Mode

Google documenta:

```bash
adb shell cmd power set-fixed-performance-mode-enabled true
```

ma è uno strumento per **benchmark riproducibili**, non una modalità "max power". Il punto operativo è device-specifico e può comunque scaldare. Non usarlo per le sessioni normali.

Se lo testi in laboratorio:

```bash
adb shell cmd power set-fixed-performance-mode-enabled false
```

subito dopo.

## 21.8 Disattivare thermal daemon / thermal service

No.

O richiede root, o non fa quello che pensi, o rimuove una protezione che esiste perché il silicio non apprezza essere cotto per vincere una ranked.

---

# 22. GFX Tool, config editor, APK modificati: fuori dal progetto

Activision vieta software non autorizzato che modifica:

- dati di gioco;
- texture;
- memoria;
- statistiche;
- input;
- client.

Può applicare sospensioni o ban. [ACT1][ACT2]

Quindi:

**NO**
- modified APK;
- texture hack;
- config injection nel data folder CODM;
- memory editor;
- spoofing hardware;
- GFX tool che altera file/app data;
- injector;
- input mapper non supportati.

Le modifiche ADB di **policy Android a livello di sistema** descritte in questo report non modificano i file del gioco e sono concettualmente diverse, ma Activision non ha pubblicato un "bollino di approvazione" per ciascun tweak ADB. Conservatorismo sensato: resta fuori dal package/data di CODM.

---

# 23. Protocollo di benchmark riproducibile

Il miglior tweak è inutile se il test è spazzatura.

## 23.1 Condizioni fisse

Per ogni run:

- stessa build MagicOS;
- stessa versione CODM;
- stesso resource pack;
- stesso renderer;
- stesso refresh;
- stessa luminosità;
- stessa rete;
- stessa temperatura ambiente, idealmente ±1 °C;
- batteria nella stessa finestra, per esempio 50-80%;
- tablet scollegato, salvo test bypass;
- cover rimossa;
- ventola identica ON/OFF secondo variante;
- 5 minuti di warm-up;
- almeno 20 minuti misurati.

## 23.2 Scenario

Meglio un workload ripetibile:

- Training Range;
- private match con bot;
- stessa mappa;
- stesso percorso/azioni, per quanto possibile.

BR pubblico è pessimo per isolare le variabili perché cambia tutto:

- numero giocatori;
- geometria;
- zona;
- rete;
- asset;
- combattimenti.

Fai BR solo nel test finale realistico.

## 23.3 Repliche

Minimo 3 run per configurazione.

Se la differenza fra A e B è 1 FPS ma la varianza run-to-run è 3 FPS, non hai trovato un tweak. Hai trovato rumore.

---

# 24. Matrice di test consigliata

Non testare 2^20 combinazioni. Fai screening progressivo.

## Fase 0 – baseline

**B0**
- High refresh;
- CODM Low;
- 120;
- effetti costosi OFF;
- Vulkan OFF oppure default;
- VRS OFF;
- Performance Mode OFF;
- nessun cooler;
- nessun downscale.

3 run.

## Fase 1 – renderer

**B1:** B0 + Vulkan ON  
**B2:** B0 + VRS ON  
**B3:** B0 + Vulkan + VRS

Scarta ciò che peggiora.

## Fase 2 – OS power

**B4:** migliore precedente + Performance Mode  
Confronta non solo primi 5 minuti ma ultimi 10.

## Fase 3 – resolution

**B5:** downscale 0,95  
**B6:** downscale 0,90  
**B7:** downscale 0,85 se serve

## Fase 4 – cooling

**B8:** migliore config + full-back fan

## Fase 5 – Game features

Test singoli:
- Super Resolution;
- Self Adaptive;
- Match Replay;
- resource pack standard.

## Fase 6 – charging

Se Bypass Charging esiste:
- scollegato;
- bypass;
- ricarica normale.

Aspettativa: ricarica normale sarà la peggiore termicamente.

---

# 25. Come capire il bottleneck

## Caso A: downscale migliora molto

Se 1.00 → 0.90:

- alza FPS;
- abbassa P99;
- abbassa temperatura;

eri almeno parzialmente **GPU-bound**.

## Caso B: downscale non alza FPS ma abbassa temperatura

Probabile:

- CPU-bound;
- frame-cap bound;
- scheduler-bound;

ma hai comunque migliorato l'efficienza.

## Caso C: Performance Mode aiuta subito ma peggiora dopo

Thermal overshoot.

La modalità spinge V/f più in alto, scalda prima e viene throttled.

## Caso D: 60 FPS duri, tablet freddo

Non è un problema di dissipazione.

Controlla:

- CODM Ultra 120;
- display refresh;
- Android 15+ high-frame request;
- Game Mode;
- HONOR app high-refresh policy;
- Battery Saver;
- HNAPS/iAware solo come ultima pista.

## Caso E: 120 FPS ma percezione di stutter

Controlla:

- `presentToPresent`;
- shader preload;
- match replay;
- asset streaming;
- rete;
- Vulkan/OpenGL;
- recording;
- update recente.

## Caso F: FPS buoni, hit registration orribile

È probabilmente rete/server, non GPU.

---

# 26. Configurazione "production" che considero più promettente

Questa è la configurazione da cui mi aspetterei il miglior rapporto prestazioni/watt **prima dei test sul dispositivo reale**.

### Display / MagicOS

```text
Refresh mode                  High
Brightness                    manuale, ~35-45% indoor
Auto brightness               OFF durante il test
Performance Mode              OFF inizialmente
Battery Saver                 OFF
Game Manager DND              ON
Game Manager image enhancer   OFF
Game Manager frame enhancer   OFF
Cover                         rimossa
Charging                      scollegato / Bypass se disponibile
```

### CODM

```text
Frame rate                    Ultra / 120
Graphics quality              Low
VRS                           ON da validare
Vulkan                        A/B, scegliere il vincitore
SSAO                          OFF
Real-time shadows             OFF
Bloom                         OFF
Depth of Field                OFF
Reflections / God Rays        OFF
Optical scope effects         OFF
Anti-aliasing                 OFF baseline
Ragdoll                       OFF se disponibile
Lobby Dynamic Frame Rate      OFF
Match Replay                  OFF baseline
Shader Preload                dopo update/cache wipe
Performance Self Adaptive     OFF baseline, poi A/B
Super Resolution              OFF baseline, poi A/B
```

### Android

```text
Cached apps freezer           default/ON
Background app restrictions   aggressive sulle app inutili
min/peak refresh ADB          NON necessario se 120 già stabile
Game Mode downscale           0.95 -> 0.90 se utile
```

### Fisico

```text
Ambiente                      20-24 °C se possibile
Retro                         completamente libero
Fan                           consigliato per sessioni lunghe
TEC                           solo dopo test/thermal mapping
```

---

# 27. Perché 0,90 + Low + 120 potrebbe essere lo sweet spot

Questo setup riduce contemporaneamente:

- pixel shading;
- post-processing;
- geometry/LOD;
- ombre;
- bandwidth;
- load GPU medio.

Il vantaggio non è soltanto "la GPU fa più FPS". A 120 FPS il target può essere già raggiunto: l'obiettivo diventa farlo a un punto DVFS più basso.

Se a 1.00 la GPU necessita, per esempio, di un livello di clock alto per completare entro 8,33 ms, e a 0.90 può completare a un livello inferiore, il risparmio può essere superiore al semplice 19% di pixel perché entra in gioco la riduzione di tensione.

È esattamente questo il concetto di **race-to-idle vs sustainable operating point**: non vuoi necessariamente il picco, vuoi il punto che consegna il frame entro la deadline consumando meno joule.

---

# 28. Perché "max Performance Mode sempre" è una strategia rozza

Nel vecchio lavoro Samsung/TiMi su CODM, la soluzione migliore non è stata tenere CPU/GPU al massimo. Hanno usato feedback termico e riduzione selettiva del workload, ottenendo nel loro caso:

- frame rate più stabile;
- media FPS superiore;
- temperatura media/massima inferiore di alcuni gradi. [S1]

Quel risultato era su un'altra piattaforma e una vecchia build. La lezione architetturale rimane solidissima:

> evitare il throttling è spesso più efficace che vincere il benchmark dei primi 90 secondi.

---

# 29. Registrazione schermo: appendice breve

Non è il focus, ma per l'obiettivo finale va tenuta a mente.

La registrazione moderna usa spesso un encoder hardware dedicato, quindi non equivale a "renderizzare due volte". Però aggiunge:

- Surface/composition;
- memoria/bandwidth;
- encoder;
- storage I/O;
- eventuale audio capture;
- possibile interazione con Vulkan/overlay.

Se vuoi conservare 120 mentre registri:

1. ottieni prima 120 stabili **senza recording**;
2. crea almeno 15-20% di headroom GPU/termico;
3. registra a 60 FPS, se non ti serve output video a 120;
4. usa bitrate ragionevole;
5. scrivi su storage interno veloce;
6. ripeti SurfaceFlinger test con recorder attivo;
7. se Vulkan peggiora con recording, prova OpenGL.

Una testimonianza CODM segnala un caso in cui screen recording alterava il rendering/stutter; è aneddotico, ma rende sensato l'A/B. [C13]

---

# 30. Checklist di troubleshooting rapida

## "Sono bloccato a 60"

1. CODM → 120/Ultra?
2. Battery Saver OFF?
3. Display High?
4. Show Refresh Rate mostra 60 o 120?
5. SurfaceFlinger averageFPS è 60 o 120?
6. riavvia CODM dopo cambio;
7. verifica app high-refresh policy HONOR;
8. controlla Game Mode;
9. se OS Android 16, considera policy Android 15+;
10. solo dopo: min/peak ADB e pista HNAPS/iAware.

## "Parto 120 e dopo 15 minuti scendo"

1. scollega charger;
2. togli cover;
3. luminosità giù;
4. full-back fan;
5. Performance Mode OFF A/B;
6. Low / shadows OFF;
7. VRS;
8. downscale 0,95/0,90;
9. thermalservice/Perfetto.

## "120 ma microstutter"

1. SurfaceFlinger P99;
2. shader preload;
3. Match Replay OFF;
4. Vulkan ↔ OpenGL;
5. interrompi download assets;
6. test Wi-Fi;
7. riavvio post-update;
8. Perfetto.

---

# 31. Cose che vale la pena costruire per portare il progetto al livello successivo

## 31.1 Telemetry logger non-root

Una piccola app Android potrebbe registrare ogni 10 s:

- timestamp;
- `getThermalHeadroom(0)`;
- current thermal status;
- battery temp;
- battery level;
- display mode;
- foreground package.

Output CSV.

Questo trasformerebbe "mi sembra più fresco" in dati.

## 31.2 Script benchmark ADB

Uno script PC può:

- salvare build;
- lanciare timestats;
- timestamp;
- dump thermal prima/dopo;
- dump battery;
- dump display;
- nominare automaticamente i file per variante.

## 31.3 Parser automatico

Il parser SurfaceFlinger può produrre:

```text
run
avg_fps
p90_ms
p95_ms
p99_ms
pct_gt_10ms
pct_gt_16ms
battery_delta
thermal_status_start/end
```

e un CSV finale.

## 31.4 Thermal map

Con termometro IR/camera termica:

- mappa retro a 5, 10, 20, 30 min;
- identifica hotspot reale;
- confronta fan / no fan;
- solo dopo scegli eventuale TEC.

---

# 32. Tier list delle modifiche

## S Tier: fare subito

- Low + 120 nativi;
- effetti pesanti OFF;
- shader preload;
- High refresh;
- niente charging;
- cover OFF;
- luminosità moderata;
- background sotto controllo;
- test serio SurfaceFlinger;
- ventola per sessioni lunghe.

## A Tier: test ad alto valore

- Vulkan A/B;
- VRS;
- Performance Mode A/B;
- Game Mode downscale 0,95/0,90;
- Bypass Charging se disponibile;
- cached-app freezer.

## B Tier: dipende dalla build

- Super Resolution;
- Self Adaptive;
- Standard resources;
- refresh min/peak via ADB;
- Wi-Fi 5 fallback;
- Hail per app problematiche.

## C/D Tier: solo se hai diagnosticato il problema esatto

- HNAPS/iAware freeze;
- service-level refresh hacks specifici MagicOS;
- tweak OEM non documentati.

## F Tier: evitare

- Force 4x MSAA;
- Disable HW overlays;
- "Force GPU rendering";
- Don't Keep Activities;
- background limit aggressivo;
- RAM cleaner continui;
- fixed performance mode come uso quotidiano;
- thermal bypass;
- APK/GFX/config mod del gioco.

---

# 33. Piano operativo concreto in 12 mosse

1. Aggiorna CODM e completa i resource download che vuoi usare.
2. Esegui Shader Preload.
3. Imposta High refresh e verifica 120 Hz.
4. Imposta CODM Low + 120 + effetti pesanti OFF.
5. Togli cover, scollega charger, luminosità manuale.
6. Registra tre baseline SurfaceFlinger da ≥20 min.
7. Testa Vulkan.
8. Testa VRS.
9. Testa Performance Mode ON vs OFF.
10. Testa downscale 0,95 e 0,90.
11. Aggiungi full-back fan e rifai la migliore variante.
12. Solo se rimane un cap 60/90 non termico, indaga policy refresh HONOR/HNAPS/iAware.

---

# 34. Fonti e riferimenti

## Fonti primarie / ufficiali

**[H1] HONOR MagicPad 2 – specifiche e caratteristiche ufficiali**  
https://www.honor.com/it/tablets/honor-magicpad-2/

**[H2] HONOR – Phone/tablet heats up when playing games**  
https://www.honor.com/uk/support/content/en-us00409878/

**[H3] HONOR – Performance mode vs Battery Saving mode**  
https://www.honor.com/za/support/content/en-us15874908/

**[H4] HONOR – My phone/tablet charges slowly when in use**  
https://www.honor.com/global/support/content/en-us00409955/

**[H5] HONOR – Phone/tablet charges slowly when it overheats or when screen is on**  
https://www.honor.com/global/support/content/en-us00409974/

**[H6] HONOR – gestione app in background / App Launch**  
https://www.honor.com/it/support/content/it-it00428704/

**[H7] HONOR – Bypass Charging: Reduce Phone Heat While Gaming & Streaming**  
https://www.honor.com/mea/support/content/en-us15902340/

**[Q1] Qualcomm – Snapdragon 8s Gen 3 Mobile Platform**  
https://www.qualcomm.com/smartphones/products/8-series/snapdragon-8s-gen-3-mobile-platform

**[A1] Android Developers – Frame Rate, misurazione SurfaceFlinger**  
https://developer.android.com/games/optimize/framerate

**[A2] Android Developers – Slow Sessions / SurfaceFlinger timestats**  
https://developer.android.com/topic/performance/vitals/slow-session

**[A3] Android Developers – Optimize refresh rates**  
https://developer.android.com/games/optimize/display-refresh-rate-change

**[A4] Android Developers – Game Mode interventions / backbuffer resize**  
https://developer.android.com/games/optimize/adpf/gamemode/gamemode-interventions

**[A5] AOSP – Cached apps freezer**  
https://source.android.com/docs/core/perf/cached-apps-freezer

**[A6] Android Developers – Thermal API / Thermal Headroom**  
https://developer.android.com/games/optimize/adpf/thermal

**[A7] Android Developers – Perfetto**  
https://developer.android.com/tools/perfetto

**[A8] Perfetto – Power data sources / On-Device Power Rails**  
https://perfetto.dev/docs/data-sources/battery-counters

**[A9] AOSP – ThermalManagerService source/dump**  
https://android.googlesource.com/platform/frameworks/base/+/main/services/core/java/com/android/server/power/ThermalManagerService.java

**[A10] AOSP Android 16 – Settings.System refresh rate keys**  
https://android.googlesource.com/platform/frameworks/base/+/refs/heads/android16-release/core/java/android/provider/Settings.java

**[A11] Perfetto – CPU frequency and idle states**  
https://perfetto.dev/docs/data-sources/cpu-freq

**[A12] Android Developers – Developer Options: Force 4x MSAA / Disable HW overlays**  
https://developer.android.com/studio/debug/dev-options

**[ACT1] Activision – COD Mobile Security & Enforcement Policy**  
https://support.activision.com/cod-mobile/articles/call-of-duty-mobile-security-enforcement-policy

**[ACT2] Activision – Call of Duty Security and Enforcement Policy, 2026**  
https://support.activision.com/it/articles/call-of-duty-security-and-enforcement-policy

## Benchmark / documentazione tecnica esterna

**[N1] Notebookcheck – Honor MagicPad 2 review, temperature e stress test**  
https://www.notebookcheck.net/Honor-MagicPad-2-Tablet-Review-12-3-inch-144-Hz-OLED-price-cutter.896050.0.html

**[S1] Samsung Developer – Adaptive Performance in Call of Duty Mobile**  
https://developer.samsung.com/galaxy-gamedev/gamedev-blog/cod.html

## Community, da usare come piste da verificare

**[C1] Reddit r/Honor – MagicPad 2 120 Hz vs 144 Hz, incluso dump SurfaceFlinger**  
https://www.reddit.com/r/Honor/comments/1ja4crh/my_magicpad_2_is_120_hz_not_144_hz/

**[C2] Reddit r/Honor – Dynamic refresh e app a 60 Hz su MagicPad 2**  
https://www.reddit.com/r/Honor/comments/1gvpp4i/

**[C3] Reddit r/Honor – MagicOS 10 / Android 16 su MagicPad 2 globale**  
https://www.reddit.com/r/Honor/comments/1qc9rd0/magicos_10_on_the_magicpad_2_is_incredible/

**[C4] Reddit r/Honor – update MagicPad 2 con Bypass Charging, giugno 2026**  
https://www.reddit.com/r/Honor/comments/1tw18mu/flagship_experience_not_at_all/

**[C5] Reddit r/MoonlightStreaming – MagicPad 2 MagicOS 10, Wi‑Fi 6 → Wi‑Fi 5 workaround**  
https://www.reddit.com/r/MoonlightStreaming/comments/1tc7g5f/magicpad_2_and_magicos_10/

**[C6] Reddit r/CallOfDutyMobile – spiegazione impostazioni Vulkan/VRS/Super Resolution/Self Adaptive, marzo 2026**  
https://www.reddit.com/r/CallOfDutyMobile/comments/1ryuq13/got_a_new_device_what_are_these_settings_for/

**[C7] Reddit r/CallOfDutyMobile – Shader Preload, giugno 2026**  
https://www.reddit.com/r/CallOfDutyMobile/comments/1tyophn/shader_preload/

**[C8] Reddit r/CallOfDutyMobile – post-update stutter, Shader Preload / Match Replay, aprile 2026**  
https://www.reddit.com/r/CallOfDutyMobile/comments/1sqqvxy/anybody_having_problems_with_the_game_lagging_and/

**[C10] Hail – Shizuku app freeze/disable behavior**  
https://github.com/aistra0528/Hail/blob/master/README_EN.md

**[C11] HONOR Club – policy refresh rate e suggerimento community HNAPS**  
https://club-api.c.hihonor.com/cn/thread-30220711-1-1.html

**[C12] Reddit r/Honor – force high refresh via iAware/Shizuku**  
https://www.reddit.com/r/Honor/comments/1kqy6mh/force_120hz_in_all_apps_for_honor_devices/

**[C13] Reddit r/CallOfDutyMobile – esempio di stutter/recording interaction**  
https://www.reddit.com/r/CallOfDutyMobile/comments/1kqyg9p

---

# 35. Conclusione tecnica

Il MagicPad 2 non ha bisogno di essere "sbloccato" con qualche rituale da Developer Options. Ha bisogno di essere portato nel **punto operativo sostenibile** corretto.

L'ordine delle leve è:

\[
\text{riduci workload inutile}
\rightarrow
\text{misura i frame reali}
\rightarrow
\text{riduci potenza per frame}
\rightarrow
\text{aumenta dissipazione}
\rightarrow
\text{solo dopo forza policy}
\]

Il candidato più interessante emerso dalla ricerca è il **backbuffer downscaling Game Mode 0,95/0,90**, perché può ridurre direttamente il costo GPU senza root e senza toccare i dati del gioco. Il secondo è un profilo termico fisico intelligente: niente charging, luminosità controllata, retro esposto e airflow. Il terzo è evitare che MagicOS o app in background sprechino CPU/power, usando i meccanismi nativi e il cached-app freezer invece di "game booster" dubbi.

Il passaggio che trasforma tutto questo da raccolta di tweak a vera ottimizzazione è però **SurfaceFlinger + test A/B ripetibili**. Quando esistono dati di frame-time, termica e batteria su quel MagicPad 2, si può smettere di discutere di cosa "dovrebbe" funzionare e costruire il profilo ottimo per quella specifica build di MagicOS e quella specifica season di CODM.

---

## Nota di manutenzione per l'agente successivo

Questo documento è deliberatamente costruito come base offline. Prima di applicare tweak OEM-specifici in una futura build:

1. verificare data/build MagicOS;
2. verificare versione CODM;
3. ricontrollare documentazione Android Game Mode;
4. ricontrollare che package CODM sia ancora `com.activision.callofduty.shooter`;
5. rifare baseline;
6. non importare tweak Xiaomi/Samsung/OnePlus su HONOR senza prova;
7. preservare sempre i valori originali prima di `settings put` o `device_config put`.

Le sezioni marcate community/D sono **ipotesi sperimentali**, non istruzioni da eseguire in massa.
