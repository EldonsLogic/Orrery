import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.append(str(Path(__file__).resolve().parents[1] / "metrics"))  # metric_people
from rr_support import make_deps, world  # noqa: E402,F401  (fixtures)
