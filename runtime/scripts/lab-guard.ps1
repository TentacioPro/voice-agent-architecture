# Lab guard for run-lab.ps1: decides from `docker ps` rows whether the lab may start.
# Each row is "<container name>`t<image>`t<compose project>".
# Returns a refusal message, or $null when the lab may start.
#
# The lab refuses while its own stack runs (another session's run), and while any other LiveKit stack runs on this
# host: a second LiveKit server competes for CPU and UDP media, and the Layer 1 four-room case has failed only with
# one running (E026). The message names the stack and the command that stops it.

function Get-LabConflict {
    param([string[]] $Rows)
    $others = [ordered]@{}
    foreach ($row in $Rows) {
        if (-not $row) { continue }
        $name, $image, $project = $row -split "`t"
        if ($project -eq 'voice-layer12') {
            return 'Lab in use: the voice-layer12 stack is already running, probably for another session. Wait for that run to finish. If no other run is active, stop the stale stack with: docker compose -p voice-layer12 down'
        }
        if ($image -match '^(docker\.io/)?livekit/') {
            $key = if ($project) { $project } else { $name }
            if (-not $others.Contains($key)) { $others[$key] = @() }
            $others[$key] += "$name ($image)"
        }
    }
    if ($others.Count -eq 0) { return $null }
    $lines = foreach ($key in $others.Keys) {
        $containers = $others[$key] -join ', '
        $isProject = $Rows | Where-Object { ($_ -split "`t")[2] -eq $key } | Select-Object -First 1
        if ($isProject) {
            "  - compose project '$key': $containers. Stop it with: docker compose -p $key stop (start it again afterwards with: docker compose -p $key start)"
        } else {
            "  - container '$key': $containers. Stop it with: docker stop $key"
        }
    }
    return "Another LiveKit stack is running on this host, so lab timings would not be comparable:`n" + ($lines -join "`n") + "`nStop it, or ask its owner first, then run the lab again."
}
