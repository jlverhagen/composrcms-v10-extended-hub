"""Check private PDF.js candidates without changing the published W15 audit.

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
MANIFEST = "b6bc072348bdd3fc0e756cb566d51852ff6bc4f9ba8501eb89bb4875d28ec3d6"


def digest(data):
    return hashlib.sha256(data).hexdigest()


LEGACY = "2.2.228"
MODERN = "6.5.438"
PINS = {
    LEGACY: (403, "1ab487be0055eb6dba1ec89c09ada79b2d79c682edbf9d530cc5ce9448f2f5bc"),
    MODERN: (419, MANIFEST),
}


def identify(files):
    records = "".join(f"{files[name]}  ./{name}\n" for name in sorted(files))
    fingerprint = len(files), digest(records.encode())
    for version, pin in PINS.items():
        if fingerprint == pin:
            return version
    raise ValueError("Unreviewed PDF.js inventory or content")


def inventory(root, version=MODERN):
    files = {}
    for path in root.rglob("*"):
        if path.is_symlink():
            raise ValueError(f"Unexpected symbolic link: {path}")
        if path.is_file():
            files[path.relative_to(root).as_posix()] = digest(path.read_bytes())
    if identify(files) != version:
        raise ValueError("Wrong PDF.js version")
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
    parser.add_argument("--pdfjs-version", choices=PINS, default=MODERN)
    parser.add_argument("--installed", type=Path)
    parser.add_argument("candidates", nargs="+", type=Path)
    args = parser.parse_args()
    files = inventory(args.payload, args.pdfjs_version)
    archive_hashes = {check_candidate(root, files) for root in args.candidates}
    if len(archive_hashes) != 1:
        raise ValueError("Candidate archive bytes differ")
    if args.installed:
        for name, checksum in files.items():
            path = args.installed / name
            if path.is_symlink() or digest(path.read_bytes()) != checksum:
                raise ValueError(f"Installed file differs: {name}")
    print(json.dumps(dict(version=args.pdfjs_version, payloads=len(files), candidates=len(args.candidates),
                          installed=bool(args.installed), sha256=archive_hashes.pop())))


if __name__ == "__main__":
    main()
