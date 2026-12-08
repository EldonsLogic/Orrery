import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OPERATE = HERE.parents[1]
for p in (HERE, OPERATE):
    sys.path.insert(0, str(p))
