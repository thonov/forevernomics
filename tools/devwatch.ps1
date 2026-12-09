# Developer watcher for the M1 in-game checklist: installs the junctions, runs
# `gen_data.py outdated` once at start (report only), and re-runs
# `gen_data.py ingest` whenever the game saves its SavedVariables.
# Runs on Windows PowerShell 5.1 and PowerShell 7.
param(
    [string]$Game,
    [switch]$Once,
    [switch]$Install,
    [string]$Python = 'py'
)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent (Split-Path -Parent $PSCommandPath)
$SettingsFile = Join-Path $Root 'tools\.local\devwatch.json'

function Fail([string]$msg) {
    [Console]::Error.WriteLine($msg)
    exit 2
}

if (-not $Game -and (Test-Path -LiteralPath $SettingsFile)) {
    $saved = Get-Content -LiteralPath $SettingsFile -Raw | ConvertFrom-Json
    $Game = $saved.game
    $fromSettings = $true
}
if (-not $Game) { Fail 'devwatch: give -Game "<Forever client folder>" once' }

if (-not (Test-Path -LiteralPath (Join-Path $Game 'WTF'))) { Fail "devwatch: no WTF folder in $Game" }
if (-not (Test-Path -LiteralPath (Join-Path $Game 'Interface\AddOns'))) { Fail "devwatch: no Interface\AddOns folder in $Game" }
$Game = (Resolve-Path -LiteralPath $Game).ProviderPath
$Wtf = Join-Path $Game 'WTF'
$AddOns = Join-Path $Game 'Interface\AddOns'

if (-not $fromSettings) {
    $dir = Split-Path -Parent $SettingsFile
    if (-not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Force $dir | Out-Null }
    $json = ConvertTo-Json @{ game = $Game }
    [IO.File]::WriteAllText($SettingsFile, $json + "`n", (New-Object Text.UTF8Encoding($false)))
}

if ($Install) {
    $links = @(
        @{ Link = (Join-Path $AddOns 'Forevernomics'); Target = $Root },
        @{ Link = (Join-Path $AddOns '!ForevernomicsDev'); Target = (Join-Path $Root 'dev\!ForevernomicsDev') }
    )
    $bad = $false
    foreach ($l in $links) {
        $item = Get-Item -LiteralPath $l.Link -Force -ErrorAction SilentlyContinue
        if ($item) {
            $tgt = $null
            if ($item.LinkType -eq 'Junction' -and $item.Target) { $tgt = @($item.Target)[0] }
            if ($tgt -and ($tgt.TrimEnd('\') -ieq $l.Target.TrimEnd('\'))) {
                Write-Host "ok: $($l.Link) -> $($l.Target)"
                # The folder's name on disk (Get-Item echoes the case it was given).
                $leaf = Split-Path -Leaf $l.Link
                $onDisk = Get-ChildItem -LiteralPath $AddOns -Force -ErrorAction SilentlyContinue |
                    Where-Object { $_.Name -ieq $leaf } | Select-Object -First 1
                if ($onDisk -and $onDisk.Name -cne $leaf) {
                    Write-Host "warning: $($onDisk.FullName) is named '$($onDisk.Name)', not '$leaf'; it works, but rename it to '$leaf' to match the addon"
                }
            } else {
                [Console]::Error.WriteLine("devwatch: $($l.Link) exists and is not a junction to $($l.Target); nothing changed")
                $bad = $true
            }
        }
    }
    if ($bad) { exit 2 }
    foreach ($l in $links) {
        if (-not (Get-Item -LiteralPath $l.Link -Force -ErrorAction SilentlyContinue)) {
            $answer = Read-Host "Create junction $($l.Link) -> $($l.Target)? [y/N]"
            if ($answer -eq 'y') {
                New-Item -ItemType Junction -Path $l.Link -Target $l.Target | Out-Null
                Write-Host "created $($l.Link)"
            }
        }
    }
    exit 0
}

function Invoke-Ingest {
    Push-Location $Root
    try {
        try {
            & $Python (Join-Path $Root 'tools\gen_data.py') ingest --wtf $Wtf --milestone m1 | Out-Host
            $code = $LASTEXITCODE
        } catch {
            Write-Host "devwatch: cannot run ${Python}: $($_.Exception.Message)"
            $code = 1
        }
    } finally {
        Pop-Location
    }
    if ($code -eq 3) {
        [Console]::Beep(880, 300)
        [Console]::Beep(880, 300)
    } elseif ($code -eq 1) {
        [Console]::Beep(440, 500)
    }
    return $code
}

function Get-Newest {
    $newest = [DateTime]::MinValue
    $acc = Join-Path $Wtf 'Account'
    if (Test-Path -LiteralPath $acc) {
        $files = Get-ChildItem -LiteralPath $acc -Recurse -File -ErrorAction SilentlyContinue |
            Where-Object { $_.Name -eq 'Forevernomics.lua' -or $_.Name -eq '!ForevernomicsDev.lua' } |
            Where-Object { $_.Directory.Name -eq 'SavedVariables' }
        foreach ($f in $files) {
            if ($f.LastWriteTimeUtc -gt $newest) { $newest = $f.LastWriteTimeUtc }
        }
    }
    return $newest
}

# Start-up check for a newer Forever client build or changed upstream files. It only reports: whatever it
# returns (0 up to date, 4 something to do, 1 the check failed), devwatch goes on to ingest.
function Invoke-Outdated {
    Write-Host 'devwatch: checking for a newer client build and changed upstream files (needs network; when offline this can take up to a minute)...'
    Push-Location $Root
    try {
        try {
            # stdout only: with ErrorActionPreference Stop, redirected stderr would throw on Windows PowerShell
            $out = @(& $Python (Join-Path $Root 'tools\gen_data.py') outdated)
            $oc = $LASTEXITCODE
        } catch {
            $out = @("devwatch: cannot run ${Python}: $($_.Exception.Message)")
            $oc = 1
        }
    } finally {
        Pop-Location
    }
    if ($oc -eq 4) {
        foreach ($line in $out) { Write-Host $line -ForegroundColor Yellow }
        try { [Console]::Beep(660, 300) } catch { }
    } elseif ($oc -eq 0) {
        foreach ($line in $out) { Write-Host $line }
    } else {
        foreach ($line in $out) { Write-Host $line -ForegroundColor DarkGray }
        Write-Host 'devwatch: the outdated check did not finish; going on with ingest' -ForegroundColor DarkGray
    }
}

try { [Console]::OutputEncoding = New-Object Text.UTF8Encoding($false) } catch { }

try { Invoke-Outdated } catch { Write-Host "devwatch: outdated check skipped: $($_.Exception.Message)" -ForegroundColor DarkGray }

$lastSeen = Get-Newest
$code = Invoke-Ingest
if ($Once) { exit $code }

Write-Host "devwatch: watching $Wtf (Ctrl+C stops)"
while ($true) {
    Start-Sleep -Seconds 1
    $newest = Get-Newest
    if ($newest -gt $lastSeen) {
        if (((Get-Date).ToUniversalTime() - $newest).TotalSeconds -ge 2) {
            $lastSeen = $newest
            $code = Invoke-Ingest
        }
    }
}
