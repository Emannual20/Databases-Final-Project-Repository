"""
data/download.py  |  Owner: Person 2 (Ingestion engineer)

Downloads the five source CSV files into data/raw/ and checks each one
against a SHA-256 checksum, so every teammate loads byte-identical data.

Source: the Microsoft Azure "Predictive Maintenance Modeling Guide" dataset
(hourly telemetry, errors, maintenance and failures for 100 machines, 2015),
from a public GitHub mirror. In MachineX these 100 machines are read as
RICE & SHINE production equipment (see docs/data-contract.md).

Run from the project root:
    uv run python data/download.py

If you downloaded the files yourself (for example from Kaggle, dataset
"Microsoft Azure Predictive Maintenance"), put them in data/raw/ and run
this script anyway: it skips files that are already present and correct.
"""
import hashlib
import sys
import urllib.request
from pathlib import Path

RAW_DIR = Path(__file__).resolve().parent / "raw"
BASE_URL = ("https://raw.githubusercontent.com/ashishpatel26/"
            "Predictive_Maintenance_using_Machine-Learning_Microsoft_Casestudy/master/data/")

# file name -> expected SHA-256 (recorded on 2026-11-30)
FILES = {
    "PdM_machines.csv":  "711f25f2e88ebd77ba1633f347edb0fd8144bfd7a1ff1ba30fe245e7e04dafb0",
    "PdM_telemetry.csv": "e580dec49d9088a3657b11a6f1b5dc99641af360597d0a6f0ea001aed1bcca3b",
    "PdM_errors.csv":    "585ce81fe71a71091f554045fd31de5fdfbda959150f2f76b26f8901c3b4e812",
    "PdM_maint.csv":     "a1e853a87d4f94badf92597b8665e7059e432272e6c9a1006f8476466ac4c639",
    "PdM_failures.csv":  "6715d70a5fdd71196be4c98bbc9075438869270a0893f0b3b3f945dbef9bc59f",
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download(name: str) -> None:
    target = RAW_DIR / name
    partial = target.with_suffix(".part")
    print(f"  downloading {name} ...", flush=True)
    with urllib.request.urlopen(BASE_URL + name, timeout=120) as response, partial.open("wb") as out:
        while chunk := response.read(1 << 20):
            out.write(chunk)
    partial.replace(target)  # only a complete file gets the real name


def main() -> int:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    failed = []
    for name, expected in FILES.items():
        path = RAW_DIR / name
        if path.exists() and sha256(path) == expected:
            print(f"  {name}: already present, checksum OK")
            continue
        try:
            download(name)
        except OSError as exc:
            print(f"  {name}: download failed ({exc})")
            failed.append(name)
            continue
        if sha256(path) == expected:
            print(f"  {name}: checksum OK")
        else:
            print(f"  {name}: CHECKSUM MISMATCH, the file differs from the recorded version")
            failed.append(name)
    if failed:
        print(f"\nProblem with: {', '.join(failed)}. Put the correct files in {RAW_DIR} and run again.")
        return 1
    print(f"\nAll {len(FILES)} files ready in {RAW_DIR}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
