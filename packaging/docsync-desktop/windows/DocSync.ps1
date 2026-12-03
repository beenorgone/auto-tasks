[CmdletBinding()]
param([switch]$Setup, [switch]$ConnectBrowser, [switch]$Background)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$Distro = 'DocSync-Warehouse'
$InstallRoot = $PSScriptRoot
$DataRoot = Join-Path $env:LOCALAPPDATA 'DocSyncWarehouse\Data'
$RuntimeRoot = Join-Path $env:LOCALAPPDATA 'DocSyncWarehouse\Runtime'
$StateFile = Join-Path $DataRoot 'installation.json'
$Wsl = if ($env:PROCESSOR_ARCHITEW6432) { Join-Path $env:SystemRoot 'Sysnative\wsl.exe' } else { Join-Path $env:SystemRoot 'System32\wsl.exe' }
$AppUrl = 'http://127.0.0.1:8787/sources'
$RootfsUrl = 'https://cloud-images.ubuntu.com/wsl/releases/24.04/current/ubuntu-noble-wsl-amd64-wsl.rootfs.tar.gz'
$RootfsHash = '8251e27ffff381a4af5f41dcb94d867de3e0d9774a9241908ab34555d99315ea'

function Notice([string]$Text) {
    Add-Type -AssemblyName System.Windows.Forms
    [void][System.Windows.Forms.MessageBox]::Show($Text, 'DocSync Kho')
}
function Invoke-Wsl([string[]]$Arguments) {
    $output = & $script:Wsl @Arguments 2>&1
    $exitCode = $LASTEXITCODE
    if ($exitCode -ne 0) { throw ('WSL command failed ({0}). {1}' -f $exitCode, ($output -join [Environment]::NewLine)) }
    return ($output -join [Environment]::NewLine).Replace([string][char]0, '').Trim()
}
function To-LinuxPath([string]$Path) {
    if ($Path -notmatch '^([a-zA-Z]):\\(.*)$') { throw 'Use a local drive path. UNC/network Downloads folders need separate configuration.' }
    return '/mnt/' + $Matches[1].ToLowerInvariant() + '/' + $Matches[2].Replace('\', '/')
}
function Get-Chrome {
    foreach ($path in @((Join-Path $env:ProgramFiles 'Google\Chrome\Application\chrome.exe'),
                        (Join-Path ${env:ProgramFiles(x86)} 'Google\Chrome\Application\chrome.exe'),
                        (Join-Path $env:LOCALAPPDATA 'Google\Chrome\Application\chrome.exe'))) {
        if (Test-Path -LiteralPath $path) { return $path }
    }
    return $null
}
function Read-State {
    if (Test-Path -LiteralPath $script:StateFile) { return Get-Content -LiteralPath $script:StateFile -Raw | ConvertFrom-Json }
    return $null
}
function Write-State($Value) {
    $temporary = $script:StateFile + '.tmp'
    $Value | ConvertTo-Json | Set-Content -LiteralPath $temporary -Encoding UTF8
    Move-Item -LiteralPath $temporary -Destination $script:StateFile -Force
}
function Ensure-Wsl {
    if (-not (Test-Path -LiteralPath $script:Wsl)) { throw 'WSL is unavailable. Install current Windows updates, then run Setup again.' }
    & $script:Wsl --status *> $null
    if ($LASTEXITCODE -eq 0) { return }
    Notice 'Windows needs WSL 2. Approve the administrator prompt. If Windows requests a restart, restart manually and open DocSync Kho again.'
    $process = Start-Process -FilePath $script:Wsl -ArgumentList '--install --no-distribution --no-launch' -Verb RunAs -Wait -PassThru
    if ($process.ExitCode -notin @(0, 3010)) { throw ('WSL installation did not complete: ' + $process.ExitCode) }
    & $script:Wsl --status *> $null
    if ($LASTEXITCODE -ne 0) { throw 'WSL installation needs a Windows restart. Restart, then open DocSync Kho to continue.' }
}
function Install-Runtime {
    $architecture = if ($env:PROCESSOR_ARCHITEW6432) { $env:PROCESSOR_ARCHITEW6432 } else { $env:PROCESSOR_ARCHITECTURE }
    if ($architecture -ne 'AMD64') { throw 'This installer currently supports Windows x64 only.' }
    Ensure-Wsl
    New-Item -ItemType Directory -Path $script:DataRoot -Force | Out-Null
    $state = Read-State
    if ($null -eq $state) {
        $state = [pscustomobject]@{ installationId = [guid]::NewGuid().ToString('N'); created = $false; configured = $false }
        Write-State $state
    }
    $distros = Invoke-Wsl -Arguments @('--list','--quiet')
    $exists = @($distros -split '\r?\n' | ForEach-Object { $_.Trim() }) -contains $script:Distro
    if ($exists) {
        $owner = Invoke-Wsl -Arguments @('-d',$script:Distro,'-u','root','--exec','/bin/cat','/etc/docsync-warehouse-owned')
        if ($owner -ne $state.installationId) { throw 'An unrelated DocSync-Warehouse instance already exists. It will not be changed.' }
    } else {
        $rootfs = Join-Path $script:DataRoot 'ubuntu-wsl-x64.rootfs.tar.gz'
        if (-not (Test-Path -LiteralPath $rootfs) -or (Get-FileHash -LiteralPath $rootfs -Algorithm SHA256).Hash.ToLowerInvariant() -ne $script:RootfsHash) {
            Write-Host 'Downloading the official Ubuntu WSL runtime (about 340 MB)...'
            [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
            $client = New-Object Net.WebClient
            try { $client.DownloadFile($script:RootfsUrl, $rootfs + '.part') } finally { $client.Dispose() }
            if ((Get-FileHash -LiteralPath ($rootfs + '.part') -Algorithm SHA256).Hash.ToLowerInvariant() -ne $script:RootfsHash) { throw 'Ubuntu runtime SHA-256 verification failed. Nothing was imported.' }
            Move-Item -LiteralPath ($rootfs + '.part') -Destination $rootfs -Force
        }
        New-Item -ItemType Directory -Path $script:RuntimeRoot -Force | Out-Null
        Invoke-Wsl -Arguments @('--import',$script:Distro,$script:RuntimeRoot,$rootfs,'--version','2') | Out-Null
        $state.created = $true
        Write-State $state
        # Mark only the newly imported dedicated instance. Never edit another distribution.
        Invoke-Wsl -Arguments @('-d',$script:Distro,'-u','root','--exec','/bin/sh',(To-LinuxPath (Join-Path $script:InstallRoot 'bootstrap-wsl.sh')),'--claim',$state.installationId) | Out-Null
    }
    $folders = Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders'
    $downloadsValue = $folders.PSObject.Properties['{374DE290-123F-4565-9164-39C4925E467B}']
    $downloads = if ($null -ne $downloadsValue) { [Environment]::ExpandEnvironmentVariables([string]$downloadsValue.Value) } else { Join-Path $env:USERPROFILE 'Downloads' }
    New-Item -ItemType Directory -Path $downloads -Force | Out-Null
    $bootstrap = To-LinuxPath (Join-Path $script:InstallRoot 'bootstrap-wsl.sh')
    $bundle = To-LinuxPath (Join-Path $script:InstallRoot 'DocSync-Ubuntu.tar.gz')
    Invoke-Wsl -Arguments @('-d',$script:Distro,'-u','root','--exec','/bin/sh',$bootstrap,$bundle,(To-LinuxPath $downloads),$state.installationId) | Write-Host
    Invoke-Wsl -Arguments @('--terminate',$script:Distro) | Out-Null
    $state.configured = $true
    Write-State $state
}
function Start-Runtime {
    # An existing healthy local app on this port is not automatically assumed to be our instance.
    $owned = Read-State
    if ($null -eq $owned -or -not $owned.configured) { Install-Runtime }
    $owner = Invoke-Wsl -Arguments @('-d',$script:Distro,'-u','root','--exec','/bin/cat','/etc/docsync-warehouse-owned')
    $owned = Read-State
    if ($owner -ne $owned.installationId) { throw 'WSL ownership check failed. No services were changed.' }
    $mutex = New-Object Threading.Mutex($false, 'Local\DocSyncWarehouseLauncher')
    if (-not $mutex.WaitOne(0)) { $mutex.Dispose(); return }
    try {
        $pidFile = Join-Path $script:DataRoot 'keepalive.pid'
        $running = $false
        if (Test-Path -LiteralPath $pidFile) {
            $keepaliveId = 0
            if ([int]::TryParse((Get-Content -LiteralPath $pidFile -Raw).Trim(), [ref]$keepaliveId)) {
                $candidate = Get-CimInstance Win32_Process -Filter "ProcessId = $keepaliveId" -ErrorAction SilentlyContinue
                $running = $null -ne $candidate -and $candidate.Name -eq 'wsl.exe' -and $candidate.CommandLine.Contains('/usr/local/lib/docsync-warehouse/start.sh') -and $candidate.CommandLine.Contains($script:Distro)
            }
        }
        if (-not $running) {
            $process = Start-Process -FilePath $script:Wsl -ArgumentList @('-d',$script:Distro,'-u','root','--exec','/bin/sh','/usr/local/lib/docsync-warehouse/start.sh') -WindowStyle Hidden -PassThru
            $process.Id | Set-Content -LiteralPath $pidFile -Encoding ASCII
        }
    } finally { $mutex.ReleaseMutex(); $mutex.Dispose() }
    for ($i=0; $i -lt 60; $i++) {
        try {
            $status = Invoke-RestMethod -Uri 'http://127.0.0.1:8787/api/status' -TimeoutSec 2
            if ($status.instanceId -eq $owned.installationId) { return }
        } catch { }
        Start-Sleep -Milliseconds 500
    }
    throw 'DocSync did not become ready. Open the setup log or check WSL/systemd. Existing data was preserved.'
}

try {
    New-Item -ItemType Directory -Path $DataRoot -Force | Out-Null
    if ($ConnectBrowser) {
        Start-Process explorer.exe -ArgumentList ('"' + (Join-Path $InstallRoot 'chrome-extension\docsync-sources') + '"')
        $chrome = Get-Chrome
        if (-not $chrome) { Start-Process 'https://www.google.com/chrome/'; Notice 'Install Google Chrome, then open Connect Chrome Profile again.'; exit 1 }
        Start-Process -FilePath $chrome -ArgumentList 'chrome://extensions'
        Notice 'In each Chrome Profile: enable Developer mode, choose Load unpacked, and select the extension folder just opened. Then reload DocSync Sources.'
        exit 0
    }
    if ($Setup) { Install-Runtime }
    Start-Runtime
    if (-not $Background) {
        $chrome = Get-Chrome
        if ($chrome) { Start-Process -FilePath $chrome -ArgumentList ('--app=' + $AppUrl) } else { Start-Process $AppUrl }
    }
    exit 0
} catch {
    # Diagnostics are local; no browser cookies, passwords or application credentials are included.
    $_.Exception.Message | Add-Content -LiteralPath (Join-Path $DataRoot 'setup-errors.log') -Encoding UTF8
    if (-not $Background) { Notice $_.Exception.Message }
    exit 1
}
