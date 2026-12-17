# KeepHz — Technical Blueprint for the Repository

> Status: architectural specification and engineering plan.  
> Audience: maintainers, coding agents, reviewers and contributors.  
> Purpose: turn the current prototype into a clean, reproducible, testable public GitHub project without losing the technical lessons already learned.

---

## 0. Executive summary

**KeepHz** is a low-latency Android gameplay-capture project. The current reference prototype captures the Android display while preserving high-refresh-rate gameplay on the device, captures synchronized internal playback audio, encodes on-device, multiplexes audio and video into a single stream, and exposes that stream to a host computer over USB/ADB or LAN/Wi-Fi.

The project was built quickly under live-streaming pressure. The next phase must therefore be a controlled productization/refactor, not another sequence of patches.

The public promise should stay conservative and testable:

> **Low-latency Android gameplay capture with synchronized internal audio over USB or LAN, preserving high-refresh-rate gameplay on the device, without requiring root where the supported device path allows it.**

The core architectural rule is:

**Android capture core → transport → host → consumer**

USB, Wi-Fi, Linux, Windows, ffplay, OBS and TikTok LIVE Studio are not separate versions of KeepHz. They are combinations of different layers around one capture core.

---

# 1. Product goals

## 1.1 Primary goals

KeepHz should provide:

- a reliable Android capture core;
- high-refresh-rate gameplay on the device while capturing at a configurable FPS;
- internal playback-audio capture;
- a single synchronized A/V stream;
- USB transport using ADB port forwarding;
- wireless/LAN transport;
- Linux host support;
- Windows host support;
- direct probing/playback through FFmpeg tools;
- OBS integration on Linux and Windows;
- TikTok LIVE Studio documentation after a real end-to-end test;
- diagnostics and reproducible tests;
- device capability detection;
- release packages suitable for users who do not want to debug shell commands.

## 1.2 Secondary goals

Later improvements may include:

- automatic device discovery;
- automatic encoder selection;
- HEVC preferred with AVC fallback where sensible;
- configurable resolution/FPS/bitrate/audio gain;
- reconnect and late-join robustness;
- structured logs and support bundles;
- multiple consumers if reliability allows it;
- CI and release automation;
- support beyond the initial HONOR/MagicOS devices.

## 1.3 Explicit non-goals for the initial public release

Do not mix the following into the core project yet:

- bypassing in-game FPS limits;
- forcing a game to render at unsupported FPS;
- modifying game files;
- anti-cheat bypasses;
- root-only gameplay tweaks;
- full remote-desktop functionality;
- Internet-facing streaming server;
- cloud relay infrastructure;
- microphone routing back into the game;
- claiming that the name “KeepHz” means the encoded stream is currently 120 FPS.

The game frame-rate-lock experiment should stay a separate research track.

---

# 2. Terminology and conceptual model

## 2.1 120 Hz is not 120 FPS capture

The current reference device can run the panel at 120 Hz while KeepHz captures around 60 FPS.

These are different:

- **Panel refresh rate** — physical screen refresh.
- **Game render rate** — rate at which the game produces new frames.
- **Capture rate** — rate at which KeepHz submits frames to the encoder.
- **Encoded frame rate** — cadence inside the output bitstream.
- **Host presentation rate** — how the host player or streaming app presents frames.

The README must state this clearly.

## 2.2 Layer model

### Layer A — Android capture core

Responsible for:

- surface/display capture;
- frame-rate limiting before encode;
- video encoding;
- internal playback-audio capture;
- audio encoding;
- timestamps;
- MPEG-TS muxing;
- stream lifecycle;
- client bootstrap/late-join behavior.

### Layer B — Transport

Responsible only for exposing the same logical stream:

- USB/ADB forwarding;
- LAN/Wi-Fi TCP;
- future transports only if justified.

### Layer C — Host orchestration

Two first-class targets:

- Linux;
- Windows.

Responsibilities:

- prerequisites;
- ADB/device selection;
- start/stop/status;
- connectivity checks;
- stream readiness checks;
- launching consumers;
- diagnostics.

### Layer D — Consumers/integrations

Examples:

- `ffprobe`;
- `ffmpeg`;
- `ffplay`;
- OBS;
- TikTok LIVE Studio.

The Android core must not depend on OBS or TikTok.

---

# 3. Current reference implementation: known facts

This section describes the prototype state that must be verified against the repository before refactoring.

## 3.1 Reference Android environment

Current primary reference:

- HONOR MagicPad-class tablet;
- MagicOS / Android 16 environment;
- display target: 120 Hz;
- current capture profile: approximately 1920×1200 at 60 FPS.

Exact model/build identifiers should be detected and reported rather than hardcoded.

## 3.2 Video path

The working prototype has used Android `MediaCodec` with a Qualcomm C2 HEVC encoder.

Important lessons already learned empirically:

- frame limiting should happen **before** the encoder;
- the working path uses a `GraphicBufferSource`/encoder-side max-FPS mechanism;
- post-encoder frame dropping can destroy inter-frame reference chains;
- B-frames are disabled in the reference path;
- periodic IDR insertion every second caused visible micro-stutters;
- cyclic intra-refresh was introduced to avoid those periodic IDR stutters;
- VPS/SPS/PPS handling matters for decoder bootstrap;
- late-join robustness must not be “solved” by reintroducing periodic one-second IDRs.

These invariants should be documented and protected by tests/comments.

## 3.3 Audio path

The prototype captures internal playback audio rather than the device microphone.

Current design lineage uses Android audio-policy behavior similar to what was studied in scrcpy:

- `AudioPolicy`;
- `AudioMix`;
- `ROUTE_FLAG_LOOP_BACK_RENDER`;
- filtering to the target application UID;
- AAC encode;
- timestamps aligned with video in the same mux.

A useful validation was already performed:

- target game UID → non-zero playback audio;
- unrelated UID → absolute zero;
- this strongly supported that the capture path was playback audio and not accidental microphone capture.

A gain around `+12 dB` has been used because the capture tap behaves post-volume in the current environment. This must become configuration, not a universal constant.

Public support must not assume identical audio-capture behavior across every Android vendor.

## 3.4 Unified transport stream

Current canonical endpoint:

- MPEG-TS;
- TCP;
- port `12347`;
- HEVC video + AAC audio.

Historical development ports:

- `12345` — older video-only path;
- `12346` — obsolete separate-audio path.

The public project should make the port configurable and retire historical paths from normal user flows.

## 3.5 Synchronization

Audio and video intentionally share one mux/timestamp basis.

Previously observed direct-stream tests showed approximately:

- 60 FPS class video;
- around 9 Mbps class throughput;
- no meaningful TS continuity errors in a 30-second LAN test;
- A/V offset near zero;
- no meaningful short-run A/V drift.

These are reference observations, not release guarantees. Reproduce them before publishing performance claims.

---

# 4. USB transport design

USB should become the **boringly reliable** default mode.

## 4.1 Required user experience

Ideal flow:

1. Connect Android device by USB.
2. Accept ADB authorization if needed.
3. Run one launcher or command.
4. KeepHz:
   - detects the device;
   - verifies authorization;
   - starts the Android-side core;
   - waits for the remote stream listener;
   - creates the ADB forward;
   - verifies the forwarded socket;
   - probes the media;
   - launches the requested consumer.
5. If anything fails, the user gets a precise diagnosis.

The launcher must never blindly open ffplay against a dead socket and leave the user with only `connection refused`.

## 4.2 USB lifecycle requirements

Validate in this order:

- ADB exists;
- target device is selected;
- device state is `device`, not `unauthorized`/`offline`;
- Android core starts or is already healthy;
- remote TCP listener exists;
- ADB forward is installed;
- local forwarded socket becomes reachable;
- `ffprobe` sees expected video/audio streams;
- only then launch an interactive player/integration.

## 4.3 Conceptual command parity

Final CLI syntax is not fixed, but Linux and Windows should expose equivalent operations such as:

- `keephz usb start`
- `keephz usb stop`
- `keephz usb status`
- `keephz usb play`
- `keephz usb probe`
- `keephz doctor`

---

# 5. Wireless/LAN transport design

Wireless must use the same capture core and mux as USB.

## 5.1 What has already been demonstrated

Direct access to the Android mux over LAN has worked.

A host could connect to an endpoint equivalent to:

`tcp://<device-ip>:12347`

`ffprobe` recognized:

- HEVC video;
- approximately 1920×1200;
- AAC audio.

Therefore the basic LAN transport is not the core unsolved problem.

## 5.2 Important current issue: late join

Low-probe decoder tests produced errors such as:

- missing reference POC;
- RPS construction failure;
- first slice missing;
- invalid/undecodable inter-frame NALs.

The strongest current diagnosis is:

- `request-sync` does work;
- an actual HEVC IDR can be emitted after a sync request;
- codec configuration can be available;
- but a newly attached client may receive P-frames from the current GOP before the requested IDR arrives;
- those P-frames reference pictures the new decoder never received.

The intended architecture is therefore a **per-client gate**:

1. New client attaches in gated state.
2. Request a sync frame.
3. Do not send old-GOP video to that client.
4. Wait for the AU containing the requested IDR.
5. Send required codec configuration in valid order.
6. Open video from that random-access point.
7. Define how audio is gated/aligned so audio does not run far ahead of the first decodable video.
8. Existing clients continue uninterrupted.

Do **not** solve this by sending periodic IDRs every second.

## 5.3 Cached-IDR/replay idea

Caching/replaying the latest IDR may help when the scene is static, but must be validated carefully:

- timestamps;
- PES boundaries;
- continuity counters;
- parameter-set ordering;
- decoder timeline;
- whether the cached picture is still a valid bootstrap point.

Do not stack gating, replay, synthetic config and continuity fixes in one opaque patch.

## 5.4 Experimental relay

A custom multi-consumer relay was developed during debugging and hit problems including:

- late-join MPEG-TS/HEVC corruption;
- PES packet-size mismatch;
- continuity-counter complexity;
- parameter-set injection complexity;
- queue/state bugs.

Treat that relay as WIP/archived until the direct single-client path is stable.

A first public release does not need multi-consumer support.

## 5.5 Cableless lifecycle

Media transport over Wi-Fi has worked, but at one point the Android `app_process` engine died after USB/ADB was disconnected.

These are separate claims:

- wireless media transport: demonstrated;
- engine lifecycle independent of USB/ADB session: still needs a robust test/solution.

A true wireless acceptance test must include physical cable removal and later host reconnect.

---

# 6. Windows host support

Windows must become a first-class platform rather than a set of emergency scripts.

## 6.1 Development target

The project has been exercised on a relatively weak Windows 11 laptop with roughly:

- 11th Gen Intel Core i3 class CPU;
- 8 GB RAM;
- Intel UHD integrated graphics.

This is useful: host tooling should remain lightweight.

FFmpeg tools and Android Platform Tools have been installed and used during development.

## 6.2 Script architecture

Recommended target:

- PowerShell contains Windows orchestration logic;
- `.bat` files are optional thin launchers;
- shared configuration lives in one place;
- scripts are encoding-safe;
- CI parses/checks PowerShell.

A real development bug already occurred because Windows PowerShell 5.1 interpreted BOM-less UTF-8 text as ANSI and non-ASCII punctuation broke parsing. Avoid hidden encoding assumptions.

## 6.3 Interactive desktop vs SSH session

Important Windows trap:

- GUI processes started over SSH can run in a different session from the interactive desktop;
- ffplay can therefore be “running” but invisible to the user;
- remote DXVA/D3D failures can also be session-context artifacts;
- headless ffmpeg/ffprobe tests over SSH are valid;
- visible GUI/hardware-decode acceptance must run in the actual interactive desktop session.

Do not diagnose renderer failure from Session 0 behavior alone.

## 6.4 Hardware decode

Hardware-decode support on Windows is not conclusively settled.

Therefore:

- test interactive hardware decode separately;
- provide software fallback;
- expose the selected decode path in logs/status;
- do not hardcode that DXVA/D3D “does not work” based on remote-session failures.

## 6.5 Windows UX target

A release user should eventually be able to:

- download a release;
- run `doctor`/setup;
- choose USB or Wi-Fi;
- select a device if needed;
- start/stop without editing scripts;
- follow tested OBS/TikTok instructions.

---

# 7. Linux host support

Linux is the historical known-good USB baseline and should remain the reference diagnostic environment while Windows reaches parity.

Requirements:

- prerequisite detection;
- ADB device selection;
- build/deploy/start core;
- USB forward;
- direct LAN mode;
- ffprobe/ffplay integration;
- OBS documentation;
- status/doctor commands;
- graceful shutdown;
- logs.

Do not allow Windows refactoring to regress the Linux baseline.

---

# 8. Consumer and integration strategy

## 8.1 FFmpeg tools

`ffprobe`, `ffmpeg` and `ffplay` are reference engineering consumers.

Use them for:

- stream validation;
- codec/resolution checks;
- FPS/bitrate measurements;
- decode-error detection;
- A/V analysis;
- headless diagnostics;
- preview.

## 8.2 OBS

OBS is an integration, not part of the core.

Proposed docs:

- `docs/obs-linux.md`
- `docs/obs-windows.md`

The exact ingestion method should be chosen after testing for latency, stability and simplicity. Do not lock the project prematurely to one OBS source type.

Document:

- source type;
- URL/path;
- buffering;
- audio routing;
- latency expectations;
- reconnect behavior;
- troubleshooting;
- exact platform/version tested.

## 8.3 TikTok LIVE Studio

TikTok support should be documented only after a real end-to-end test.

Current development facts:

- a visible KeepHz/ffplay window can be captured through TikTok LIVE Studio window capture;
- AudioRelay can expose a phone microphone as a Windows virtual microphone;
- KeepHz game video + internal game audio share one stream/timestamp domain;
- the voice microphone is a separate latency domain.

Critical rule:

**Do not delay the microphone by a guessed startup/probe delay.**

A previously observed ~7-second wait before video appeared was probably dominated by probe/bootstrap behavior, not necessarily steady-state latency.

Correct workflow:

1. stabilize video + internal audio;
2. measure steady-state end-to-end KeepHz latency;
3. measure AudioRelay voice latency;
4. add only the measured differential delay if needed;
5. verify real event alignment.

Proposed doc:

- `docs/tiktok-live-studio.md`

Use tested screenshots/steps, not guessed UI labels.

---

# 9. Configuration model

Values that should not remain scattered through source code:

- application package;
- resolved UID;
- width;
- height;
- capture FPS;
- video bitrate;
- codec preference;
- encoder selection;
- audio sample rate;
- channels;
- audio bitrate;
- audio gain;
- TCP port;
- device address;
- local USB forward port;
- log level;
- consumer;
- probe/latency settings.

## 9.1 Package, not hardcoded UID

Public UX should accept an application package and resolve its UID automatically.

UIDs vary across devices/installations. A hardcoded COD UID must not survive as public architecture.

## 9.2 Configuration precedence

Recommended later precedence:

1. CLI args;
2. user/project config file;
3. detected capabilities;
4. safe defaults.

Exact file format can be chosen after the repository inventory.

---

# 10. Encoder portability

The prototype is currently tied to a Qualcomm/C2 HEVC path.

Public support should evolve toward capability-driven selection.

## 10.1 Capability discovery

Use `MediaCodecList` or equivalent runtime discovery for:

- hardware HEVC encoders;
- hardware AVC encoders;
- dimensions;
- frame rates;
- profiles;
- bitrate modes;
- vendor-specific controls.

## 10.2 Tentative selection policy

1. Prefer verified hardware HEVC.
2. Select a compatible hardware encoder.
3. If HEVC is unavailable/broken, consider AVC fallback.
4. Avoid software encoding for high-resolution real-time use unless explicitly requested.
5. Log the exact selected codec/encoder.

## 10.3 Vendor-specific behavior

Keep vendor-specific optimizations isolated behind capability/adaptor layers.

Do not spread Qualcomm assumptions through generic code.

---

# 11. Compatibility checker / `doctor`

A first-class diagnostic command is strongly recommended.

Possible output:

- Android version;
- device vendor/model/build;
- display refresh modes;
- current refresh rate;
- encoder list;
- selected encoder;
- HEVC support;
- AVC support;
- requested resolution/FPS support;
- playback-audio capture availability;
- target package presence;
- resolved UID;
- ADB authorization;
- core process status;
- remote port status;
- USB forward status;
- Wi-Fi reachability;
- FFmpeg presence;
- OBS presence if integration is being checked.

Statuses should distinguish:

- `SUPPORTED`
- `PARTIAL`
- `UNSUPPORTED`
- `UNKNOWN / NOT TESTED`

A diagnostic bundle suitable for GitHub issues would be valuable.

---

# 12. Testing strategy

## 12.1 Test levels

### Smoke test — ~30 seconds

Check:

- stream opens;
- expected codec/resolution;
- audio present;
- approximate FPS;
- no obvious decoder corruption;
- no immediate A/V desync.

### Short stability test — 10 minutes

Check:

- reconnect;
- FPS;
- decoder errors;
- audio continuity;
- memory/process health;
- latency changes.

### Medium soak — 30 minutes

### Release soak — 60 minutes or longer

## 12.2 Metrics

Record:

- encoded FPS;
- decoded FPS;
- bitrate;
- TS continuity errors;
- decode errors;
- dropped frames;
- A/V offset;
- A/V drift;
- startup time;
- time to first decodable frame;
- reconnect time;
- CPU/GPU use where practical;
- memory growth;
- thermal state;
- power impact;
- network throughput;
- steady-state end-to-end latency.

## 12.3 Required scenario tests

### USB

- fresh connect;
- authorized device;
- unauthorized device;
- cable disconnect/reconnect;
- consumer restart;
- core restart;
- multiple ADB devices;
- local port already occupied.

### Wi-Fi

- immediate join;
- mid-GOP join;
- static-scene join;
- disconnect/reconnect;
- network interruption;
- device IP change;
- physical USB removal;
- second-client attempt only if multi-client is supported.

### Audio

- target app playing;
- target app silent;
- unrelated app playing;
- low/high device volume;
- gain changes;
- stereo verification;
- long-run A/V drift.

### Video

- static scene;
- rapid motion;
- menus;
- gameplay;
- orientation changes if supported;
- refresh-rate changes.

---

# 13. Device compatibility matrix

Initial physical devices:

1. HONOR MagicPad reference device.
2. HONOR 200 Pro.
3. HONOR 200.
4. A lower-end HONOR handset available for testing; exact model to identify.

For every device record:

- model;
- SoC;
- Android version;
- MagicOS version;
- maximum display refresh;
- tested display refresh;
- available encoders;
- selected encoder;
- tested resolution;
- tested capture FPS;
- USB video/audio/sync;
- Wi-Fi video/audio;
- late join;
- reconnect;
- thermal behavior;
- known limitations.

Suggested public file:

- `docs/compatibility.md`

A device is “supported” only after the acceptance test passes.

---

# 14. Target repository structure

Finalize only after a read-only inventory of the current repo.

A reasonable target shape:

```text
/
├─ README.md
├─ LICENSE
├─ THIRD_PARTY_NOTICES.md
├─ CHANGELOG.md
├─ docs/
│  ├─ architecture.md
│  ├─ usb.md
│  ├─ wireless.md
│  ├─ windows.md
│  ├─ linux.md
│  ├─ obs-windows.md
│  ├─ obs-linux.md
│  ├─ tiktok-live-studio.md
│  ├─ compatibility.md
│  ├─ troubleshooting.md
│  ├─ security.md
│  └─ development.md
├─ android/
│  ├─ core/
│  ├─ codec/
│  ├─ audio/
│  ├─ mux/
│  └─ transport/
├─ host/
│  ├─ common/
│  ├─ linux/
│  └─ windows/
├─ tools/
│  ├─ doctor/
│  ├─ probe/
│  └─ diagnostics/
├─ tests/
│  ├─ host/
│  ├─ stream/
│  └─ integration/
├─ examples/
├─ scripts/
└─ .github/
   └─ workflows/
```

This is a target architecture, not permission to blindly move files before understanding the current build.

---

# 15. CLI / command UX

Possible concepts:

```text
keephz doctor
keephz start --transport usb
keephz start --transport wifi
keephz stop
keephz status
keephz play
keephz probe
keephz logs
```

or transport subcommands:

```text
keephz usb start
keephz usb play
keephz wifi start
keephz wifi play
```

Choose one model and keep it consistent on Linux and Windows.

One-click launchers may wrap the CLI.

---

# 16. Observability and error codes

Every failure should identify the failing layer.

Example error taxonomy:

- `ADB_NOT_FOUND`
- `DEVICE_UNAUTHORIZED`
- `MULTIPLE_DEVICES`
- `CORE_START_FAILED`
- `REMOTE_PORT_NOT_LISTENING`
- `ADB_FORWARD_FAILED`
- `LOCAL_PORT_OCCUPIED`
- `STREAM_PROBE_FAILED`
- `VIDEO_STREAM_MISSING`
- `AUDIO_STREAM_MISSING`
- `ENCODER_UNSUPPORTED`
- `PLAYBACK_CAPTURE_UNAVAILABLE`
- `WIFI_UNREACHABLE`
- `LATE_JOIN_TIMEOUT`

Human-readable text should accompany codes.

---

# 17. Security model

## 17.1 USB

USB should be the default secure mode.

Recommendations:

- local-only host forwarding;
- no unnecessary LAN exposure;
- no unnecessary elevation;
- explicit device selection.

## 17.2 Wi-Fi

Wireless should be opt-in.

Current raw TCP LAN streaming may not authenticate clients.

Risks:

- another LAN client could potentially connect;
- a bad bind could expose the stream more broadly than intended;
- router port forwarding would be unnecessary and dangerous.

Public docs must say:

- trusted LAN only by default;
- do not port-forward the stream to the Internet;
- support configurable bind address;
- consider authentication/encryption later.

Do not market unauthenticated raw LAN transport as “secure”.

---

# 18. Licensing and provenance

Resolve this before public release.

Some audio-policy behavior was learned from or modeled after scrcpy.

Required provenance review:

1. Identify whether any code was copied literally.
2. Identify adapted/translated snippets.
3. Identify behavior-only inspiration.
4. Inventory third-party libraries/tools.
5. Determine obligations.
6. Add attribution.
7. Choose a compatible repository license.

If GPL code was copied/adapted, obligations differ materially from independently written code that merely studied behavior.

Do not guess.

Suggested files:

- `LICENSE`
- `THIRD_PARTY_NOTICES.md`

---

# 19. Reproducible builds and releases

Users should not have to reconstruct the developer machine.

Release goals:

- documented prerequisites;
- reproducible build process;
- Windows package;
- Linux package;
- Android-side artifact included or reproducibly built;
- versioned artifacts;
- checksums;
- changelog;
- release notes;
- exact tested devices.

Initial CI should at least:

- build/compile the core;
- syntax-check PowerShell;
- lint shell where practical;
- run unit tests;
- verify packaging;
- check documentation links where practical.

---

# 20. Git and branch discipline

Before refactor:

1. Preserve current working tree.
2. Commit intentional work.
3. Verify and preserve important tags.
4. Identify last known-good Linux USB state.
5. Identify wireless WIP state.
6. Keep experimental history.

Development notes mention labels similar to:

- `keephz-av-playback-v12`
- `keephz-wireless-wip-v14`
- a commit around `b6e2fe9` (tags are being renamed to `keephz-*` or dropped)

These must be verified in Git before being treated as authoritative.

Recommended future strategy:

- `main` near-releasable;
- feature branches;
- small commits;
- one behavioral change per commit where practical;
- hardware milestone tags.

---

# 21. README design

Suggested order:

1. One-sentence value proposition.
2. Demo/GIF/video.
3. What KeepHz does.
4. What it does not do.
5. Tested devices.
6. USB quick start.
7. Wi-Fi quick start.
8. Host requirements.
9. OBS docs.
10. TikTok docs when verified.
11. `doctor` / troubleshooting.
12. Architecture.
13. Security.
14. License.
15. Contribution.

Avoid turning the public README into an internal debugging diary.

---

# 22. Auto-discovery

## USB

Use ADB device enumeration automatically.

## Wi-Fi

Possible future options:

- mDNS/NSD;
- discovery packet;
- remembered device profile;
- manual IP fallback.

Manual IP is acceptable initially if addressing is isolated behind one config layer.

---

# 23. Reliability definition

“Reliable” must be measurable.

For stable USB, proposed minimum:

- repeatable cold start;
- 60-minute reference-device soak;
- no unrecoverable decoder corruption;
- no meaningful A/V drift;
- clear unauthorized/offline errors;
- clean stop;
- no hidden previous-state dependency.

For stable Wi-Fi:

- late join works;
- static-scene join works;
- reconnect works;
- USB removal works if fully wireless is claimed;
- no periodic-IDR frame-pacing regression;
- no POC/reference corruption under low-latency probe conditions.

---

# 24. Performance philosophy

Never optimize one metric by silently destroying another.

Examples already learned:

- low probe can expose a bad bootstrap rather than “cause” corruption;
- periodic IDRs improve random access but can worsen frame pacing;
- post-encoder dropping can reduce output rate while breaking HEVC references;
- large probes can hide bootstrap defects behind startup delay;
- remote Windows GUI tests can produce false negatives.

Every optimization should be tested against:

- startup;
- steady-state latency;
- frame pacing;
- A/V sync;
- decoder integrity;
- CPU/GPU use;
- reconnect behavior.

---

# 25. TikTok LIVE Studio documentation plan

When the integration is stable, document:

1. launching KeepHz;
2. exposing the visible video to TikTok;
3. source type used;
4. source-selection procedure;
5. game-audio routing;
6. voice-mic routing;
7. disabling duplicate laptop microphone audio;
8. recommended resolution/FPS for weak hosts;
9. hardware encoder choice if verified;
10. latency measurement;
11. mic delay only if measured;
12. a 30-second test recording before live;
13. exact TikTok LIVE Studio version/date tested.

Do not assume UI labels remain stable forever.

---

# 26. External microphone strategy

Current preferred voice path:

```text
Game video + game audio:
Android device → KeepHz → host → consumer

Voice:
Phone microphone → AudioRelay → Windows virtual microphone → OBS/TikTok
```

Voice/game-event alignment must be measured.

Routing the same voice microphone back into the Android game is a separate future problem.

---

# 27. Multi-device validation plan

Test order:

1. reference MagicPad;
2. HONOR 200 Pro;
3. HONOR 200;
4. lower-end HONOR phone.

For each device:

1. run `doctor`;
2. record codec capabilities;
3. test USB;
4. validate audio isolation;
5. test 60 FPS if supported;
6. test Wi-Fi;
7. test late join;
8. soak;
9. document deviations;
10. only then update compatibility status.

The purpose is to discover which assumptions are vendor-wide, SoC-specific, OS-specific or device-specific.

---

# 28. Separate research: game FPS lock

The user wants to test whether some HONOR phones can be held at a game frame rate not exposed by the game settings.

Keep this outside KeepHz initially.

Potential mechanisms live at different layers:

- forced display refresh;
- vendor Game Manager/performance profiles;
- Android settings;
- compositor behavior;
- thermal/governor limits;
- game-side render caps;
- device allowlists.

Forcing 120 Hz display does not prove genuine 120 FPS rendering.

---

# 29. Initial engineering sequence

## Phase 0 — Read-only inventory

No behavioral changes.

Produce:

- meaningful repo tree;
- build system;
- Android entrypoints;
- host entrypoints;
- scripts;
- hardcoded configuration;
- Git branches/tags;
- generated artifacts;
- third-party provenance;
- known-good and WIP commits;
- test tools;
- dead/obsolete files;
- exact USB/Wi-Fi execution flow.

## Phase 1 — Freeze baselines

Verify:

- last known-good Linux USB;
- current core behavior;
- current direct LAN probe.

## Phase 2 — Define interfaces

Define:

- config;
- core lifecycle;
- transport interface;
- host command model;
- logs/status;
- errors.

## Phase 3 — USB reliability

Make Linux and Windows deterministic.

## Phase 4 — Wireless correctness

Solve lifecycle, late join and reconnect without degrading USB.

## Phase 5 — Cross-platform parity

Same conceptual commands/tests on both hosts.

## Phase 6 — Device portability

Capability-based encoder/audio checks.

## Phase 7 — Integrations

OBS and TikTok.

## Phase 8 — Release engineering

Docs, CI, packaging, security, license, compatibility matrix.

---

# 30. Contributor rules

1. Do not modify codec behavior without before/after stream tests.
2. Do not reintroduce post-encoder frame dropping.
3. Do not add periodic one-second IDRs just to solve late join.
4. Do not hardcode application UIDs.
5. Do not assume Qualcomm behavior is portable.
6. Do not mix transport and encoder logic without a documented reason.
7. Do not treat ffplay startup delay as steady-state latency.
8. Do not treat remote Windows GUI failure as proof of decode failure.
9. Do not mark a device supported without an acceptance test.
10. Avoid giant refactor + behavior change commits.
11. Preserve known-good tags.
12. Tests and measurements outrank recollection.

---

# 31. Definition of a strong first public release

A good v1 does not need every ambitious feature.

A strong v1 could include:

- reference Android device support;
- stable Linux USB;
- stable Windows USB;
- internal playback audio;
- 60 FPS capture while preserving 120 Hz device use where supported;
- unified MPEG-TS A/V;
- `doctor`;
- deterministic start/stop;
- OBS docs;
- known limitations;
- license/provenance resolved;
- one-hour soak passing.

Wi-Fi can either be stable if late join/lifecycle are solved, or clearly labeled experimental.

A reliable USB release plus honest experimental Wi-Fi is better than overclaiming both.

---

# 32. Final architectural rule

When a bug appears, identify its layer before patching:

```text
Android capture?
Encoder?
Audio capture?
Mux?
Client bootstrap?
Transport?
ADB forward?
LAN?
Host process lifecycle?
Decoder?
GUI session?
OBS/TikTok integration?
External microphone?
```

The repository refactor succeeds when each layer has:

- narrow responsibility;
- explicit inputs/outputs;
- diagnostics;
- tests;
- documented assumptions.

That is the foundation for turning KeepHz into a reliable public project.
