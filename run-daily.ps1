$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
Set-Location $PSScriptRoot

function Invoke-Step([string]$Label, [scriptblock]$Action) {
    Write-Host "[$(Get-Date -Format 'u')] $Label..."
    & $Action
}

Invoke-Step 'Syncing environment' { uv sync --frozen }
Invoke-Step 'Updating equities' { uv run DataGatherer/DataGatherer.py equities }
Invoke-Step 'Syncing environment' { uv run DataGatherer/DataGatherer.py yields }
Invoke-Step 'Syncing environment' { uv run DataGatherer/DataGatherer.py macro update }

Write-Host "[$(Get-Date -Format 'u')] Done."
