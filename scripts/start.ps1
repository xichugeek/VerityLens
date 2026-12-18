[CmdletBinding()]
param(
    [switch] $Check,
    [switch] $NoBrowser
)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $ProjectRoot '.venv\Scripts\python.exe'
$BaseUrl = 'http://127.0.0.1:8765'

function Invoke-VerityCommand {
    param([string] $Program, [string[]] $Arguments)
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "$Program failed with exit code $LASTEXITCODE."
    }
}

function Initialize-VerityPython {
    if (-not (Test-Path -LiteralPath $Python -PathType Leaf)) {
        Write-Host '[VerityLens] Creating isolated Python environment...'
        $Created = $false
        if (Get-Command 'py.exe' -ErrorAction SilentlyContinue) {
            foreach ($PyVer in @('-3.12', '-3.13', '-3.11')) {
                & py.exe $PyVer -c "import sys; assert (3, 11) <= sys.version_info[:2] <= (3, 13)" 2>$null
                if ($LASTEXITCODE -eq 0) {
                    Invoke-VerityCommand 'py.exe' @($PyVer, '-m', 'venv', '.venv')
                    $Created = $true
                    break
                }
            }
        }
        if (-not $Created -and (Get-Command 'python.exe' -ErrorAction SilentlyContinue)) {
            & python.exe -c "import sys; assert (3, 11) <= sys.version_info[:2] <= (3, 13)" 2>$null
            if ($LASTEXITCODE -eq 0) {
                Invoke-VerityCommand 'python.exe' @('-m', 'venv', '.venv')
                $Created = $true
            }
        }
        if (-not $Created) {
            throw 'Install 64-bit Python 3.12 (https://www.python.org/downloads/windows/, check "Add python.exe to PATH"), then run Start-VerityLens.cmd again.'
        }
    }
    $RequirementsCheck = @'
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
import sys
if not ((3, 11) <= sys.version_info[:2] <= (3, 13)):
    sys.exit(2)
for line in Path('requirements.txt').read_text(encoding='utf-8-sig').splitlines():
    if not line.strip() or line.startswith('#'):
        continue
    name, sep, target = line.strip().partition('==')
    try:
        if not sep or version(name) != target:
            sys.exit(1)
    except PackageNotFoundError:
        sys.exit(1)
'@
    & $Python -c $RequirementsCheck
    if ($LASTEXITCODE -eq 2) {
        throw 'The existing .venv must use Python 3.11-3.13 (3.12 recommended). Remove .venv and re-run Start-VerityLens.cmd.'
    }
    if ($LASTEXITCODE -ne 0) {
        Write-Host '[VerityLens] Installing pinned Python dependencies...'
        Invoke-VerityCommand $Python @('-m', 'pip', 'install', '--disable-pip-version-check', '-r', 'requirements.txt')
    }
}

function Initialize-VerityMedia {
    $Bin = Join-Path $ProjectRoot '.tools\ffmpeg\bin'
    $Missing = @()
    foreach ($Name in @('ffmpeg', 'ffprobe')) {
        $Override = [Environment]::GetEnvironmentVariable($Name.ToUpperInvariant() + '_BIN')
        if ($Override) {
            if (-not (Get-Command -Name $Override -ErrorAction SilentlyContinue)) {
                throw "Missing $Name executable. Check the configured path."
            }
        } elseif (-not (Test-Path -LiteralPath (Join-Path $Bin "$Name.exe") -PathType Leaf) -and
                  -not (Get-Command "$Name.exe" -ErrorAction SilentlyContinue)) {
            $Missing += $Name
        }
    }
    if ($Missing.Count -eq 0) { return }
    $Build = 'ffmpeg-9.1-essentials_build'
    $Expected = 'b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd'
    $Archive = Join-Path $ProjectRoot '.tools\ffmpeg.zip'
    New-Item -ItemType Directory -Force -Path $Bin | Out-Null
    if (-not (Test-Path -LiteralPath $Archive -PathType Leaf)) {
        $Archive = Join-Path $ProjectRoot '.tools\ffmpeg-9.1.zip'
    }
    if (-not (Test-Path -LiteralPath $Archive -PathType Leaf)) {
        Write-Host '[VerityLens] Downloading FFmpeg 9.1 from gyan.dev...'
        $Pending = $Archive + '.' + [guid]::NewGuid().ToString('N') + '.partial'
        try {
            Invoke-WebRequest -UseBasicParsing -Uri "https://www.gyan.dev/ffmpeg/builds/packages/$Build.zip" -OutFile $Pending
            if ((Get-FileHash -LiteralPath $Pending -Algorithm SHA256).Hash -ne $Expected) {
                throw 'FFmpeg checksum mismatch. Supply FFmpeg on PATH or retry the download.'
            }
            Move-Item -LiteralPath $Pending -Destination $Archive
        } finally {
            if (Test-Path -LiteralPath $Pending -PathType Leaf) { Remove-Item -LiteralPath $Pending }
        }
    }
    if ((Get-FileHash -LiteralPath $Archive -Algorithm SHA256).Hash -ne $Expected) {
        throw "FFmpeg checksum mismatch. Check the archive at $Archive or supply FFmpeg on PATH."
    }
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $Zip = [System.IO.Compression.ZipFile]::OpenRead($Archive)
    try {
        $License = Join-Path $ProjectRoot '.tools\ffmpeg\LICENSE'
        if (-not (Test-Path -LiteralPath $License -PathType Leaf)) {
            [System.IO.Compression.ZipFileExtensions]::ExtractToFile($Zip.GetEntry("$Build/LICENSE"), $License, $false)
        }
        foreach ($Name in $Missing) {
            $Entry = $Zip.GetEntry("$Build/bin/$Name.exe")
            if (-not $Entry) { throw "Missing $Name in the FFmpeg archive." }
            $Destination = Join-Path $Bin "$Name.exe"
            [System.IO.Compression.ZipFileExtensions]::ExtractToFile($Entry, $Destination, $false)
        }
    } finally {
        $Zip.Dispose()
    }
}

function Initialize-VerityWeb {
    Push-Location -LiteralPath (Join-Path $ProjectRoot 'frontend')
    try {
        $Index = Get-Item 'dist\index.html' -ErrorAction SilentlyContinue
        $HasNode = (Get-Command 'node.exe' -ErrorAction SilentlyContinue) -and (Get-Command 'npm.cmd' -ErrorAction SilentlyContinue)
        if ($Index -and (-not (Test-Path -LiteralPath 'src') -or -not $HasNode)) {
            Write-Host '[VerityLens] Using prebuilt web workspace (Node.js not required).'
            return
        }
        $Sources = @()
        if (Test-Path -LiteralPath 'src') { $Sources += @(Get-ChildItem -LiteralPath 'src', 'public' -File -Recurse -ErrorAction SilentlyContinue) }
        $Sources += @(Get-Item -Path 'index.html', 'package*.json', 'tsconfig.json', 'vite.config.ts' -ErrorAction SilentlyContinue)
        if ($Index -and -not ($Sources | Where-Object { $_.LastWriteTimeUtc -gt $Index.LastWriteTimeUtc })) {
            return
        }
        if (-not $HasNode) {
            throw 'Prebuilt frontend/dist is missing and Node.js 22.12+ is not installed. Download the Windows Release ZIP (which includes prebuilt web assets) or install Node.js 22.12+.'
        }
        $Version = [version](& node.exe -p 'process.versions.node')
        if ($Version -lt [version]'22.12.0' -and
            -not ($Version.Major -eq 20 -and $Version.Minor -ge 19)) {
            throw 'Vite needs Node.js 20.19.x or later in the 20.x series, or Node.js 22.12 or newer.'
        }
        $Installed = Get-Item 'node_modules\.package-lock.json' -ErrorAction SilentlyContinue
        if (-not $Installed -or -not (Test-Path -LiteralPath 'node_modules\.bin\vite.cmd') -or
            ((Get-Item 'package-lock.json').LastWriteTimeUtc -gt $Installed.LastWriteTimeUtc)) {
            Write-Host '[VerityLens] Installing frontend dependencies...'
            Invoke-VerityCommand 'npm.cmd' @('ci', '--no-audit', '--no-fund')
        }
        Write-Host '[VerityLens] Building the workspace...'
        Invoke-VerityCommand 'npm.cmd' @('run', 'build')
    } finally {
        Pop-Location
    }
}

Push-Location -LiteralPath $ProjectRoot
$BrowserJob = $null
try {
    Initialize-VerityPython
    Initialize-VerityMedia
    Initialize-VerityWeb
    $Probe = @'
from backend.media import _binary
from backend.media_vision import Tracker
from backend.main import app
import subprocess
Tracker(12)
encoders = subprocess.check_output([_binary('ffmpeg'), '-hide_banner', '-encoders'])
assert b'libx264' in encoders and b'aac' in encoders, 'FFmpeg with libx264 and AAC is required.'
subprocess.check_call([_binary('ffprobe'), '-version'], stdout=subprocess.DEVNULL)
print('VerityLens ' + app.version + ' | backend, FFmpeg, OpenCV and web build ready')
'@
    Invoke-VerityCommand $Python @('-c', $Probe)
    if ($Check) { return }
    $Listener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, 8765)
    try {
        $Listener.Start()
    } catch {
        $Status = Invoke-RestMethod -Uri "$BaseUrl/api/health" -TimeoutSec 3 -UseBasicParsing
        if ($Status.status -ne 'ok' -or -not $Status.version) { throw 'Port 8765 is already in use.' }
        Write-Host "[VerityLens] Already running at $BaseUrl"
        if (-not $NoBrowser) { Start-Process -FilePath $BaseUrl }
        return
    } finally {
        $Listener.Stop()
    }
    if (-not $NoBrowser) {
        $BrowserJob = Start-Job -ArgumentList $BaseUrl -ScriptBlock {
            param($Url)
            for ($Attempt = 0; $Attempt -lt 90; $Attempt++) {
                try {
                    $Status = Invoke-RestMethod -Uri "$Url/api/health" -TimeoutSec 2 -UseBasicParsing
                    if ($Status.status -eq 'ok' -and $Status.version) {
                        Start-Process -FilePath $Url
                        return
                    }
                } catch {}
                Start-Sleep -Milliseconds 500
            }
        }
    }
    Write-Host "[VerityLens] $BaseUrl - press Ctrl+C to stop."
    Invoke-VerityCommand $Python @('-m', 'backend.serve')
} finally {
    if ($BrowserJob) { Remove-Job -Job $BrowserJob -Force -ErrorAction SilentlyContinue }
    Pop-Location
}
