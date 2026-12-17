# Compilare KeepHz

Servono Bash, Python 3, JDK 21 (`java` e `javac` nel `PATH`) e Android SDK con
**platform android-35** e **build-tools 35.0.0**. Non serve Gradle:

```bash
export ANDROID_HOME="$HOME/Android/Sdk" # adattare al proprio SDK
sdkmanager 'platforms;android-35' 'build-tools;35.0.0'
export ANDROID_JAR="$ANDROID_HOME/platforms/android-35/android.jar"
export D8_BIN="$ANDROID_HOME/build-tools/35.0.0/d8"
./scripts/build.sh
(cd tools && sha256sum --check keephz.jar.sha256)
```

Lo script compila i sorgenti con `javac`, converte le classi con `d8` e crea
`tools/keephz.jar`, contenente il DEX e un manifest fisso. Ordine, timestamp
e compressione delle entry sono deterministici. Nella copia pubblica il jar
non è versionato in Git perché è un artefatto ricostruibile: si distribuisce
tramite gli artifact della CI e gli allegati delle release `v*`. Per gli asset
scaricati nella stessa cartella basta `sha256sum --check keephz.jar.sha256`.

Il riferimento attuale è stato ottenuto con **OpenJDK 21.0.2**, android-35 e
build-tools 35.0.0: `tools/keephz.jar` 44417 byte, `sha256 4920a3487f3d50330bd9be28b2c02bdc587797255c8619a51ce2544f82a4a603`.
CI e release usano **Temurin 21**: una diversa distribuzione o patch del JDK
può cambiare il bytecode e quindi il DEX, anche a sorgenti invariati. Il
confronto è intenzionalmente severo: una differenza blocca build e release.

Per aggiornare il riferimento dopo una modifica intenzionale ai sorgenti o
alla toolchain, controllare il diff e le versioni effettive (`java -version`,
`javac -version` e i pacchetti SDK), eseguire i test del muxer e ricompilare
due volte con la stessa toolchain verificando che gli hash coincidano.
Se il cambiamento è atteso, aggiornare e revisionare insieme sorgenti,
riferimento e documentazione della toolchain:

```bash
./tests/mux/run.sh
./scripts/build.sh
(cd tools && sha256sum keephz.jar > keephz.jar.sha256)
```

Non aggiornare automaticamente il riferimento per far passare una CI rossa.
Per i contratti JVM basta il JDK; la CI controlla anche Python 3.12 (compilazione
e `pytest` se `tests/python` esiste) e ShellCheck con severità `warning`.
