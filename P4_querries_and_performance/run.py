from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]   # adjust the number to your depth
FIXTURES = REPO_ROOT / "fixtures"                 # use the real folder name here

CLEAN_DATA = FIXTURES / "clean"       # or clean.sql / clean.csv
DIRTY_DATA = FIXTURES / "dirty"