"""OrdnanceOS configuration propagators."""

from .base import ApplyContext, ChangeRecord
from .emcon import propagate_emcon
from .gpsd import propagate_gpsd
from .mesh import propagate_mesh
from .offline import propagate_offline
from .radio import propagate_radio
from .tak import propagate_tak
from .udev import propagate_udev

PROPAGATORS = {
    "udev": propagate_udev,
    "gpsd": propagate_gpsd,
    "radio": propagate_radio,
    "mesh": propagate_mesh,
    "tak": propagate_tak,
    "offline": propagate_offline,
    "emcon": propagate_emcon,
}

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
