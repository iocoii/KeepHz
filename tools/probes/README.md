# Probe diagnostiche (non fanno parte del jar di produzione)

Questi sorgenti non vengono compilati da `scripts/build.sh`: servono a
riprodurre le misure citate in `notes/investigation.md` e `results/test-matrix.md`.

## NoMicProbe — controllo negativo "nessun microfono"
Registra il loopback `AudioPolicy` per più UID in sequenza e stampa la frazione
di campioni non-nulli. Un UID silente che restituisce `0,0000` su ~500 KB prova
che il percorso non include il microfono (un input ambientale non può essere
zero assoluto), mentre l'UID di COD attivo restituisce ~0,93.

Compilazione ed esecuzione:

```bash
ANDROID_JAR=$(ls "$HOME"/Android/Sdk/platforms/android-*/android.jar | tail -1)
D8="$HOME/Android/Sdk/build-tools/35.0.0/d8"
rm -rf /tmp/probe && mkdir -p /tmp/probe/classes
javac -cp "$ANDROID_JAR" -d /tmp/probe/classes \
    tools/probes/NoMicProbe.java src/com/honor/bypass/ShellContext.java \
    src/com/honor/bypass/PlaybackAudioCapture.java
"$D8" --lib "$ANDROID_JAR" $(find /tmp/probe/classes -name '*.class') --output /tmp/probe
(cd /tmp/probe && jar cf /tmp/nomic.jar classes.dex)
adb push /tmp/nomic.jar /data/local/tmp/nomic.jar
# fermai l'engine prima di eseguire il probe (un solo loopback alla volta)
adb shell 'CLASSPATH=/data/local/tmp/nomic.jar app_process /data/local/tmp \
    com.honor.bypass.NoMicProbe 10217 10242 1000'
```

Output atteso (27/08, COD in modalità addestramento):

```
uid=10217 blocks=122 bytes=499712 nonzero=0,9277  pts_span=2581,3ms
uid=10242 blocks=121 bytes=495616 nonzero=0,0000  pts_span=2560,0ms
uid=1000  blocks=122 bytes=499712 nonzero=0,0000  pts_span=2581,3ms
```

Stampa anche `android.media.property.OUTPUT_FRAMES_PER_BUFFER` (=192) e
`OUTPUT_LATENCY` (non esposto su MagicOS 10): per questo il ritardo A/V non
viene compensato con una proprietà di sistema ma misurato con
`tools/avsync_probe.py`.
