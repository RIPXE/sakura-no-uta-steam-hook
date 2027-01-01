param(
    [switch]$Force
)

# Downloads the verified Textractor build used by this hook:
#   Chenx221/Textractor (x221Mod, GPL-3.0) dev release -> Textractor_260801.zip
# It is not redistributed in this repository. The archive is checked against the
# SHA-256 that was verified locally and that is also published by the fork.
# If GitHub is unreachable, a ghproxy.net mirror is tried as a fallback;
# the pinned SHA-256 below is enforced for every source, mirror included.
#
# After extraction the repo expects:
#   <repo>\Textractor_260801\x64\TextractorCLI.exe
#   <repo>\Textractor_260801\x64\texthook.dll

$ErrorActionPreference = 'Stop'
$dir = Split-Path -Parent $MyInvocation.MyCommand.Path
$target = Join-Path $dir 'Textractor_260801'
$zip = Join-Path $dir 'Textractor_260801.zip'
$sha = '86346c71ba961e993b8b40419d8720204ccaf8fe20606bbd267eb765ba2ff2ef'
$urls = @(
    'https://github.com/Chenx221/Textractor/releases/download/dev/Textractor_260801.zip',
    'https://ghproxy.net/https://github.com/Chenx221/Textractor/releases/download/dev/Textractor_260801.zip'
)

function Test-Build {
    param([string]$Root)
    return (Test-Path -LiteralPath (Join-Path $Root 'x64\TextractorCLI.exe')) -and
           (Test-Path -LiteralPath (Join-Path $Root 'x64\texthook.dll'))
}

if ((Test-Build $target) -and -not $Force) {
    Write-Host 'Textractor_260801 is already present. Nothing to do (use -Force to re-download).'
    exit 0
}

$verified = $false
if ((Test-Path -LiteralPath $zip) -and -not $Force) {
    $h = (Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash
    if ($h -ieq $sha) {
        Write-Host 'Using existing Textractor_260801.zip (SHA-256 matches).'
        $verified = $true
    } else {
        Write-Host "Existing zip has a different SHA-256 ($h); re-downloading."
    }
}

if (-not $verified) {
    $ProgressPreference = 'SilentlyContinue'
    foreach ($u in $urls) {
        try {
            Write-Host ("Downloading {0} ..." -f $u)
            Invoke-WebRequest -Uri $u -OutFile $zip -UseBasicParsing -TimeoutSec 300
            $h = (Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash
            if ($h -ieq $sha) {
                Write-Host 'SHA-256 OK.'
                $verified = $true
                break
            }
            Write-Host ("SHA-256 mismatch: {0}" -f $h)
        } catch {
            Write-Host ("Download failed: {0}" -f $_.Exception.Message)
        }
    }
}

if (-not $verified) {
    Write-Host ''
    Write-Host 'Could not download a verified Textractor_260801.zip.'
    Write-Host 'Download it manually from the "dev" release of https://github.com/Chenx221/Textractor'
    Write-Host 'and place it next to this script as Textractor_260801.zip, then run this script again.'
    exit 1
}

if (Test-Path -LiteralPath $target) { Remove-Item -LiteralPath $target -Recurse -Force }
Expand-Archive -LiteralPath $zip -DestinationPath $target -Force

if (-not (Test-Build $target)) {
    # Some archives wrap everything in an extra top-level folder.
    $candidate = Get-ChildItem -LiteralPath $target -Directory -ErrorAction SilentlyContinue |
        Where-Object { Test-Build $_.FullName } | Select-Object -First 1
    if ($candidate) {
        $tmp = Join-Path $dir '_textractor_tmp'
        if (Test-Path -LiteralPath $tmp) { Remove-Item -LiteralPath $tmp -Recurse -Force }
        Move-Item -LiteralPath $candidate.FullName -Destination $tmp
        Remove-Item -LiteralPath $target -Recurse -Force
        Move-Item -LiteralPath $tmp -Destination $target
    }
}

if (-not (Test-Build $target)) {
    Write-Host ('Extraction finished but Textractor_260801\x64\TextractorCLI.exe / texthook.dll were not found under {0}.' -f $target)
    exit 1
}

Write-Host 'Textractor_260801 is ready.'
