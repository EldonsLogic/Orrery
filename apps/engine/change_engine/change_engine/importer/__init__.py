"""Deterministic, confirmed master-data and opening-balance import boundary.

Names load on first use (PEP 562), so the install and migrate hook `importer.live_schema.ensure_tables`
imports without the discovery package, which the engine image does not ship (ERP-013 slice B).
"""
from importlib import import_module

_EXPORTS = {"ImportBackend": ".backend", "SQLiteImportBackend": ".backend", "OpeningImporter": ".engine",
            "ImportFailure": ".errors", "from_tabular": ".tabular"}
__all__ = sorted(_EXPORTS)


def __getattr__(name):
    if name not in _EXPORTS:
        raise AttributeError(name)
    return getattr(import_module(_EXPORTS[name], __name__), name)  # engine-app-import-check: validated-loader target is only a sibling module named in the fixed _EXPORTS table above, never caller input
