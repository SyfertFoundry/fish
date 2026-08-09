#!/bin/sh
set -eu

if [ "$(id -u)" -ne 0 ]; then
    exec sudo /bin/sh "$0" "$@"
fi

source_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
install -Dm755 "$source_dir/register_wsl_interop.sh" \
    /usr/local/libexec/fish-register-wsl-interop
install -Dm644 "$source_dir/fish-wsl-interop.service" \
    /etc/systemd/system/fish-wsl-interop.service
systemctl daemon-reload
systemctl enable --now fish-wsl-interop.service
systemctl --no-pager --full status fish-wsl-interop.service
