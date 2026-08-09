#!/bin/sh
# Restore WSL's Windows executable handler when Ubuntu/systemd skips it.
set -eu

registry=/proc/sys/fs/binfmt_misc

if [ ! -e "$registry/register" ]; then
    umount "$registry" 2>/dev/null || true
    mount -t binfmt_misc binfmt_misc "$registry"
fi

if [ ! -e "$registry/WSLInterop" ]; then
    printf '%s\n' ':WSLInterop:M::MZ::/init:PF' > "$registry/register"
fi

test -e "$registry/WSLInterop"
