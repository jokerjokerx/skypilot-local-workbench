#!/usr/bin/env bash
set -euo pipefail
base=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
if [[ $# != 1 || ! -f "$1" ]]; then
  echo '用法: bash tools/build-local.sh /绝对路径/NuGet.Config (建议只配置已有的本地包目录)' >&2
  exit 2
fi
config=$(realpath -- "$1")
d="${DOTNET_BIN:-dotnet}"
if [[ "$d" == */* ]]; then d=$(realpath -- "$d");else d=$(command -v -- "$d");fi
export DOTNET_GENERATE_ASPNET_CERTIFICATE=false DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE=1 DOTNET_NOLOGO=1 NUGET_CERT_REVOCATION_MODE=offline
cd "$base"
[[ $("$d" --version) == 10.0.405 ]] || { echo '需要 .NET SDK 10.0.405。' >&2; exit 2; }
"$d" restore app/SkyPilot.LinuxDesk.csproj --configfile "$config" -m:1 -p:NuGetAudit=false
"$d" build app/SkyPilot.LinuxDesk.csproj -c Release --no-restore -m:1 -nodeReuse:false -p:UseSharedCompilation=false
echo 'Linux 本机测试入口：'
printf '%s %s\n' "$d" "$base/app/bin/Release/net10.0/SkyPilot.LinuxDesk.dll"
