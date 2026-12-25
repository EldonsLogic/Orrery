import sys
from pathlib import Path

OPERATE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(OPERATE))
sys.path.append(str(OPERATE / "tests/metrics"))  # metric_people
