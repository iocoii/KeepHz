<#
.SYNOPSIS
    KeepHz on Windows 11: HONOR device -> USB -> this PC -> your streaming app.

.DESCRIPTION
    Windows twin of scripts/keephz.sh for the USB transport, which is the
    stable path. It does not touch the capture engine itself: the same DEX, the
    same ten arguments, the same 120 Hz bypass sequence, the same unified
    MPEG-TS endpoint on 127.0.0.1:12347.

    .\keephz.ps1 -Start                 start the engine (60 FPS, 10 Mbps)
    .\keephz.ps1 -Start -Fps 120        120 FPS capture (hotter, for short clips)
    .\keephz.ps1 -Play                  open a player window for apps that capture windows
    .\keephz.ps1 -Record                record HEVC + AAC and finalize an MP4
    .\keephz.ps1 -Status                last stats from the engine log
    .\keephz.ps1 -Stop                  stop the engine and restore the tablet

    Why a player window: some streaming apps have no "network stream" input, so the
    timestamped MPEG-TS is decoded locally and presented as a window (and as
    desktop audio) for them to capture. See -Play.

.NOTES
    Run from an ordinary PowerShell prompt:
      powershell -NoProfile -ExecutionPolicy Bypass -File scripts\keephz.ps1 -Start
#>
[CmdletBinding(DefaultParameterSetName = 'Start')]
param(
    [Parameter(ParameterSetName = 'Start', Mandatory = $true)][switch]$Start,
    [Parameter(ParameterSetName = 'Stop', Mandatory = $true)][switch]$Stop,
    [Parameter(ParameterSetName = 'Status', Mandatory = $true)][switch]$Status,
    [Parameter(ParameterSetName = 'Play', Mandatory = $true)][switch]$Play,
    [Parameter(ParameterSetName = 'Record', Mandatory = $true)][switch]$Record,

    [ValidateRange(1, 240)][int]$Fps = 60,
    [int]$Bitrate = 10000000,          # 10 Mbps: a good fit for 1080p streaming
    [int]$Width = 1920,
    [int]$Height = 1200,
    [int]$Port = 12345,                # raw HEVC, kept for measurement/preview
    [int]$ObsPort = 12347,             # unified A/V MPEG-TS: the one thing anything downstream reads
    [int]$AudioCompUs = 0,             # leave at 0: audio and video share CLOCK_MONOTONIC inside the TS
    [double]$AudioGainDb = 0,          # post-volume tap; raise only if the tablet is nearly silent
    [string]$GamePackage = $(if ($env:GAME_PACKAGE) { $env:GAME_PACKAGE } else { '' }),
    [string]$AdbPath,
    [string]$WindowTitle = 'KeepHz',
    [int]$Restarts = 100,             # player reconnection attempts (1 = do not reconnect)
    [string]$Hwaccel = 'none',           # software decoding, the safest; try 'auto' once the window works
    [string]$Source = 'usb'           # 'usb' = 127.0.0.1:ObsPort via adb forward | or host:port of the tablet
)

# adb itself honors ANDROID_SERIAL for every invocation, including Start-Process.
if ($env:ADB_SERIAL) { $env:ANDROID_SERIAL = $env:ADB_SERIAL }
$ErrorActionPreference = 'Continue'
$RepoRoot = Split-Path -Parent $PSScriptRoot
$Jar      = Join-Path $RepoRoot 'tools\keephz.jar'
$LogDir   = Join-Path $RepoRoot 'logs'
$LogFile  = Join-Path $LogDir 'keephz.log'
$ErrFile  = Join-Path $LogDir 'keephz.err'
$PidFile  = Join-Path $LogDir 'stream_server.pid'
$Backup   = Join-Path $RepoRoot 'config\original-values.txt'
# Empty selects all device playback; a package selects that app in isolation.
if ($GamePackage -and $GamePackage -notmatch '^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+\z') {
    throw 'GamePackage must be an Android package name when set.'
}
$Package = $GamePackage

function Write-Step($tag, $text) { Write-Host ("[{0}] {1}" -f $tag, $text) }
function Write-Bad($text) { Write-Host "[-] $text" -ForegroundColor Red }

function Resolve-Adb {
    $candidates = @()
    if ($AdbPath) { $candidates += $AdbPath }
    $candidates += (Join-Path $RepoRoot 'platform-tools\adb.exe')
    $candidates += (Join-Path $env:LOCALAPPDATA 'Android\Sdk\platform-tools\adb.exe')
    $candidates += (Join-Path $env:ProgramFiles 'adb\platform-tools\adb.exe')
    foreach ($c in $candidates) { if ($c -and (Test-Path $c)) { return $c } }
    $onPath = Get-Command adb.exe -ErrorAction SilentlyContinue
    if ($onPath) { return $onPath.Source }
    return $null
}

function Resolve-Tool([string]$name) {
    # winget installs land in a versioned package folder that is not always on
    # PATH right after the install, so look there too instead of telling the
    # user the tool is missing when it is.
    $found = Get-Command $name -ErrorAction SilentlyContinue
    if ($found) { return $found.Source }
    foreach ($root in @((Join-Path $env:LOCALAPPDATA 'Microsoft\WinGet\Packages'),
                        (Join-Path $env:ProgramFiles 'ffmpeg\bin'),
                        (Join-Path $env:ChocolateyInstall 'bin'))) {
        if (-not (Test-Path $root)) { continue }
        $hit = Get-ChildItem -Path $root -Filter $name -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($hit) { return $hit.FullName }
    }
    return $null
}

function Invoke-Device($command) {
    # One string, no embedded quotes: PowerShell 5.1 quotes it for adb, and adb
    # hands the whole thing to the device shell.
    & $script:Adb shell $command 2>&1
}

function Assert-Device {
    $lines = & $script:Adb devices 2>&1 | ForEach-Object { "$_".Trim() } | Where-Object { $_ -and $_ -notmatch '^List of devices' }
    if ($env:ANDROID_SERIAL) {
        $lines = $lines | Where-Object { ($_ -split '\s+')[0] -eq $env:ANDROID_SERIAL }
    }
    $ready = $lines | Where-Object { $_ -match '\sdevice$' }
    if (-not $ready) {
        if ($lines) { Write-Bad ("tablet not ready: " + ($lines -join ' | ')) }
        else { Write-Bad 'no USB device seen by adb' }
        Write-Bad 'accept the "Allow USB debugging" prompt on the tablet, then retry'
        exit 1
    }
    Write-Step '*' ("tablet: " + ($ready -join ', '))
}

function Start-Engine {
    $script:Adb = Resolve-Adb
    if (-not $script:Adb) {
        Write-Bad 'adb.exe not found. Install it with:  winget install Google.PlatformTools'
        exit 1
    }
    if (-not (Test-Path $Jar)) {
        Write-Bad "missing $Jar  (copy the whole KeepHz folder, not just this script)"
        exit 1
    }
    New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
    New-Item -ItemType Directory -Force -Path (Split-Path $Backup) | Out-Null

    Assert-Device

    if ($Bitrate -le 0) {
        switch ($Fps) { 30 { $Bitrate = 10000000 } 60 { $Bitrate = 20000000 } 120 { $Bitrate = 30000000 } default { $Bitrate = 20000000 } }
    }

    Write-Host '================================================================'
    Write-Host "   KeepHz - starting at $Fps FPS over USB (stable path)"
    Write-Host '================================================================'
    Write-Step '*' ("video: {0}x{1} @ {2} FPS | {3} Mbps | raw tcp:{4} | unified A/V tcp:{5}" -f `
            $Width, $Height, $Fps, [math]::Round($Bitrate / 1000000, 1), $Port, $ObsPort)
    Write-Step '*' 'audio: playback-only AAC-LC stereo 48 kHz (no microphone, no room)'

    # Keep whatever the user had, so -Stop can put it back.
    $peak = (Invoke-Device 'settings get system peak_refresh_rate') | Select-Object -First 1
    $min  = (Invoke-Device 'settings get system min_refresh_rate') | Select-Object -First 1
    if (-not $peak -or $peak -notmatch '^\d+') { $peak = '120' }
    if (-not $min  -or $min  -notmatch '^\d+') { $min  = '120' }
    Set-Content -Path $Backup -Value @("peak_refresh_rate=$($peak.Trim())", "min_refresh_rate=$($min.Trim())")

    if ($Package) {
        Write-Step '*' "granting 120 FPS to $Package (Game Manager + HONOR AGPService)..."
        Invoke-Device "cmd game mode custom $Package" | Out-Null
        Invoke-Device "cmd game set --fps 120 $Package" | Out-Null
        Invoke-Device "service call AGPService 251 s16 $Package i32 120" | Out-Null
        Write-Step '*' "audio: playback of $Package only"
    } else {
        Write-Step '*' 'audio: all device playback; granting the global 120 FPS request...'
    }
    Invoke-Device 'service call AGPService 154 i32 120' | Out-Null

    Invoke-Device 'pkill -f it.keephz.engine.KeepHz' | Out-Null
    Start-Sleep -Milliseconds 500

    Write-Step '*' 'pushing engine to tablet...'
    & $script:Adb push $Jar /data/local/tmp/keephz.jar 2>&1 | Out-Null

    & $script:Adb forward ("tcp:{0}" -f $Port) ("tcp:{0}" -f $Port) 2>&1 | Out-Null
    & $script:Adb forward ("tcp:{0}" -f $ObsPort) ("tcp:{0}" -f $ObsPort) 2>&1 | Out-Null
    Write-Step '*' ("forwards ready: 127.0.0.1:{0} (raw HEVC) and 127.0.0.1:{1} (MPEG-TS A/V)" -f $Port, $ObsPort)

    $uid = '-1'
    if ($Package) {
        $listed = Invoke-Device "cmd package list packages -U $Package" |
            Where-Object { $_ -match ('^package:' + [regex]::Escape($Package) + '\s+uid:\d+') } | Select-Object -First 1
        if ($listed -and $listed -match 'uid:(\d+)') { $uid = $Matches[1] }
    }
    Write-Step '*' ("playback audio filter UID: $uid (-1 = capture every playing app)")

    $deviceCmd = "CLASSPATH=/data/local/tmp/keephz.jar app_process /data/local/tmp it.keephz.engine.KeepHz " +
                 "$Port $Width $Height $Fps $Bitrate $ObsPort $uid $AudioCompUs $AudioGainDb"
    Write-Step '*' 'launching capture engine...'
    $engine = Start-Process -FilePath $script:Adb `
        -ArgumentList @('shell', $deviceCmd) `
        -RedirectStandardOutput $LogFile -RedirectStandardError $ErrFile `
        -WindowStyle Hidden -PassThru
    Set-Content -Path $PidFile -Value $engine.Id

    Start-Sleep -Milliseconds 1500
    # HONOR caches the previous screen-recording decision until the game regains
    # focus, so re-assert once the isolated display exists. All-audio mode
    # leaves the foreground untouched.
    if ($Package) {
        Invoke-Device "service call AGPService 251 s16 $Package i32 120" | Out-Null
        Invoke-Device "monkey -p $Package -c android.intent.category.LAUNCHER 1" | Out-Null
    }
    Invoke-Device 'service call AGPService 154 i32 120' | Out-Null
    Start-Sleep -Milliseconds 800

    $mode = (Invoke-Device 'dumpsys SurfaceFlinger') | Select-String -Pattern 'activeFrameRateMode=' | Select-Object -First 1
    if ($mode) { Write-Step '+' ("tablet display: " + $mode.ToString().Trim()) }

    Show-NextSteps
}

function Show-NextSteps {
    Write-Host ''
    Write-Host ' [SUCCESS] engine running. Now give the feed to your streaming app:' -ForegroundColor Green
    Write-Host "    1. .\keephz.ps1 -Play          (window titled '$WindowTitle', video + audio decoded here)"
    Write-Host     '    2. in the streaming app: Add Source > "Window Capture" > KeepHz'
    Write-Host     '       if that source can also take app audio, enable it there; otherwise keep'
    Write-Host     '       the app''s own "Desktop Audio" enabled - the player outputs to it.'
    Write-Host     '    3. mute or headphones the TABLET speakers: the game sound now comes from this PC.'
    Write-Host     '    4. do NOT add any audio offset: PTS in the stream are already aligned.'
    Write-Host ''
    Write-Host "    stop everything:  .\keephz.ps1 -Stop"
    Write-Host ''
}

function Show-Status {
    $script:Adb = Resolve-Adb
    if (Test-Path $LogFile) {
        Get-Content $LogFile -Tail 12 | ForEach-Object { "$_" }
    }
    if ($script:Adb) {
        $mode = (Invoke-Device 'dumpsys SurfaceFlinger') | Select-String -Pattern 'activeFrameRateMode=' | Select-Object -First 1
        if ($mode) { Write-Step '+' ("display: " + $mode.ToString().Trim()) }
        $pids = (Invoke-Device 'ps -A -o PID,NAME') | Select-String -Pattern 'app_process' | Select-Object -First 3
        if ($pids) { Write-Step '+' ("device processes: " + (($pids | ForEach-Object { $_.ToString().Trim() }) -join ' ; ')) }
    }
}

function Stop-Engine {
    $script:Adb = Resolve-Adb
    if (-not $script:Adb) { Write-Bad 'adb.exe not found'; exit 1 }
    Write-Step '*' 'stopping engine and player...'
    Invoke-Device 'pkill -9 -f it.keephz.engine.KeepHz' | Out-Null
    if (Test-Path $PidFile) {
        $old = (Get-Content $PidFile | Select-Object -First 1)
        if ($old) { Stop-Process -Id ([int]$old) -Force -ErrorAction SilentlyContinue }
        Remove-Item $PidFile -Force -ErrorAction SilentlyContinue
    }
    Get-Process -Name 'mpv', 'ffplay' -ErrorAction SilentlyContinue | Stop-Process -Force
    & $script:Adb forward --remove ("tcp:{0}" -f $Port) 2>&1 | Out-Null
    & $script:Adb forward --remove ("tcp:{0}" -f $ObsPort) 2>&1 | Out-Null

    if ($Package) { Invoke-Device "cmd game reset $Package" | Out-Null }
    Invoke-Device 'cmd display clear-user-preferred-display-mode 0' | Out-Null
    if (Test-Path $Backup) {
        $saved = @{}
        Get-Content $Backup | ForEach-Object {
            if ($_ -match '^(\w+)=(.*)$') { $saved[$Matches[1]] = $Matches[2] }
        }
        foreach ($key in 'peak_refresh_rate', 'min_refresh_rate') {
            # "null" means the device had no value of its own: leave it without one.
            if ($saved[$key] -and $saved[$key] -ne 'null') { Invoke-Device "settings put system $key $($saved[$key])" | Out-Null }
            else { Invoke-Device "settings delete system $key" | Out-Null }
        }
    }
    foreach ($pkg in 'com.hihonor.android.hnaps', 'com.hihonor.iaware', 'com.hihonor.awareness') {
        Invoke-Device "cmd package install-existing $pkg" | Out-Null
    }
    Write-Step '+' 'stopped; tablet settings restored.'
}

function Start-Player {
    # -Source 'usb' goes through adb forward; host:port connects straight to the tablet.
    $script:SkipForward = $false
    if ($Source -ne 'usb') {
        if ($Source -notmatch '^[\w\.\-]+:\d+$') {
            Write-Bad "-Source must be host:port, e.g. 192.0.2.10:12347"
            exit 1
        }
        Write-Step '*' "direct Wi-Fi source: tcp://$Source"
        $ObsPort = [int]($Source.Split(':')[1])
        $script:SkipForward = $true
    }

    if (-not $script:SkipForward) {
        $script:Adb = Resolve-Adb
        if ($script:Adb) {
            $fwd = (& $script:Adb forward --list 2>&1 | ForEach-Object { "$_" }) | Where-Object { $_ -match "tcp:$ObsPort" }
            if (-not $fwd) {
                Write-Step '*' ("adding the 127.0.0.1:{0} forward" -f $ObsPort)
                & $script:Adb forward ("tcp:{0}" -f $ObsPort) ("tcp:{0}" -f $ObsPort) 2>&1 | Out-Null
            }
        } else {
            Write-Bad 'adb.exe not found: nothing to forward, trying anyway'
        }
        $url = "tcp://127.0.0.1:$ObsPort"
    } else {
        $url = "tcp://$Source"
    }

    # Check that the stream carries video before opening a window that would stay black.
    # FFmpeg needs about 193 KB of this stream to recognise HEVC, so probesize stays above that.
    $ffprobe = Resolve-Tool 'ffprobe.exe'
    if ($ffprobe) {
        Write-Step '*' "checking that the stream carries video..."
        $seen = & $ffprobe -v error -select_streams v -probesize 5000000 -analyzeduration 5000000 `
                       -show_entries stream=codec_name,width,height -of csv ($url + "?listen=0") 2>&1 |
                ForEach-Object { "$_".Trim() } | Where-Object { $_ -and $_ -ne 'program,' }
        if (-not $seen) {
            Write-Bad 'No video in the stream: a player would only open a black window.'
            Write-Bad 'Check that the engine is running, then try again.'
            exit 1
        }
        Write-Step '+' ("video in the stream: " + ($seen -join ' | '))
    }

    $mpv    = Resolve-Tool 'mpv.exe'
    $ffplay = Resolve-Tool 'ffplay.exe'
    $exe = $null; $playerArgs = $null
    if ($mpv) {
        $exe = $mpv
        $hwdec = 'no'
        if ($Hwaccel -ne 'none') { $hwdec = 'auto-safe' }
        $playerArgs = @('--no-border', '--force-window', ("--title={0}" -f $WindowTitle),
                        '--geometry=1280x800+40+40', ("--hwdec={0}" -f $hwdec), '--profile=fast',
                        '--demuxer-lavf-format=mpegts', '--demuxer-max-bytes=8MiB',
                        '--cache=yes', '--demuxer-readahead-secs=0.2',
                        '--demuxer-lavf-probesize=5000000', '--demuxer-lavf-analyzeduration=5000000', $url)
    } elseif ($ffplay) {
        $exe = $ffplay
        # Do not shrink the probe: under about 193 KB ffplay finds only the audio and shows a
        # black window. On a still screen those bytes can take a few seconds to arrive.
        $playerArgs = @('-v', 'error', '-hwaccel', $Hwaccel,
                        '-fflags', 'nobuffer+genpts', '-flags', 'low_delay',
                        '-probesize', '5000000', '-analyzeduration', '1000000',
                        '-framedrop', '-window_title', $WindowTitle, '-f', 'mpegts',
                        ("{0}?listen=0" -f $url))
    } else {
        Write-Bad 'neither mpv nor ffplay found. Install FFmpeg (it brings ffplay and ffprobe):'
        Write-Bad     '    winget install -e --id Gyan.FFmpeg'
        Write-Bad     'then:  .\keephz.ps1 -Play'
        exit 1
    }

    # If the engine stops, the player closes too: open it again until it comes back.
    for ($attempt = 1; $attempt -le $Restarts; $attempt++) {
        Write-Host ("    " + $exe + " " + ($playerArgs -join ' '))
        $proc = Start-Process -FilePath $exe -ArgumentList $playerArgs -PassThru
        Write-Step '*' ("window '{0}' open (pid {1}), attempt {2} of {3}   [Ctrl+C here to stop]" -f `
                $WindowTitle, $proc.Id, $attempt, $Restarts)
        while (-not $proc.HasExited) { Start-Sleep -Milliseconds 500 }
        if ($Restarts -le 1) { break }
        Write-Step '!' ("window closed: reconnecting to $url in 2 s (attempt {0})" -f ($attempt + 1))
        Start-Sleep -Seconds 2
    }
    Write-Step '+' ("to check the stream yourself:  ffprobe -v error -show_entries stream=codec_name,width,height -of csv ""$url?listen=0""")
}

function Start-Recording {
    $ffmpeg = Resolve-Tool 'ffmpeg.exe'
    if (-not $ffmpeg) {
        Write-Bad 'FFmpeg was not found. Install it with: winget install -e --id Gyan.FFmpeg'
        exit 1
    }
    $recordings = Join-Path $RepoRoot 'recordings'
    New-Item -ItemType Directory -Force -Path $recordings | Out-Null
    $base = 'keephz_{0}_{1}fps' -f (Get-Date -Format 'yyyyMMdd_HHmmss'), $Fps
    $temporary = Join-Path $recordings ($base + '.mkv')
    $output = Join-Path $recordings ($base + '.mp4')
    Write-Step '*' ("Recording HEVC + AAC to $output. Finish the task to finalize the MP4.")
    & $ffmpeg -y -fflags +nobuffer -probesize 5000000 -analyzeduration 3000000 -f mpegts `
        -i ("tcp://127.0.0.1:{0}?listen=0" -f $ObsPort) -map 0:v:0 -map 0:a:0 -c:v copy -c:a copy $temporary
    if ((Test-Path $temporary) -and (Get-Item $temporary).Length -gt 0) {
        & $ffmpeg -y -fflags +genpts -r $Fps -i $temporary -c:v copy -c:a copy `
            -video_track_timescale $Fps -movflags +faststart $output
        if ($LASTEXITCODE -eq 0) {
            Remove-Item $temporary
            Write-Step '+' ("Recording saved: $output")
        } else {
            Write-Bad ("Could not finalize MP4; the original recording is preserved at $temporary")
            exit 1
        }
    } else {
        Write-Bad 'Recording ended before any frames were captured.'
        exit 1
    }
}

switch ($PSCmdlet.ParameterSetName) {
    'Start'  { Start-Engine }
    'Stop'   { Stop-Engine }
    'Status' { Show-Status }
    'Play'   { Start-Player }
    'Record' { Start-Recording }
}
