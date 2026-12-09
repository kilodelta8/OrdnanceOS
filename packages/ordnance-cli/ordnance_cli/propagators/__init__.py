#==========================================
# @author: John S. Durham
# @date: 2026-12-09
# @file: __init__.py
# @description: Registry and public exports for OrdnanceOS subsystem configuration propagators.
# @andMore: OrdnanceOS (packages/ordnance-cli/ordnance_cli/propagators/__init__.py); defines canonical PROPAGATORS dispatch order (udev -> gpsd -> radio -> mesh -> tak -> offline -> emcon) so device symlinks exist before daemons and EMCON is enforced last; GPL-3.0-or-later.
#==========================================

"""
@brief OrdnanceOS configuration propagators registry and shared context exports.
@note Exposes `PROPAGATORS` in deterministic execution order so hardware udev rules
      and GPS/radio/mesh/TAK/offline configs are written before EMCON state scripts
      are invoked.
@warning Adding a new subsystem propagator requires registering it in `PROPAGATORS`
         and exporting it in `__all__` so `ordnance-apply --only` discovers it.
"""

from .base import ApplyContext, ChangeRecord
from .emcon import propagate_emcon
from .gpsd import propagate_gpsd
from .mesh import propagate_mesh
from .offline import propagate_offline
from .radio import propagate_radio
from .tak import propagate_tak
from .udev import propagate_udev

# @brief Ordered mapping of CLI `--only` subsystem names to propagator callables.
# @note Execution order guarantees udev symlinks are emitted first and EMCON hardware
#       enforcement runs after all transmit-capable subsystem configs are materialized.
PROPAGATORS = {
    "udev": propagate_udev,
    "gpsd": propagate_gpsd,
    "radio": propagate_radio,
    "mesh": propagate_mesh,
    "tak": propagate_tak,
    "offline": propagate_offline,
    "emcon": propagate_emcon,
}

# @brief Explicit public exports for the `ordnance_cli.propagators` subpackage.
__all__ = [
    "ApplyContext",
    "ChangeRecord",
    "PROPAGATORS",
    "propagate_udev",
    "propagate_gpsd",
    "propagate_radio",
    "propagate_mesh",
    "propagate_tak",
    "propagate_offline",
    "propagate_emcon",
]
