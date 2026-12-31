#!/usr/bin/env bash
# Optional diagnostic for the current OM session. Run on the Jetson as the
# OM service user. Re-run after restarting the DDS readers (ephemeral ports).
set -euo pipefail
if [[ $# != 3 ]]; then echo "usage: $0 /absolute/path/to/feedback_watch NIC robot_peer_ipv4" >&2;exit 64;fi
binary=$(realpath -e "$1")
[[ -x $binary && $EUID != 0 ]]
sockets=$(ss -Huanp)
reader_port() {
    local pid
    pid=$(systemctl --user show "onboardmimic-state-$1" -p MainPID --value)
    [[ $pid -gt 0 ]] || return 1
    awk -v pid="$pid" 'index($0,"pid="pid",") && $4 ~ /^0\.0\.0\.0:/ {
        split($4,v,":");if(v[2]>7401){port=v[2];n++}
    } END {if(n!=1)exit 1;print port}' <<< "$sockets"
}
primary=$(reader_port primary)
standby=$(reader_port standby)
[[ $primary != "$standby" ]]
exec sudo systemd-run --collect --unit=onboardmimic-feedback-watch --uid="$(id -un)" \
    -p AmbientCapabilities=CAP_NET_RAW -p CapabilityBoundingSet=CAP_NET_RAW \
    -p NoNewPrivileges=yes -p ProtectSystem=strict -p 'RestrictAddressFamilies=AF_PACKET AF_INET AF_UNIX' \
    -p Nice=10 -p UMask=0077 -p StateDirectory=onboardmimic-feedback-watch \
    -p StateDirectoryMode=0700 -p WorkingDirectory=/var/lib/onboardmimic-feedback-watch \
    -p MemoryMax=40M "$binary" "$2" "$3" "$primary" "$standby"
