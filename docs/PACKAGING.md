# Building download-and-run releases

End users should follow [Start here](START_HERE.md). Release archives contain the
prebuilt KeepHz engine and our launchers, with no third-party runtime binaries.
Downloads are local to `runtime/`; no launcher changes system installations or
requires elevation. On Linux, Python 3.10+ must already be installed; FFmpeg is
optional for OBS and downloaded into `runtime/` when missing for preview,
recording and the browser screen view.
The downloadable Android tools are for x86-64 Linux. Other architectures need
their distribution's `adb`. Windows uses the official amd64 Python embeddable ZIP
and requires 64-bit Windows 10/11.

## Pinned runtime downloads

`packaging/runtime-manifest.json` is the single source for runtime versions, URLs,
SHA-256 checksums and license links. Its entries are pinned: all five hashes are
populated (Windows portable Python, Windows platform-tools, Windows FFmpeg,
Linux platform-tools and Linux FFmpeg). The release workflow verifies the manifest with the
offline format check and refuses to build if any entry has no valid SHA-256:

```sh
python3 packaging/update-runtime-manifest.py --check   # local format check, no network
```

The check validates that every entry has an HTTPS URL and a 64-character hex
SHA-256; it needs no network and downloads nothing. To refresh the pins from the
distributor, run the updater on a maintainer machine with network access:

```sh
python3 packaging/update-runtime-manifest.py
```

The updater checks each URL with HEAD, downloads every archive, checks ZIP or
tar.xz integrity and records its SHA-256. Compare with vendor-published checksums where
available, review the versions and terms, and commit the resulting manifest.
An existing hash that changes is rejected, rather than silently overwritten.
To deliberately upgrade a runtime, review its release, change the version and
URL and clear that entry's hash, then rerun the tool and review the diff.
This command establishes a pin from the distributor over HTTPS; it is not an
independent signature verification. Runtime downloads are only extracted after
matching a valid SHA-256. Missing hashes stop setup and block release CI.

Platform-tools are downloaded from Google's versioned Android repository URLs;
review the [Android SDK terms](https://developer.android.com/studio/terms).
FFmpeg is downloaded from Gyan's versioned essentials build on Windows and from
BtbN's pinned FFmpeg-Builds release on Linux, both distributors linked by
[ffmpeg.org](https://ffmpeg.org/download.html). Retain the licenses in each
downloaded archive. Python comes directly from python.org. Nothing downloaded
by the bootstrap is committed or included in our release archives.

## Assemble and inspect

With a built `tools/keephz.jar` whose checksum matches the reviewed reference:

```sh
bash packaging/make-dist.sh v1.0.0
(cd dist/release && sha256sum --check SHA256SUMS)
tar -tzf dist/release/KeepHz-v1.0.0-linux.tar.gz
python3 -m zipfile -l dist/release/KeepHz-v1.0.0-windows.zip
```

The assembler uses an explicit file allowlist. It excludes device reports,
recordings, local runtime downloads, research, tests and Java source. Both
archives include the engine and its reference checksum, checked during assembly
and at launcher startup. The tag workflow preserves the reproducible engine
build/hash gate, validates the runtime manifest, assembles both archives and
publishes them with standalone engine assets and `SHA256SUMS`.

Windows uses PowerShell 5.1, TLS 1.2 and an execution-policy override scoped to
the launcher process. The embeddable Python's `python*._pth` explicitly includes
the application root: this interpreter otherwise ignores the current directory
and `PYTHONPATH` for imports ([Python documentation](https://docs.python.org/3.12/using/windows.html#finding-modules)).
Both launchers run `python -m tools.keephz_ui` from that root; the dashboard
opens the browser once its local HTTP server is listening.

Close the engine and dashboard before using `--repair`, or deleting `runtime/`.
This removes only downloaded runtime files, leaving recordings and reports in
place. Updating the application itself means downloading and extracting a new
release into a new folder.
