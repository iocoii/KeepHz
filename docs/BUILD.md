# Build KeepHz

You need Linux, Python 3, JDK 21 and the Android SDK with `platforms;android-35` and `build-tools;35.0.0`. No Gradle.

```bash
export ANDROID_HOME="$HOME/Android/Sdk"
sdkmanager 'platforms;android-35' 'build-tools;35.0.0'
```

## Android app

```bash
./android-recorder/build.sh             # add --install to put it on the connected device
```

## PC engine

```bash
./scripts/build.sh                      # makes tools/keephz.jar
(cd tools && sha256sum --check keephz.jar.sha256)
```

The jar is not in Git. The build is reproducible with Temurin 21, and CI fails if the checksum does not match. After a change to `src/` on purpose, update `tools/keephz.jar.sha256` in the same commit.

## Tests

```bash
./tests/mux/run.sh                      # stream format, no device needed
python3 -m pytest -q tests/python
```

## Release archives

```bash
bash packaging/make-dist.sh v1.2.0      # into dist/release/
```

The archives contain only the files listed in `packaging/make_dist.py`. adb, FFmpeg and Python for Windows are downloaded at first launch from the addresses in `packaging/runtime-manifest.json`, and used only if their SHA-256 matches. To change a version, edit its URL, clear its hash and run `python3 packaging/update-runtime-manifest.py`.
