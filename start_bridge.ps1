param(
    [int]$GamePid = 0,
    [string]$Python = '',
    [switch]$NoPause
)

# One-click launcher for the Sakura no Uta (Steam 10th) text-hook bridge.
#
# Usage:
#   1. Start the game (sakuranouta.exe)
#   2. Double-click start_bridge.cmd  (or run this script)
#   3. The script finds the game PID, checks the bridge on 127.0.0.1:2333,
#      and starts it if needed. A hidden detached process serves the WS stream.
#
# Options:
#   -GamePid <pid>     use this game PID instead of auto-detecting sakuranouta.exe
#   -Python <path>     use this python.exe (must have aiohttp installed)
#   -NoPause           accepted for start_bridge.cmd; do not pause on failure
#
# Exit codes: 0 = ready or already running for the current game; 1 = failed.

$ErrorActionPreference = 'Stop'
$dir = Split-Path -Parent $MyInvocation.MyCommand.Path
$bridgeScript = Join-Path $dir 'textractor_ws_bridge.py'
$cliPath = Join-Path $dir 'Textractor_260801\x64\TextractorCLI.exe'
$dllPath = Join-Path $dir 'Textractor_260801\x64\texthook.dll'
$base = 'http://127.0.0.1:2333'
$healthUrl = "$base/health"

function Test-PythonCandidate {
    # The game is x64 and the injector borrows this Python's kernel32, so
    # only 64-bit Python 3.10+ works. Also reject the Microsoft Store
    # placeholder stub (WindowsApps\python.exe), which just opens the Store.
    param([string]$Exe, [string[]]$PyArgs)
    if (-not $Exe -or $Exe -match '\\WindowsApps\\') { return $false }
    try {
        # Quote-free on purpose: Windows PowerShell 5.1 and PowerShell 7 pass
        # embedded double quotes to native programs differently, so a probe
        # containing "P" / "%d.%d" breaks when the script is run directly under
        # pwsh. chr(80) is "P" and chr(46) is "."; there is nothing to escape.
        $probe = @($PyArgs) + @('-c', 'import struct,sys;print(struct.calcsize(chr(80))*8);print(str(sys.version_info[0])+chr(46)+str(sys.version_info[1]))')
        $out = @(& $Exe @probe 2>$null)
        if ($LASTEXITCODE -ne 0 -or $out.Count -lt 2) { return $false }
        if ([int]$out[0] -ne 64) { return $false }
        $ver = $out[1] -split '\.'
        return ([int]$ver[0] -gt 3) -or ([int]$ver[0] -eq 3 -and [int]$ver[1] -ge 10)
    } catch {
        return $false
    }
}

function Resolve-Python {
    param([string]$Explicit)
    if ($Explicit) {
        if (-not (Test-Path -LiteralPath $Explicit)) { throw "Python not found: $Explicit" }
        $exe = (Resolve-Path -LiteralPath $Explicit).Path
        if (-not (Test-PythonCandidate $exe @())) {
            throw "Python at $exe is not usable: need 64-bit Python 3.10+ (not the Microsoft Store stub). The game is x64, so 32-bit Python cannot inject the hook."
        }
        return @{ Exe = $exe; Args = @() }
    }
    $localVenv = Join-Path $dir '.venv\Scripts\python.exe'
    if (Test-Path -LiteralPath $localVenv) {
        if (Test-PythonCandidate $localVenv @()) { return @{ Exe = $localVenv; Args = @() } }
        throw "The .venv Python is not 64-bit Python 3.10+. Recreate it with 64-bit Python, or pass -Python <path-to-python.exe>."
    }
    foreach ($name in @('python', 'python3')) {
        foreach ($cmd in @(Get-Command $name -All -ErrorAction SilentlyContinue)) {
            if (Test-PythonCandidate $cmd.Source @()) { return @{ Exe = $cmd.Source; Args = @() } }
        }
    }
    $py = Get-Command py -ErrorAction SilentlyContinue
    if ($py) {
        foreach ($pyArgs in @(@('-3-64'), @('-3'))) {
            if (Test-PythonCandidate $py.Source $pyArgs) { return @{ Exe = $py.Source; Args = $pyArgs } }
        }
    }
    throw '64-bit Python 3.10+ not found (32-bit Python and the Microsoft Store stub do not work). Install 64-bit Python, run "pip install aiohttp", or pass -Python <path-to-python.exe>.'
}

function Invoke-Python {
    param($Py, [string[]]$ScriptArgs)
    $all = @($Py.Args) + @($ScriptArgs)
    & $Py.Exe @all
    return $LASTEXITCODE
}

function Get-BridgeHealth {
    try {
        return Invoke-RestMethod -Uri $healthUrl -Method Get -TimeoutSec 3
    } catch {
        return $null
    }
}

function Show-BridgeWarnings {
    param($Health)
    if (-not $Health) { return }
    $warnings = @($Health.warnings | Where-Object { $_ })
    if ($warnings.Count -eq 0) { return }
    Write-Host 'Bridge warning(s):'
    foreach ($warning in $warnings) { Write-Host ("  {0}" -f $warning) }
}

function Test-PortInUse {
    # Plain TCP connect: Get-NetTCPConnection uses WMI on some machines and can
    # hang. A listener that is not our bridge makes /health fail, so test the
    # port directly to explain it before spending 45 s waiting for a timeout.
    param([string]$HostName = '127.0.0.1', [int]$Port = 2333, [int]$TimeoutMs = 600)
    $client = New-Object System.Net.Sockets.TcpClient
    try {
        $iar = $client.BeginConnect($HostName, $Port, $null, $null)
        if (-not $iar.AsyncWaitHandle.WaitOne($TimeoutMs)) { return $false }
        $client.EndConnect($iar)
        return $true
    } catch {
        return $false
    } finally {
        $client.Close()
    }
}

function Read-NewLog([string]$path, [long]$offset) {
    if (-not (Test-Path -LiteralPath $path)) { return '' }
    try {
        $fs = [System.IO.File]::Open($path, 'Open', 'Read', 'ReadWrite')
        try {
            $fs.Seek($offset, 'Begin') | Out-Null
            $sr = New-Object System.IO.StreamReader($fs, [System.Text.Encoding]::UTF8)
            $txt = $sr.ReadToEnd()
            $sr.Dispose()
            return $txt
        } finally {
            $fs.Close()
        }
    } catch {
        return ''
    }
}

# 0) Check vendored Textractor build
if (-not ((Test-Path -LiteralPath $cliPath) -and (Test-Path -LiteralPath $dllPath))) {
    Write-Host 'Textractor_260801/x64 is missing. Run fetch_textractor.ps1 first (it downloads the verified build).'
    exit 1
}

# 1) Find the game PID
if ($GamePid -le 0) {
    $games = @(Get-Process -Name 'sakuranouta' -ErrorAction SilentlyContinue)
    if ($games.Count -eq 0) {
        Write-Host 'Sakura no Uta is not running (sakuranouta.exe not found). Start the game first, then run this script again.'
        exit 1
    }
    if ($games.Count -gt 1) {
        Write-Host 'Several sakuranouta.exe processes were found; keep only one or pass -GamePid:'
        $games | ForEach-Object { Write-Host ("  PID {0}  {1}" -f $_.Id, $_.MainWindowTitle) }
        exit 1
    }
    $GamePid = $games[0].Id
}
try {
    $game = Get-Process -Id $GamePid -ErrorAction Stop
    if ($game.ProcessName -ne 'sakuranouta') {
        Write-Host ("PID {0} is {1}, not sakuranouta.exe. Refusing to inject into the wrong process." -f $GamePid, $game.ProcessName)
        exit 1
    }
    Write-Host ("Game: {0}  PID {1}  {2}" -f $game.ProcessName, $GamePid, $game.MainWindowTitle)
} catch {
    Write-Host ("No running process with PID {0}." -f $GamePid)
    exit 1
}

# 2) Already running for this game?
$h = Get-BridgeHealth
if ($h) {
    if ($h.service -ne 'sakura-no-uta-steam-hook-bridge') {
        Write-Host 'Port 2333 is already in use by something that is not this bridge (no matching service marker in /health).'
        Write-Host 'Not sending it /shutdown. Close that program (or an old pre-update bridge) manually and retry.'
        exit 1
    }
    if ($h.pid -eq $GamePid -and $h.cliRunning) {
        Write-Host ("Bridge is already running for this game (PID {0}, clients={1}, messages={2})." -f $h.pid, $h.clients, $h.messages)
        Write-Host 'Nothing to do - keep playing.'
        Show-BridgeWarnings $h
        exit 0
    }
    Write-Host ("Stopping old bridge (bound to PID {0})..." -f $h.pid)
    try { Invoke-RestMethod -Uri "$base/shutdown" -Method Post -TimeoutSec 5 | Out-Null } catch { }
    $deadline = (Get-Date).AddSeconds(15)
    while ((Get-Date) -lt $deadline) {
        Start-Sleep -Milliseconds 500
        if (-not (Get-BridgeHealth)) { break }
    }
    if (Get-BridgeHealth) {
        Write-Host 'The old bridge did not stop within 15 s (port 2333 is still in use). Close it manually and retry.'
        exit 1
    }
    # /health can stop answering a moment before the old listener actually
    # closes its socket. Give the port a short grace period so the TCP
    # pre-check below does not mistake the closing old bridge for another
    # program (the previous one-shot probe could report a false conflict).
    $portDeadline = (Get-Date).AddSeconds(5)
    $portFree = $false
    while ((Get-Date) -lt $portDeadline) {
        if (-not (Test-PortInUse -HostName '127.0.0.1' -Port 2333 -TimeoutMs 500)) {
            $portFree = $true
            break
        }
        Start-Sleep -Milliseconds 250
    }
    if (-not $portFree) {
        Write-Host 'The old bridge stopped answering /health, but port 2333 is still open. Close it manually and retry.'
        exit 1
    }
}

# 2b) Something else on 2333? No /health, but the port refuses to be freed:
# the bridge would fail at bind and the launcher would only see a timeout.
if (Test-PortInUse -HostName '127.0.0.1' -Port 2333 -TimeoutMs 600) {
    Write-Host 'Port 2333 is already in use by another program (it is not this bridge: /health gave no bridge service marker).'
    Write-Host 'Close that program (or the old bridge) and run this script again.'
    exit 1
}

# 3) Resolve Python and check aiohttp
try {
    $py = Resolve-Python $Python
} catch {
    Write-Host $_.Exception.Message
    exit 1
}
$rc = 0
# Only locate aiohttp here; do not import it. Importing aiohttp calls
# platform.system() -> WMI, which can hang on some Windows machines. The
# bridge patches platform before importing aiohttp itself. The chr(...) spelling
# keeps the command quote-free for the same PS 5.1/7 reason as the probe above.
try {
    $rc = Invoke-Python $py @('-c', 'import importlib.util,sys;sys.exit(0 if importlib.util.find_spec(chr(97)+chr(105)+chr(111)+chr(104)+chr(116)+chr(116)+chr(112)) else 1)')
} catch {
    $rc = 1
}
if ($rc -ne 0) {
    Write-Host 'Python is missing the aiohttp package. Install it with:'
    Write-Host ("  `"{0}`" -m pip install aiohttp" -f $py.Exe)
    exit 1
}

# 4) Start the bridge as a hidden detached process
$log = Join-Path $dir ("textractor_ws_bridge_{0}.log" -f $GamePid)
$offset = 0L
if (Test-Path -LiteralPath $log) { $offset = (Get-Item -LiteralPath $log).Length }
$env:PYTHONIOENCODING = 'utf-8'
# Quote every argument: Start-Process joins ArgumentList with spaces, so an
# unquoted bridge path breaks when the repo lives under a folder with spaces.
$argList = (@($py.Args) + @($bridgeScript, "$GamePid") | ForEach-Object {
    '"' + ($_ -replace '"', '\"') + '"'
}) -join ' '
Write-Host 'Starting bridge...'
Start-Process -FilePath $py.Exe -ArgumentList $argList -WorkingDirectory $dir -WindowStyle Hidden | Out-Null

$deadline = (Get-Date).AddSeconds(45)
$ready = $false
$h = $null
while ((Get-Date) -lt $deadline) {
    Start-Sleep -Milliseconds 800
    if (Test-Path -LiteralPath $log) {
        # The bridge rotates its log at 5 MB; if that happened since the last
        # poll the file is now shorter than the saved offset.
        if ((Get-Item -LiteralPath $log).Length -lt $offset) { $offset = 0L }
    }
    $h = Get-BridgeHealth
    if ($h -and $h.pid -eq $GamePid -and $h.cliRunning) {
        if ((Read-NewLog $log $offset) -match 'injector exit=0') {
            $ready = $true
            break
        }
    }
}
if ($ready) {
    Write-Host ("Bridge is ready: PID {0}, ws://127.0.0.1:2333/api/ws/text/origin, clients={1}" -f $h.pid, $h.clients)
    Write-Host 'Keep playing. If your frontend has not connected yet, connect it to the WS URL above.'
    Show-BridgeWarnings $h
    exit 0
}
Write-Host 'Bridge did not become ready within 45 s. Last lines of the log:'
if (Test-Path -LiteralPath $log) {
    Get-Content -LiteralPath $log -Tail 10 -Encoding UTF8 | ForEach-Object { Write-Host "  $_" }
}
Write-Host ("Full log: {0}" -f $log)
exit 1
