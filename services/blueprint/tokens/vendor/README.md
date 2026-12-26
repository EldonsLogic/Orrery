# Pinned copy of the brand tools (Q-65)

The token resolver and the icon adapter (`tokens/icons.py`, BRD-008) run on this copy so nothing under `docs/` is read at runtime. These files are byte-identical copies of their sources; do not edit them here:

| Pinned copy | Source |
|---|---|
| `tools/themelib.py` | `docs/brand/tools/themelib.py` |
| `tools/derive_tenant_theme.py` | `docs/brand/tools/derive_tenant_theme.py` |
| `tools/build_icons.py` | `docs/brand/tools/build_icons.py` |
| `tools/build_tenant_icons.py` | `docs/brand/tools/build_tenant_icons.py` |
| `tokens/tokens.json` | `docs/brand/tokens/tokens.json` |

The files are first-party, under the same licence as the repository (`LICENSE`), with nothing removed or changed.

The layout mirrors `docs/brand` so `themelib.ROOT` (the parent of `tools/`) finds `tokens/tokens.json` unchanged.

To refresh after a source change, copy the files over from the repo root:

```sh
cp docs/brand/tools/{themelib,derive_tenant_theme,build_icons,build_tenant_icons}.py services/blueprint/tokens/vendor/tools/
cp docs/brand/tokens/tokens.json services/blueprint/tokens/vendor/tokens/
```

`services/blueprint/tests/tokens/test_tkn_vendor.py` fails on any byte difference, so CI catches a source change that was not copied.
