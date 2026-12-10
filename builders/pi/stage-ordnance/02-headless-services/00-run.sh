#!/bin/bash -e
#==========================================
# @author: John S. Durham
# @date: 2026-12-10
# @file: 00-run.sh
# @description: Final pi-gen stage-ordnance step (02-headless-services) that applies the pi-headless-relay.Ordnancefile baseline, preserves the EmComm reference wallpaper for the first user, recompiles GLib schemas, and enables EMCON boot restoration.
# @andMore: Runs as the LAST step of the final pi-gen stage (stage-ordnance) specifically so upstream Raspberry Pi OS stages cannot overwrite pcmanfm/LXDE-pi/desktop-items-0.conf. Licensed under GNU GPLv3.
#==========================================

# @brief Chroot phase: finalize offline directories, baseline headless profile, wallpaper preservation, and EMCON boot restore.
on_chroot << 'EOF'
set -e
export DEBIAN_FRONTEND=noninteractive
mkdir -p /var/lib/ordnance/offline/zim /var/lib/ordnance/offline/maps

# @brief Apply headless Raspberry Pi relay profile without restarting daemons inside the chroot.
if command -v ordnance-apply >/dev/null 2>&1 && [ -f /etc/ordnance/profiles/pi-headless-relay.Ordnancefile ]; then
    ordnance-apply --no-restart /etc/ordnance/profiles/pi-headless-relay.Ordnancefile
fi

# @brief Preserve default EmComm wallpaper for the initial operator account on Raspberry Pi OS (pcmanfm/labwc/wayfire).
# @warning Order-sensitive: must remain in the final stage-ordnance step so stock Raspberry Pi OS stages cannot clobber desktop-items-0.conf.
USER_NAME="${FIRST_USER_NAME:-operator}"
USER_HOME="/home/${USER_NAME}"
if [ -f /etc/xdg/pcmanfm/LXDE-pi/desktop-items-0.conf ] && [ -d "${USER_HOME}" ]; then
    install -d -m 0755 "${USER_HOME}/.config/pcmanfm/LXDE-pi"
    cp -f /etc/xdg/pcmanfm/LXDE-pi/desktop-items-0.conf \
        "${USER_HOME}/.config/pcmanfm/LXDE-pi/desktop-items-0.conf"
    chown -R "${USER_NAME}:${USER_NAME}" "${USER_HOME}/.config"
fi

# @brief Recompile GLib GSettings schemas when desktop schemas are installed.
if command -v glib-compile-schemas >/dev/null 2>&1 && [ -d /usr/share/glib-2.0/schemas ]; then
    glib-compile-schemas /usr/share/glib-2.0/schemas 2>/dev/null || true
fi

# @brief Enable EMCON boot-state restoration service so persistent radio silence survives power cycles.
systemctl enable ordnance-emcon-restore.service 2>/dev/null || true
EOF
