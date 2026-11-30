"""Compatibility namespace for plugins written before the RoboUse-RSI rename."""

import sys
from importlib import import_module
from importlib.abc import Loader, MetaPathFinder
from importlib.util import find_spec, spec_from_loader


class _LegacyModules(MetaPathFinder, Loader):
    """Resolve old dotted paths to the same module and class objects as new imports."""

    def find_spec(self, fullname, path=None, target=None):
        if not fullname.startswith("openrsi.") or fullname == "openrsi.__main__":
            return None
        canonical = self._canonical(fullname)
        spec = find_spec(canonical)
        if spec is None:
            return None
        return spec_from_loader(
            fullname, self, is_package=spec.submodule_search_locations is not None
        )

    @staticmethod
    def _canonical(fullname):
        return "robouse_rsi" + fullname[len("openrsi") :]

    def exec_module(self, module):
        alias = module.__name__
        sys.modules[alias] = import_module(self._canonical(alias))

    def get_code(self, fullname):
        canonical = self._canonical(fullname)
        return find_spec(canonical).loader.get_code(canonical)


sys.meta_path.insert(0, _LegacyModules())
