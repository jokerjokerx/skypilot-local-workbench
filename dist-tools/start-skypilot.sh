#!/bin/sh
# Debian/glibc Linux x86_64 launcher. No install, privilege, sourcing, browser launch or outbound I/O.
set -eu
umask 077
case "${1-}" in
    '') [ "$#" -eq 0 ] || exit 2 ;;
    --help|-h) [ "$#" -eq 1 ] || exit 2 ;;
    *) printf '%s\n' 'Usage: ./start-skypilot.sh [--help]' >&2; exit 2 ;;
esac
case "$(uname -s):$(uname -m)" in
    Linux:x86_64) ;;
    *) printf '%s\n' 'This package is for glibc Linux x86_64 only.' >&2; exit 3 ;;
esac
if [ "$(id -u)" -eq 0 ]; then
    printf '%s\n' 'Run SkyPilot under your regular Linux user, not sudo/root.' >&2
    exit 3
fi
base=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd -P)
binary="$base/app/SkyPilot.LinuxDesk"
[ -f "$binary" ] && [ -x "$binary" ] || { printf '%s\n' 'Extract the complete SkyPilot package before starting.' >&2; exit 3; }
cd -- "$base/app"
# Strip inherited web-host binding, profiler/startup-hook, API key and proxy configuration.
# Runtime is loaded from this app directory; retain only standard per-user path/runtime preferences.
exec /usr/bin/env -i \
    PATH=/usr/bin:/bin \
    HOME="${HOME:-/nonexistent}" \
    LANG="${LANG:-C.UTF-8}" \
    XDG_DATA_HOME="${XDG_DATA_HOME:-${HOME:-/nonexistent}/.local/share}" \
    XDG_STATE_HOME="${XDG_STATE_HOME:-${HOME:-/nonexistent}/.local/state}" \
    XDG_CACHE_HOME="${XDG_CACHE_HOME:-${HOME:-/nonexistent}/.cache}" \
    XDG_CONFIG_HOME="${XDG_CONFIG_HOME:-${HOME:-/nonexistent}/.config}" \
    TMPDIR="${TMPDIR:-/tmp}" \
    DOTNET_CLI_TELEMETRY_OPTOUT=1 \
    "$binary" "$@"
