"""Install the pinned Qwen checkpoint after verifying all file digests."""

import argparse
import hashlib
import os
import tempfile
import urllib.request
from pathlib import Path

REVISION = "2fc06364715b967f1860aea9cf38778875588b17"
URL = f"https://huggingface.co/Qwen/Qwen3.5-0.8B/resolve/{REVISION}/"


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("destination", type=Path)
    target = cli.parse_args().destination
    os.umask(0o077)
    target.parent.mkdir(parents=True, exist_ok=True)
    manifest = Path(__file__).resolve().parents[1] / "vm/model.sha256"
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        directory = target if target.exists() else Path(temp) / "model"
        directory.mkdir(exist_ok=True)
        for line in manifest.read_text().splitlines():
            expected, name = line.split()
            path = directory / name
            if not target.exists():
                with (
                    urllib.request.urlopen(URL + name, timeout=120) as source,
                    path.open("xb") as output,
                ):
                    while block := source.read(1 << 20):
                        output.write(block)
            digest = hashlib.sha256()
            with path.open("rb") as source:
                while block := source.read(1 << 20):
                    digest.update(block)
            if digest.hexdigest() != expected:
                cli.error(f"Digest mismatch for {name}")
        if directory != target:
            directory.rename(target)
    print(f"Verified {REVISION} in {target}")


if __name__ == "__main__":
    main()
