$ErrorActionPreference = "Stop"
$release = "2026.1.1"
$archive = Join-Path $env:TEMP "fish-nvda-controller.zip"
$expanded = Join-Path $env:TEMP "fish-nvda-controller"
$url = "https://download.nvaccess.org/releases/$release/nvda_${release}_controllerClient.zip"
$destination = Join-Path $env:LOCALAPPDATA "Fish"

Invoke-WebRequest -Uri $url -OutFile $archive
if (Test-Path $expanded) { Remove-Item -Recurse -Force $expanded }
Expand-Archive -Path $archive -DestinationPath $expanded
$architecture = if ($env:PROCESSOR_ARCHITECTURE -eq "ARM64") { "arm64" } else { "x64" }
New-Item -ItemType Directory -Path $destination -Force | Out-Null
Copy-Item (Join-Path $expanded "$architecture\nvdaControllerClient.dll") `
    (Join-Path $destination "nvdaControllerClient.dll") -Force
Copy-Item (Join-Path $expanded "license.txt") `
    (Join-Path $destination "nvdaControllerClient.LICENSE.txt") -Force
Write-Host "Installed the official NVDA Controller Client for Fish."
