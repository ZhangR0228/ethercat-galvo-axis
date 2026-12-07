param([Parameter(Mandatory)][string]$Message)
$ErrorActionPreference = 'Stop'
$repoRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..'))
& git -C $repoRoot add --all
if ($LASTEXITCODE -ne 0) { throw 'Git staging failed.' }
& git -C $repoRoot diff --cached --quiet
if ($LASTEXITCODE -eq 0) { Write-Host 'No changes to commit.'; exit 0 }
& git -C $repoRoot commit -m $Message
if ($LASTEXITCODE -ne 0) { throw 'Git commit failed.' }
& git -C $repoRoot log -1 --oneline
