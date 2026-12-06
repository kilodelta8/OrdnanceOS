#!/bin/bash -e

on_chroot << 'EOF'
set -e
mkdir -p /var/lib/ordnance/offline/zim /var/lib/ordnance/offline/maps

# Apply headless Raspberry Pi relay profile as initial baseline
if command -v ordnance-apply >/dev/null 2>&1 && [ -f /etc/ordnance/profiles/pi-headless-relay.Ordnancefile ]; then
    ordnance-apply --no-restart /etc/ordnance/profiles/pi-headless-relay.Ordnancefile
fi

# Enable EMCON boot state restoration
systemctl enable ordnance-emcon-restore.service 2>/dev/null || true
EOF
