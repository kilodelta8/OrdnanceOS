#!/bin/bash -e

on_chroot << 'EOF'
set -e
mkdir -p /var/lib/ordnance/offline/zim /var/lib/ordnance/offline/maps

# Apply headless Raspberry Pi relay profile as initial baseline
if command -v ordnance-apply >/dev/null 2>&1 && [ -f /etc/ordnance/profiles/pi-headless-relay.Ordnancefile ]; then
    ordnance-apply --no-restart /etc/ordnance/profiles/pi-headless-relay.Ordnancefile
fi

# Ensure default EmComm wallpaper persists for the first user on Raspberry Pi OS (pcmanfm/labwc/wayfire)
# Runs in final stage-ordnance step so stock Raspberry Pi OS stages cannot overwrite it.
USER_NAME="${FIRST_USER_NAME:-operator}"
USER_HOME="/home/${USER_NAME}"
if [ -f /etc/xdg/pcmanfm/LXDE-pi/desktop-items-0.conf ] && [ -d "${USER_HOME}" ]; then
    install -d -m 0755 "${USER_HOME}/.config/pcmanfm/LXDE-pi"
    cp -f /etc/xdg/pcmanfm/LXDE-pi/desktop-items-0.conf \
        "${USER_HOME}/.config/pcmanfm/LXDE-pi/desktop-items-0.conf"
    chown -R "${USER_NAME}:${USER_NAME}" "${USER_HOME}/.config"
fi

if command -v glib-compile-schemas >/dev/null 2>&1 && [ -d /usr/share/glib-2.0/schemas ]; then
    glib-compile-schemas /usr/share/glib-2.0/schemas 2>/dev/null || true
fi

# Enable EMCON boot state restoration
systemctl enable ordnance-emcon-restore.service 2>/dev/null || true
EOF
