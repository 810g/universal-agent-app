param([Parameter(Mandatory=$true)][string]$Stage)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
Start-Transcript -Path (Join-Path $env:TEMP 'Universal-Agent-App-setup.log') -Force | Out-Null
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
Add-Type -AssemblyName System.IO.Compression.FileSystem
$manifest = Get-Content -Raw -LiteralPath (Join-Path $PSScriptRoot 'runtime.json') | ConvertFrom-Json
$runtime = Join-Path $Stage 'runtime'
$packages = Join-Path $runtime 'Lib\site-packages'

function Expand-PinnedArchive($item, $destination) {
    $archive = Join-Path $Stage 'download.zip'
    Write-Output ("Downloading {0} {1}" -f $item.name, $item.version)
    Invoke-WebRequest -UseBasicParsing -TimeoutSec 180 -Uri $item.url -OutFile $archive
    $stream = [IO.File]::OpenRead($archive)
    $hash = [Security.Cryptography.SHA256]::Create()
    try {
        $digest = [BitConverter]::ToString($hash.ComputeHash($stream)).Replace('-', '')
    } finally {
        $hash.Dispose()
        $stream.Dispose()
    }
    if ($digest -ne $item.sha256) {
        throw ("Checksum mismatch for " + $item.name)
    }
    [IO.Compression.ZipFile]::ExtractToDirectory($archive, $destination)
    Remove-Item -LiteralPath $archive
}

Expand-PinnedArchive $manifest.python $runtime
[IO.Directory]::CreateDirectory($packages) | Out-Null
foreach ($wheel in $manifest.wheels) {
    Expand-PinnedArchive $wheel $packages
}
@('python313.zip', '.', 'Lib/site-packages', '../app', 'import site') |
    Set-Content -Encoding ASCII -LiteralPath (Join-Path $runtime 'python313._pth')
$python = Join-Path $runtime 'python.exe'
& $python -B -c 'import app, ssl, sqlite3; from PIL import Image; from PyQt5.QtWidgets import QApplication; a=QApplication([])'
if ($LASTEXITCODE -ne 0) { throw 'The installed desktop runtime did not pass its startup check.' }
Stop-Transcript | Out-Null
