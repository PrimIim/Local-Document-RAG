param([string]$ModelFile = '', [switch]$SkipCheck)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
if (-not [Environment]::Is64BitOperatingSystem) { throw 'Windows x64 is required.' }
$RagRoot = Split-Path -Parent $PSScriptRoot
$Assets = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'assets.json') -Raw | ConvertFrom-Json
$DownloadDir = Join-Path $RagRoot 'downloads'
New-Item -ItemType Directory -Force -Path $DownloadDir | Out-Null

function Get-VerifiedFile($Asset, [string]$Destination) {
    if (Test-Path -LiteralPath $Destination) {
        if ((Get-FileHash -LiteralPath $Destination -Algorithm SHA256).Hash -eq $Asset.sha256) { return }
        throw "Checksum mismatch: $Destination. Move this file aside and run the installer again."
    }
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $Destination) | Out-Null
    $Partial = $Destination + '.part'
    Write-Host ('Downloading ' + $Asset.name + ' ...')
    # curl is included with Windows 10/11. Resume only the temporary download.
    $Curl = Get-Command curl.exe -ErrorAction SilentlyContinue
    if ($Curl) {
        & $Curl.Source --fail --location --retry 3 --connect-timeout 30 --continue-at - --output $Partial $Asset.url
        if ($LASTEXITCODE -ne 0) { throw "Download failed. Retry 01_INSTALL.bat. URL: $($Asset.url)" }
    } else {
        Invoke-WebRequest -UseBasicParsing -Uri $Asset.url -OutFile $Partial
    }
    if ((Get-FileHash -LiteralPath $Partial -Algorithm SHA256).Hash -ne $Asset.sha256) {
        throw "Downloaded file failed SHA256 verification: $Partial. Move it aside and retry."
    }
    Move-Item -LiteralPath $Partial -Destination $Destination
}

function Install-Zip($Asset, [string]$Destination, [string]$Marker, [bool]$Flatten) {
    if (Test-Path -LiteralPath (Join-Path $Destination $Marker)) { return }
    $Archive = Join-Path $DownloadDir $Asset.name
    Get-VerifiedFile $Asset $Archive
    $Stage = Join-Path $DownloadDir ('unpack-' + [guid]::NewGuid().ToString('N'))
    Expand-Archive -LiteralPath $Archive -DestinationPath $Stage
    New-Item -ItemType Directory -Force -Path $Destination | Out-Null
    $Source = $Stage
    if ($Flatten) {
        $Items = @(Get-ChildItem -LiteralPath $Stage)
        if ($Items.Count -ne 1 -or -not $Items[0].PSIsContainer) { throw 'Unexpected runtime archive layout' }
        $Source = $Items[0].FullName
    }
    Get-ChildItem -LiteralPath $Source | ForEach-Object {
        Copy-Item -LiteralPath $_.FullName -Destination $Destination -Recurse -Force
    }
    if (-not (Test-Path -LiteralPath (Join-Path $Destination $Marker))) { throw "Runtime not found after extraction: $Marker" }
}

$PythonDir = Join-Path $RagRoot 'runtime\python'
Install-Zip $Assets.python $PythonDir 'python.exe' $false
$Pth = @(Get-ChildItem -LiteralPath $PythonDir -Filter 'python*._pth')
if ($Pth.Count -ne 1) { throw 'Python path configuration missing' }
$PythonZip = @(Get-ChildItem -LiteralPath $PythonDir -Filter 'python*.zip')[0].Name
$SitePackages = Join-Path $PythonDir 'Lib\site-packages'
New-Item -ItemType Directory -Force -Path $SitePackages | Out-Null
# Explicit paths make the embedded interpreter independent of machine Python and PATH.
@($PythonZip, '.', 'Lib\site-packages', '..\..', 'import site') | Set-Content -LiteralPath $Pth[0].FullName -Encoding ASCII
$PythonExe = Join-Path $PythonDir 'python.exe'
$PipWheel = Join-Path $DownloadDir $Assets.pip.name
Get-VerifiedFile $Assets.pip $PipWheel
& $PythonExe -X utf8 -c "import sys,zipfile; zipfile.ZipFile(sys.argv[1]).extractall(sys.argv[2])" $PipWheel $SitePackages
if ($LASTEXITCODE -ne 0) { throw 'Failed to bootstrap pip' }
& $PythonExe -X utf8 -m pip install --disable-pip-version-check --no-warn-script-location --only-binary=:all: -r (Join-Path $RagRoot 'requirements.txt')
if ($LASTEXITCODE -ne 0) { throw 'Failed to install PDF dependencies. Check Internet access and retry.' }

Install-Zip $Assets.node (Join-Path $RagRoot 'runtime\node') 'node.exe' $true
Install-Zip $Assets.llama (Join-Path $RagRoot 'runtime\llama') 'llama-server.exe' $false
$ModelDestination = Join-Path $RagRoot 'models\bge-m3-Q8_0.gguf'
if ($ModelFile -and -not (Test-Path -LiteralPath $ModelDestination)) {
    if ((Get-FileHash -LiteralPath $ModelFile -Algorithm SHA256).Hash -ne $Assets.model.sha256) { throw 'The supplied BGE-M3 model has an unexpected SHA256' }
    Copy-Item -LiteralPath $ModelFile -Destination $ModelDestination
}
Get-VerifiedFile $Assets.model $ModelDestination
if (-not $SkipCheck) {
    & $PythonExe -X utf8 (Join-Path $RagRoot 'rag_cli.py') doctor
    if ($LASTEXITCODE -ne 0) { throw 'Installation check failed. See logs/embeddings.log and README.' }
}
Write-Host 'Installation complete. Put documents in documents/, then run 05_REBUILD_ALL.bat.'
