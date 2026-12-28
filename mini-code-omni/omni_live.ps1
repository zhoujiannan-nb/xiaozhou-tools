# Start the MiniCode Omni session agent client on its dedicated port 7501 with
# an isolated MINICODE_HOME, plus the local computer-use engine (port 9022).
#
# 2026-12-28: the old gpu8 sidecar/vLLM is gone.  The default topology is now:
#   /omni page (:7501) -> engine (:9022) -> WS -> sidecar on mll3 (:9011)
#   sidecar (mll3) -> Strata Qwen4-35B-A3B (:8080)
# Both mll3 ports are reached through an SSH local-forward started here:
#   ssh -N -L 9011:127.0.0.1:9011 -L 18080:127.0.0.1:8080 mll3
# Override with -Sidecar / -ModelUrl / -SshHost / -NoTunnel (or the matching
# OMNI_* environment variables).  The legacy /live/* path and the original
# MiniCode chat session use OMNI_BASE_URL (the 18080 model tunnel).
# Port 7500 is left alone: it belongs to the separately running main branch.
# Never kills an unknown process already listening on the requested port.
param(
  [int]$Port = 7501,
  [int]$EnginePort = 9022,
  [int]$TunnelPort = 18080,
  [string]$Remote = "127.0.0.1:8080",
  [int]$SidecarTunnelPort = 9011,
  [string]$SidecarRemote = "127.0.0.1:9011",
  [string]$SshHost = "mll3",
  [string]$Sidecar = "http://127.0.0.1:9011",
  [string]$ModelUrl = "http://127.0.0.1:18080/v1",
  [string]$Model = "qwen4-35b-a3b",
  [string]$ApiKey = "sk-mll3-qwen4-20261228",
  [int]$ContextWindow = 65536,
  [switch]$NoTunnel,
  [string]$Exe = "$PSScriptRoot\build\omni\mini_code_omni.exe",
  [string]$Home2 = "$PSScriptRoot\build\omni\home7501",
  [string]$EngineDir = "$PSScriptRoot\examples\plugins\computer-use",
  # Run the isolated Chrome headless: no visible window / flicker and no focus
  # stealing on the user's desktop.  Needed for real-time 3D sim control: a
  # visible but covered window gets its rAF throttled by Chromium.
  [switch]$Headless
)
$ErrorActionPreference = "Stop"

function Test-Url([string]$url, [string]$apiKey = "", [int]$timeoutSec = 3) {
  try {
    $headers = @{}
    if ($apiKey) { $headers["Authorization"] = "Bearer $apiKey" }
    $r = Invoke-WebRequest -Uri $url -TimeoutSec $timeoutSec -UseBasicParsing -Headers $headers
    return $r.StatusCode -eq 200
  } catch { return $false }
}

function Test-Sidecar() {
  try {
    $r = Invoke-WebRequest -Uri ($Sidecar.TrimEnd("/") + "/health") -TimeoutSec 3 -UseBasicParsing
    return ($r.StatusCode -eq 200 -and $r.Content -match '"ok"\s*:\s*true')
  } catch { return $false }
}

function Test-Model() {
  return (Test-Url ($ModelUrl.TrimEnd("/") + "/models") $ApiKey 4)
}

function Get-PortOwner([int]$p) {
  try {
    $c = Get-NetTCPConnection -State Listen -LocalPort $p -ErrorAction Stop | Select-Object -First 1
    if (-not $c) { return $null }
    return (Get-CimInstance Win32_Process -Filter "ProcessId=$($c.OwningProcess)" -ErrorAction Stop)
  } catch { return $null }
}

function Test-LocalUrl([string]$url, [string]$pattern) {
  return ($url.TrimEnd("/") -match $pattern)
}

# Launch ssh detached through WMI (not a child of this shell): it survives the
# calling terminal and does not keep the caller's stdout pipe open.
function Start-DetachedSsh([string[]]$sshArgs) {
  $sshExe = (Get-Command ssh.exe -ErrorAction SilentlyContinue).Source
  if (-not $sshExe) { $sshExe = "ssh.exe" }
  $argLine = ($sshArgs | ForEach-Object { if ($_ -match '\s') { '"' + $_ + '"' } else { $_ } }) -join " "
  $logDir = Join-Path $PSScriptRoot "build\omni\logs"
  New-Item -ItemType Directory -Force -Path $logDir | Out-Null
  $log = Join-Path $logDir "tunnel-mll3.log"
  $inner = 'cmd.exe /c ""' + $sshExe + '" ' + $argLine + ' 2>>"' + $log + '" >>"' + $log + '.out""'
  return (Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{ CommandLine = $inner })
}

$needBuild = -not (Test-Path $Exe)
if (-not $needBuild) {
  $newestSource = Get-ChildItem -Path $PSScriptRoot -Recurse -File -Include *.go,go.mod,go.sum |
    Sort-Object LastWriteTimeUtc -Descending | Select-Object -First 1
  if ($newestSource -and $newestSource.LastWriteTimeUtc -gt (Get-Item $Exe).LastWriteTimeUtc) {
    $needBuild = $true
  }
}
if ($needBuild) {
  Write-Host "building omni binary..."
  Push-Location $PSScriptRoot
  New-Item -ItemType Directory -Force -Path (Split-Path $Exe) | Out-Null
  try {
    go build -o $Exe .
    if ($LASTEXITCODE -ne 0) { throw "go build failed" }
  } finally { Pop-Location }
}

# If the requested port is occupied, it must already be our new session UI.
# In particular, never touch the main branch's separately running 7500 instance.
$listener = Get-PortOwner $Port
if ($listener) {
  $pageOk = $false
  try {
    $r = Invoke-WebRequest -Uri "http://127.0.0.1:$Port/omni" -TimeoutSec 3 -UseBasicParsing
    $pageOk = ($r.StatusCode -eq 200 -and $r.Content -match 'api/omni/session/state')
  } catch {}
  if (-not $pageOk) {
    Write-Host ("Port {0} is occupied by another program: PID {1} {2}" -f $Port, $listener.ProcessId, $listener.Name)
    Write-Host "It is not the new Omni session instance. Close it first; this script does not kill unknown processes."
    exit 1
  }
  Write-Host "New Omni session UI is already running: http://127.0.0.1:$Port/omni"
  exit 0
}
New-Item -ItemType Directory -Force -Path $Home2 | Out-Null

# --- SSH tunnel to mll3 (sidecar :9011 and Strata :8080) -------------------
if (-not $NoTunnel) {
  $sidecarNeedsTunnel = (Test-LocalUrl $Sidecar ('^http://(127\.0\.0\.1|localhost):' + $SidecarTunnelPort + '$'))
  $modelNeedsTunnel = (Test-LocalUrl $ModelUrl ('^http://(127\.0\.0\.1|localhost):' + $TunnelPort + '/v1$'))
  $want = @()
  if ($sidecarNeedsTunnel -and -not (Test-Sidecar)) {
    $want += "${SidecarTunnelPort}:${SidecarRemote}"
  }
  if ($modelNeedsTunnel -and -not (Test-Model)) {
    $want += "${TunnelPort}:${Remote}"
  }
  if ($want.Count -gt 0) {
    if (-not $SshHost) {
      Write-Host "[tunnel] sidecar/model not reachable and -SshHost is empty; skipping SSH tunnel."
    } else {
      $sshArgs = @("-o", "ExitOnForwardFailure=yes", "-o", "ServerAliveInterval=30",
                   "-o", "ServerAliveCountMax=3", "-o", "ConnectTimeout=10", "-N")
      foreach ($f in $want) { $sshArgs += @("-L", $f) }
      $sshArgs += $SshHost
      Write-Host ("[tunnel] starting ssh -N {0} {1}" -f (($want | ForEach-Object { "-L $_" }) -join " "), $SshHost)
      $r = Start-DetachedSsh $sshArgs
      if ($r.ReturnValue -ne 0) { Write-Host ("[tunnel] Win32_Process.Create failed: return={0}" -f $r.ReturnValue) }
      $t0 = Get-Date
      while (((Get-Date) - $t0).TotalSeconds -lt 12) {
        Start-Sleep -Milliseconds 500
        $okSide = (-not $sidecarNeedsTunnel) -or (Test-Sidecar)
        $okModel = (-not $modelNeedsTunnel) -or (Test-Model)
        if ($okSide -and $okModel) { break }
      }
    }
  }
}
if (Test-Sidecar) {
  Write-Host "[sidecar] $Sidecar online"
} else {
  Write-Host "[sidecar] $Sidecar NOT reachable. Start the mll3 sidecar (ssh $SshHost 'bash /root/omni-sidecar/start.sh') and check the tunnel."
}
if (Test-Model) {
  Write-Host "[model] $ModelUrl online (model=$Model)"
} else {
  Write-Host "[model] $ModelUrl NOT reachable (the /omni sidecar path does not need it; original chat/legacy path does)."
}

# isolated config: Qwen4-35B-A3B on mll3 Strata behind the model tunnel.
# Rewritten when missing or when it still points at the old gpu8 endpoint.
$cfgPath = Join-Path $Home2 "config.json"
$needWrite = $true
if (Test-Path $cfgPath) {
  try {
    $old = Get-Content -Raw -Encoding UTF8 $cfgPath | ConvertFrom-Json
    $m = $old.model
    if ($m -and ($m.base_url -eq $ModelUrl) -and ($m.model_name -eq $Model) -and ($m.api_key -eq $ApiKey) -and ($m.thinking -eq "disabled")) {
      $needWrite = $false
    }
  } catch { $needWrite = $true }
}
if ($needWrite) {
  $modelBlock = @{
    provider = "vllm"; base_url = $ModelUrl; api_key = $ApiKey
    model_name = $Model; max_tokens = 4096; context_window = $ContextWindow
    temperature = 0; top_p = 0; reserve_tokens = 0; thinking = "disabled"
  }
  $modelEntry = @{
    name = $Model; provider = "vllm"; base_url = $ModelUrl; api_key = $ApiKey
    model_name = $Model; max_tokens = 4096; context_window = $ContextWindow
    temperature = 0; top_p = 0; reserve_tokens = 0; thinking = "disabled"
  }
  @{
    plugin_repo = ""
    max_workers = 2
    web_port = $Port
    model = $modelBlock
    default_model = $Model
    models = @($modelEntry)
  } | ConvertTo-Json -Depth 6 | ForEach-Object { [System.IO.File]::WriteAllText($cfgPath, $_, (New-Object System.Text.UTF8Encoding($false))) }
  Write-Host "[config] wrote $cfgPath (model=$Model @ $ModelUrl)"
}

# shared model/engine env for the engine and the omni console
$env:OMNI_BASE_URL = $ModelUrl
$env:OMNI_ENGINE_URL = "http://127.0.0.1:$EnginePort"
$env:OMNI_MODEL = $Model
$env:OMNI_API_KEY = $ApiKey
$env:OMNI_SIDECAR = $Sidecar
# Isolated Chrome without a visible window (no flicker / no focus stealing);
# headless also keeps requestAnimationFrame at full speed in 3D pages.
if ($Headless) { $env:OMNI_BROWSER_HEADLESS = "1" }
else { Remove-Item Env:OMNI_BROWSER_HEADLESS -ErrorAction SilentlyContinue }

# 1) computer-use engine (HTTP JSON service on 9022)
if (-not (Test-Url "http://127.0.0.1:$EnginePort/health")) {
  Start-Process -WindowStyle Hidden -FilePath "python" -ArgumentList "engine.py","serve","--port","$EnginePort" -WorkingDirectory $EngineDir
  Start-Sleep -Seconds 2
}

# 2) omni session client (isolated home, dedicated port 7501)
$env:MINICODE_HOME = $Home2
Start-Process -WindowStyle Hidden -FilePath $Exe -ArgumentList "web","-p","$Port" -WorkingDirectory $PSScriptRoot
Start-Sleep -Seconds 3
Write-Host "Omni session client: http://127.0.0.1:$Port/omni  (engine :$EnginePort, sidecar $Sidecar, model $ModelUrl)"
