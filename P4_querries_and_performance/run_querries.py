from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
FIXTURES  = REPO_ROOT / "MachineX-schema" / "tests" / "fixtures"
CLEAN_DIR = FIXTURES / "clean"
DIRTY_DIR = FIXTURES / "dirty"