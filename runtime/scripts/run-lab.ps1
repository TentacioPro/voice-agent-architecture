param(
    [string] $NodeIp,
    [string] $Browser = 'msedge',
    [ValidateSet('layer1', 'layer2', 'media', 'impair')]
    [string] $Gate = 'layer1'
)

$ErrorActionPreference = 'Stop'
if (-not $NodeIp) {
    $NodeIp = (Get-NetIPConfiguration | Where-Object {
        $_.IPv4DefaultGateway -and $_.IPv4Address
    } | Select-Object -First 1).IPv4Address.IPAddress
}
if (-not $NodeIp) {
    throw 'Pass the IPv4 address that the local browser can use for ICE with -NodeIp.'
}

# The lab uses fixed ports, so only one session can run it. Check before the try block below,
# because its cleanup tears the stack down and would stop another session's run.
$running = docker ps -q --filter 'label=com.docker.compose.project=voice-layer12'
if ($LASTEXITCODE -ne 0) { throw 'Docker is not reachable. Start Docker and try again.' }
if ($running) {
    throw 'Lab in use: the voice-layer12 stack is already running, probably for another session. Wait for that run to finish. If no other run is active, stop the stale stack with: docker compose -p voice-layer12 down'
}

$projectRoot = Split-Path -Parent $PSScriptRoot
$labSettings = @{
    VOICE_LAB_NODE_IP = $NodeIp
    VOICE_LAB_URL = 'ws://127.0.0.1:17880'
    VOICE_LAB_BROWSER = $Browser
    VOICE_LAB_SIP_ADDRESS = 'sip'
    VOICE_LAB_FAULT_CONTAINER = if ($Gate -eq 'impair') { 'voice-layer12-impair-1' } else { $null }
}
# The impair gate swaps in a per-connection UDP port range and the fault sidecar.
$composeFiles = @('-f', 'compose.yaml')
if ($Gate -eq 'impair') { $composeFiles += @('-f', 'compose.impair.yaml') }
$previousSettings = @{}
foreach ($name in $labSettings.Keys) {
    $previousSettings[$name] = [Environment]::GetEnvironmentVariable($name, 'Process')
    [Environment]::SetEnvironmentVariable($name, $labSettings[$name], 'Process')
}

Push-Location -LiteralPath $projectRoot
try {
    docker compose -p voice-layer12 @composeFiles up -d --wait --build
    if ($LASTEXITCODE -ne 0) { throw 'The isolated media stack failed to start.' }
    uv run --locked pytest -q -s -m $Gate
    if ($LASTEXITCODE -ne 0) { throw "The $Gate regression gate failed." }
}
finally {
    try {
        docker compose -p voice-layer12 @composeFiles down
    }
    finally {
        Pop-Location
        foreach ($name in $previousSettings.Keys) {
            [Environment]::SetEnvironmentVariable($name, $previousSettings[$name], 'Process')
        }
    }
}
