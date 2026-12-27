import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from dt_support import deps  # noqa: E402,F401  (fixture)
