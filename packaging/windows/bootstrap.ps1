# Windows PowerShell 5.1; no installation, registry changes or administrator rights.
# Deliberately use plain $args so GNU-style --repair/--no-browser reach us unchanged.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$Root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$Runtime = Join-Path $Root 'runtime'
$Repair = ($args -contains '--repair') -or ($args -contains '-Repair')
$DashboardArgs = @($args | Where-Object { $_ -ne '--repair' -and $_ -ne '-Repair' })

function Install-RuntimeZip([string]$Key, $Entry) {
    $Expected = [string]$Entry.sha256
    if ($Expected -notmatch '^[a-f0-9]{64}$') {
        throw "This release has no verified checksum for $($Entry.name). Download a completed KeepHz release. Maintainers must run packaging/update-runtime-manifest.py and review the manifest before publishing."
    }
    $Target = Join-Path $Runtime $Key
    $Marker = Join-Path $Target '.verified-sha256'
    if ((Test-Path -LiteralPath $Marker) -and ((Get-Content -LiteralPath $Marker -Raw).Trim() -eq $Expected)) {
        $Found = Get-ChildItem -LiteralPath $Target -Filter ($Key + '.exe') -Recurse | Select-Object -First 1
        if ($Found) { return $Target }
    }
    Write-Host "Downloading $($Entry.name) (about $($Entry.approx_mb) MB)..."
    Write-Host "License/terms: $($Entry.license)"
    New-Item -ItemType Directory -Path $Runtime -Force | Out-Null
    $Archive = Join-Path $Runtime ($Key + '.zip.part')
    $Stage = Join-Path $Runtime ($Key + '-installing')
    try {
        Invoke-WebRequest -Uri $Entry.url -OutFile $Archive -UseBasicParsing -TimeoutSec 300
        $Actual = (Get-FileHash -LiteralPath $Archive -Algorithm SHA256).Hash.ToLowerInvariant()
        if ($Actual -ne $Expected) {
            throw "$($Entry.name) failed the integrity check. Nothing was installed. Try again or download a fresh KeepHz release."
        }
        if (Test-Path -LiteralPath $Stage) { Remove-Item -LiteralPath $Stage -Recurse -Force }
        New-Item -ItemType Directory -Path $Stage | Out-Null
        # Extract only after verification. Validate paths as an extra guard against ZIP traversal.
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        $Zip = [IO.Compression.ZipFile]::OpenRead($Archive)
        try {
            $StagePrefix = [IO.Path]::GetFullPath($Stage) + [IO.Path]::DirectorySeparatorChar
            foreach ($Item in $Zip.Entries) {
                $Destination = [IO.Path]::GetFullPath((Join-Path $Stage $Item.FullName))
                if (-not $Destination.StartsWith($StagePrefix, [StringComparison]::OrdinalIgnoreCase)) {
                    throw 'Unsafe path in downloaded archive.'
                }
            }
        } finally { $Zip.Dispose() }
        [IO.Compression.ZipFile]::ExtractToDirectory($Archive, $Stage)
        $Found = Get-ChildItem -LiteralPath $Stage -Filter ($Key + '.exe') -Recurse | Select-Object -First 1
        if (-not $Found) { throw "Downloaded archive does not contain $Key.exe." }
        Set-Content -LiteralPath (Join-Path $Stage '.verified-sha256') -Value $Expected -Encoding ASCII
        if (Test-Path -LiteralPath $Target) { Remove-Item -LiteralPath $Target -Recurse -Force }
        Move-Item -LiteralPath $Stage -Destination $Target
    } finally {
        if (Test-Path -LiteralPath $Archive) { Remove-Item -LiteralPath $Archive -Force }
        if (Test-Path -LiteralPath $Stage) { Remove-Item -LiteralPath $Stage -Recurse -Force }
    }
    return $Target
}

try {
    if (-not [Environment]::Is64BitOperatingSystem) {
        throw 'KeepHz requires 64-bit Windows 10/11.'
    }
    if (-not (Test-Path -LiteralPath (Join-Path $Root 'tools\keephz.jar'))) {
        throw 'The capture engine is missing. Download and extract a KeepHz release from GitHub (not Source code), or build it with scripts/build.sh if you are a developer.'
    }
    $Reference = ((Get-Content -LiteralPath (Join-Path $Root 'tools\keephz.jar.sha256') -Raw).Trim() -split '\s+')[0]
    $ActualJar = (Get-FileHash -LiteralPath (Join-Path $Root 'tools\keephz.jar') -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($ActualJar -ne $Reference) {
        throw 'The capture engine failed its integrity check. Extract a fresh KeepHz release.'
    }
    Set-Location -LiteralPath $Root
    if ($Repair -and (Test-Path -LiteralPath $Runtime)) {
        if ((Get-Item -LiteralPath $Runtime).Attributes -band [IO.FileAttributes]::ReparsePoint) {
            throw 'runtime is a link. Remove that link manually before repairing.'
        }
        Remove-Item -LiteralPath $Runtime -Recurse -Force
        Write-Host 'Local runtime cleared. Preparing a fresh copy...'
    }
    $Manifest = Get-Content -LiteralPath (Join-Path $Root 'packaging\runtime-manifest.json') -Raw | ConvertFrom-Json
    $PythonDir = Install-RuntimeZip 'python' $Manifest.windows.python
    # The embeddable interpreter ignores PYTHONPATH and cwd when ._pth exists.
    # Put this extraction root first, keeping the vendor's standard-library paths.
    # Recreate it on every launch so moving the folder cannot reuse an old root.
    # https://docs.python.org/3.12/using/windows.html#finding-modules
    $Pth = Get-ChildItem -LiteralPath $PythonDir -Filter 'python*._pth' | Select-Object -First 1
    $Stdlib = Get-ChildItem -LiteralPath $PythonDir -Filter 'python*.zip' | Select-Object -First 1
    if (-not $Pth -or -not $Stdlib) { throw 'Portable Python is incomplete. Close KeepHz and run KeepHz.cmd --repair.' }
    $Utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    [IO.File]::WriteAllLines($Pth.FullName, [string[]]@('..\..', $Stdlib.Name, '.'), $Utf8NoBom)
    $AdbDir = Install-RuntimeZip 'adb' $Manifest.windows.adb
    $FfmpegDir = Install-RuntimeZip 'ffmpeg' $Manifest.windows.ffmpeg
    $AdbExe = Get-ChildItem -LiteralPath $AdbDir -Filter 'adb.exe' -Recurse | Select-Object -First 1
    $FfmpegExe = Get-ChildItem -LiteralPath $FfmpegDir -Filter 'ffmpeg.exe' -Recurse | Select-Object -First 1
    $FfplayExe = Get-ChildItem -LiteralPath $FfmpegDir -Filter 'ffplay.exe' -Recurse | Select-Object -First 1
    if (-not $AdbExe -or -not $FfmpegExe -or -not $FfplayExe) {
        throw 'Local tools are incomplete. Close KeepHz and run KeepHz.cmd --repair.'
    }
    $env:PATH = "$PythonDir;$($AdbExe.DirectoryName);$($FfmpegExe.DirectoryName);$($FfplayExe.DirectoryName);$env:PATH"
    Write-Host 'Starting the KeepHz dashboard; your browser opens it. Keep this window open.'
    Write-Host 'Use Stop engine in the dashboard before pressing Ctrl+C here.'
    # The dashboard itself opens the browser once the HTTP server is listening.
    & (Join-Path $PythonDir 'python.exe') -m tools.keephz_ui @DashboardArgs
    exit $LASTEXITCODE
} catch {
    Write-Host "KeepHz: $($_.Exception.Message)" -ForegroundColor Red
    exit 1
}
