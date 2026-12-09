#!/bin/bash -e
#==========================================
# @author: John S. Durham
# @date: 2026-12-09
# @file: prerun.sh
# @description: pi-gen stage initialization hook for stage-ordnance that seeds the stage rootfs from the preceding stage2 output.
# @andMore: Invoked automatically by RPi-Distro/pi-gen before numbered sub-steps (00-install-packages, 01-configure-ordnance, 02-headless-services). Uses pi-gen's built-in `copy_previous` helper. Licensed under GNU GPLv3.
#==========================================

# @brief Copy previous pi-gen stage rootfs into ROOTFS_DIR if not already initialized.
if [ ! -d "${ROOTFS_DIR}" ]; then
	copy_previous
fi
