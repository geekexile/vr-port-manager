# Builds the package and installs it on the Frame over SSH.
#   .\tools\deploy.ps1                       uses steamos@frame and your normal SSH setup
#   .\tools\deploy.ps1 -Key ~\.ssh\my_key    uses a specific key
param([string]$Frame = "steamos@frame", [string]$Key)
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot
$ssh = @(); if ($Key) { $ssh = @("-i", (Resolve-Path $Key).Path, "-o", "IdentitiesOnly=yes") }
python "$root\tools\build.py"; if ($LASTEXITCODE) { throw "The build failed." }
scp @ssh "$root\dist\vr-port-manager.tar.gz" "${Frame}:/tmp/vr-port-manager.tar.gz"; if ($LASTEXITCODE) { throw "The copy failed." }
ssh @ssh $Frame 'set -e; t=$(mktemp -d -p ~/.cache); tar xzf /tmp/vr-port-manager.tar.gz -C $t; bash $t/vr-port-manager/install-on-frame.sh; rm -rf $t /tmp/vr-port-manager.tar.gz'
if ($LASTEXITCODE) { throw "The install failed." }
