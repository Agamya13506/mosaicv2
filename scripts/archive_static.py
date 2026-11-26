"""Archive supplied Delhi GTFS snapshots with a SHA-256 digest and receipt date."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]


def archive(source: Path, destination: Path) -> Path:
    with ZipFile(source) as gtfs:
        if "stops.txt" not in gtfs.namelist():
            raise ValueError(f"{source.name} is missing stops.txt")
    with source.open("rb") as data:
        digest = hashlib.file_digest(data, "sha256").hexdigest()
    directory = destination / source.stem / digest
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / "snapshot.zip"
    if not target.exists():
        with tempfile.NamedTemporaryFile(dir=directory, delete=False) as temp:
            try:
                with source.open("rb") as data:
                    shutil.copyfileobj(data, temp)
                temp.flush()
                os.replace(temp.name, target)
            finally:
                Path(temp.name).unlink(missing_ok=True)
    metadata = directory / "receipt.json"
    if not metadata.exists():
        receipt = {"filename": source.name, "sha256": digest, "source_type": "scheduled",
                   "archived_at_utc": datetime.now(timezone.utc).isoformat(),
                   "downloaded_at_utc": None}
        with tempfile.NamedTemporaryFile(mode="w", dir=directory, delete=False) as temp:
            json.dump(receipt, temp, indent=2)
        os.replace(temp.name, metadata)
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="+", type=Path)
    args = parser.parse_args()
    for source in args.files:
        print(archive(source, ROOT / "data/raw/static_snapshots"))
