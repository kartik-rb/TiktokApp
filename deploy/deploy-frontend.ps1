param(
    [string]$Destination = 'C:\Apache24\htdocs\myapp'
)

$ErrorActionPreference = 'Stop'
$dist = Join-Path $PSScriptRoot '..\frontend\dist'

if (-not (Test-Path -LiteralPath (Join-Path $dist 'index.html') -PathType Leaf)) {
    throw "Frontend build output not found at '$dist'. Run the frontend build first."
}

New-Item -ItemType Directory -Path $Destination -Force | Out-Null
Copy-Item -Path (Join-Path $dist '*') -Destination $Destination -Recurse -Force
Write-Host "Frontend deployed to $Destination"
