import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skill" / "ci-triage" / "scripts"))
sys.path.insert(0, str(ROOT / "benchmark"))

FIXTURES = Path(__file__).parent / "fixtures"
