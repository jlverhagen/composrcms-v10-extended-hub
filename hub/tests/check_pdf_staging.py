"""Check private PDF.js 6.5.438 candidates without changing the published W15 audit.

Run after build_reviewed_addons.py on a disposable Core staging overlay:
python3.11 hub/tests/check_pdf_staging.py --payload /path/to/overlay /path/to/candidate
Supply additional candidate directories to check cross-runtime reproducibility.
The optional --installed directory checks the native installer result as well.
"""
import argparse
import hashlib
import json
from pathlib import Path
import tarfile


# Sorted sha256sum records for the reviewed 419-file overlay from Core #351.
MANIFEST = "69cc925d6d0650d0b8fc2e3e719b500fbe2bebc875bfacdb37b6a25903dfb725"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def inventory(root):
    files = {}
    for path in root.rglob("*"):
        if path.is_symlink():
            raise ValueError(f"Unexpected symbolic link: {path}")
        if path.is_file():
            files[path.relative_to(root).as_posix()] = digest(path.read_bytes())
    records = "".join(f"{files[name]}  ./{name}\n" for name in sorted(files))
    if len(files) != 419 or digest(records.encode()) != MANIFEST:
        raise ValueError("Unexpected PDF.js 6.5.438 inventory or content")
    return files


def check_candidate(root, expected):
    entries = json.loads((root / "catalogue.json").read_text())["addons"]
    entry, = (row for row in entries if row["id"] == "pdf_viewer")
    archive = root / "pdf_viewer-10.x.tar"
    sha = digest(archive.read_bytes())
    if entry["sha256"] != sha or str(entry["version"]) != "10":
        raise ValueError(f"Catalogue mismatch in {root}")
    seen = set()
    with tarfile.open(archive) as package:
        for member in package:
            name = member.name
            if not member.isfile() or name in seen:
                raise ValueError(f"Unexpected or duplicate entry: {name}")
            seen.add(name)
            if name == "addon.inf":
                if not member.size:
                    raise ValueError("Empty addon metadata")
            elif name not in expected or digest(package.extractfile(member).read()) != expected[name]:
                raise ValueError(f"Payload mismatch: {name}")
    if seen != set(expected) | {"addon.inf"}:
        raise ValueError(f"Incomplete package in {root}")
    return sha


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--payload", required=True, type=Path)
    parser.add_argument("--installed", type=Path)
    parser.add_argument("candidates", nargs="+", type=Path)
    args = parser.parse_args()
    files = inventory(args.payload)
    archive_hashes = {check_candidate(root, files) for root in args.candidates}
    if len(archive_hashes) != 1:
        raise ValueError("Candidate archive bytes differ")
    if args.installed:
        for name, checksum in files.items():
            path = args.installed / name
            if path.is_symlink() or digest(path.read_bytes()) != checksum:
                raise ValueError(f"Installed file differs: {name}")
    print(json.dumps(dict(payloads=len(files), candidates=len(args.candidates),
                          installed=bool(args.installed), sha256=archive_hashes.pop())))


if __name__ == "__main__":
    main()
