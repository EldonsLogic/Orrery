"""The draft country packs that ship with the code, for repo pins of sandbox and test companies (CMP-047)."""
from __future__ import annotations

import json
from pathlib import Path

from packpublish.canon import semver


class RepoPackDir:
    """`<root>/<country in lower case>/<version>/pack.json`, read only. It answers for exactly the version asked."""

    def __init__(self, root: Path):
        self.root = Path(root)

    def pack(self, country, version):
        semver(version)  # raises on anything that is not a plain release version, so on a path too
        path = self.root / country.lower() / version / "pack.json"
        return json.loads(path.read_bytes()) if path.is_file() else None
