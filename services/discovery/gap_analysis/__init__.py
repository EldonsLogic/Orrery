"""Gap analysis: Blueprint versus component library (DSC-006). See README.md.

`analyse` is imported lazily (PEP 562) so that `gap_analysis.kinds` (BPL-075) can be imported by quote and owner approval
without loading the blueprint registry or putting `services/blueprint` on `sys.path`."""
__all__ = ["analyse", "render", "SCHEMA_VERSION"]


def __getattr__(name):
    if name in __all__:
        from .analyse import SCHEMA_VERSION, analyse, render
        # importing the submodule binds `analyse` to the module; rebind the public names to the functions, as before
        globals().update(SCHEMA_VERSION=SCHEMA_VERSION, analyse=analyse, render=render)
        return globals()[name]
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
