"""Which parts of a plan are only samples: one rule for every page of the demo that names parts (WEB-062)."""
from __future__ import annotations

from functools import lru_cache

from . import _paths as P  # apphost has put services/blueprint on the path

from registry import Registry  # noqa: E402

LIBRARY = P.BLUEPRINT_DIR / "library"


@lru_cache(maxsize=4)
def _ours(library) -> frozenset:
    """The ids of the parts in our component library, read once: the registry's own checks admit each manifest, and a file they refuse
    counts for nothing. No manifest at all is a host without its library: that is an error, not a plan made of samples."""
    found = {i for folder in sorted(library.iterdir()) if folder.is_dir() for i in Registry.load(folder).list_components()}
    if not found:
        raise RuntimeError(f"no component manifest in {library}")
    return frozenset(found)


def sample_parts(blueprint: dict) -> list:
    """The ids of the plan's parts whose manifest does not stand in our component library. A manifest has no field for it and its
    name is not asked, so a part is marked until it is in the library."""
    ours = _ours(LIBRARY)
    return [c["id"] for c in blueprint["components"] if c["id"] not in ours]
