"""One router per query slice of the event model, with the C# app's paths.

Each module in this package whose name does not start with _ is one query slice (slices/<slice_snake>.py) and has a
module-level `router`. This package finds the modules by name, so a new slice adds its own file and changes no list
here. The order is the module names in sorted order.
"""

from __future__ import annotations

import importlib
import pkgutil

ROUTERS = [
    importlib.import_module(f"{__name__}.{module.name}").router
    for module in sorted(pkgutil.iter_modules(__path__), key=lambda m: m.name)
    if not module.name.startswith("_")
]
