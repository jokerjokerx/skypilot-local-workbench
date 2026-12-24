#!/bin/bash -p
# Debian/glibc Linux x86_64 launcher. No install, privilege, sourcing, browser launch or outbound I/O.
set -eu
umask 077
# Explicit opt-in only. Keep credentials out of helper, opener and env(1) argv.
set +x +a
export -n SKYPILOT_AI_PROTOCOL SKYPILOT_AI_MODE SKYPILOT_AI_API_KEY SKYPILOT_AI_BASE_URL SKYPILOT_AI_MODEL SKYPILOT_AI_AUDIO_MODEL

case "${1-}" in
    '') [ "$#" -eq 0 ] || exit 2 ;;
    --help|-h) [ "$#" -eq 1 ] || exit 2 ;;
    *) printf '%s\n' 'Usage: ./start-skypilot.sh [--help]' >&2; exit 2 ;;
esac
case "$(/usr/bin/uname -s):$(/usr/bin/uname -m)" in
    Linux:x86_64) ;;
    *) printf '%s\n' 'This package is for glibc Linux x86_64 only.' >&2; exit 3 ;;
esac
if [ "$(/usr/bin/id -u)" -eq 0 ]; then
    printf '%s\n' 'Run SkyPilot under your regular Linux user, not sudo/root.' >&2
    exit 3
fi
base=$(CDPATH='' cd -- "$(/usr/bin/dirname -- "$0")" && pwd -P)
binary="$base/app/SkyPilot.LinuxDesk"
[ -f "$binary" ] && [ -x "$binary" ] || { printf '%s\n' 'Extract the complete SkyPilot package before starting.' >&2; exit 3; }
cd -- "$base/app"
# Strip inherited web-host binding, profiler/startup-hook, API key and proxy configuration.
# Runtime is loaded from this app directory; retain only standard per-user path/runtime preferences.
ai_cmd=()
# Validate the enum values separately (a colon in a caller's mode is not a separator).
remote_ok=0
case ${SKYPILOT_AI_PROTOCOL-chat-completions} in chat-completions|responses) remote_ok=1 ;; esac
case "${SKYPILOT_AI_MODE:-}" in
    mock) ai_cmd=(SKYPILOT_AI_MODE=mock) ;;
    remote)
        if [[ $remote_ok == 1 ]]; then
            # Transfer the explicitly selected settings through an anonymous pipe, never via argv/disk.
            exec 3< <(builtin printf '%s\0' "${SKYPILOT_AI_BASE_URL:-}" "${SKYPILOT_AI_MODEL:-}" "${SKYPILOT_AI_AUDIO_MODEL:-}" "${SKYPILOT_AI_PROTOCOL-chat-completions}" "${SKYPILOT_AI_API_KEY:-}")
            ai_cmd=(/bin/bash -p -c 'set -eu
                for k in SKYPILOT_AI_BASE_URL SKYPILOT_AI_MODEL SKYPILOT_AI_AUDIO_MODEL SKYPILOT_AI_PROTOCOL SKYPILOT_AI_API_KEY; do
                    IFS= read -r -d "" val <&3 || exit 3
                    export "$k=$val"
                done
                exec 3<&-
                export SKYPILOT_AI_MODE=remote
                exec "$@"' skypilot-provider)
        fi
    ;;
esac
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
    "${ai_cmd[@]}" "$binary" "$@"
