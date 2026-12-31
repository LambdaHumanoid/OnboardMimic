#!/bin/bash
# Let a disconnected camera wait without probing another camera's USB interface.
set -eu
umask 077
[[ $# == 4 && -x "$1" && -d "$2" && "$4" =~ ^[0-9]+$ ]] || exit 2
case "$3" in
    --head) product=0b07 ;;
    --left-wrist) product=0b5b ;;
    *) exit 2 ;;
esac
until grep -qix "$product" /sys/bus/usb/devices/*/idProduct 2>/dev/null; do
    sleep 3
done
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
exec "$@"
