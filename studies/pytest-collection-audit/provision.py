"""Stage a byte-verified pinned source installation using local files only."""
import argparse
import hashlib
import io
import importlib.metadata as metadata
import json
from pathlib import Path
import shutil
import subprocess
import zipfile

BASE = Path(__file__).resolve().parent
PIN = "ead31721f3a48e0e51a9f0f7c661b77a93386e62"


DEPENDENCIES = {
    "colorama": "0.4.6",
    "iniconfig": "2.3.0",
    "packaging": "26.2",
    "pluggy": "1.6.0",
    "pygments": "2.18.0",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", required=True, type=Path, help="Local pytest checkout at the study pin")
    upstream = parser.parse_args().upstream.resolve(strict=True)

    def git(*args):
        return subprocess.check_output(["git", "--no-optional-locks", "-C", str(upstream), *args])

    distributions = [metadata.distribution(name) for name in DEPENDENCIES]
    assert {dist.metadata["Name"].lower(): dist.version for dist in distributions} == DEPENDENCIES
    assert git("rev-parse", "HEAD").decode().strip() == PIN
    assert not git("status", "--porcelain").strip()
    runtime = BASE / ".runtime"
    assert not runtime.exists() or not any(runtime.iterdir()), "Preserve existing runtime"
    runtime.mkdir(exist_ok=True)
    files = {}
    entries = git("ls-tree", "-r", "HEAD", "src").decode().splitlines()
    archive = zipfile.ZipFile(io.BytesIO(git("-c", "core.autocrlf=false", "archive",
                                           "--format=zip", "HEAD", "src")))
    for entry in entries:
        mode_oid, name = entry.split("\t")
        mode, kind, oid = mode_oid.split()
        assert mode == "100644" and kind == "blob"
        content = archive.read(name)  # Canonical Git bytes, unaffected by CRLF checkout.
        blob = b"blob " + str(len(content)).encode() + b"\0" + content
        assert hashlib.sha1(blob).hexdigest() == oid
        target = runtime / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        files[name] = hashlib.sha256(content).hexdigest()

    # Locate metadata without importing any third-party package. Nothing downloaded.
    deps = runtime / "deps"
    deps.mkdir()
    versions = {}
    for dist in distributions:
        name = dist.metadata["Name"].lower()
        versions[name] = dist.version
        assert dist.files, f"No local files for {name}"
        for item in dist.files:
            relative = Path(str(item))
            if relative.is_absolute() or ".." in relative.parts:
                continue  # Exclude console entry points outside site-packages.
            if relative.suffix == ".pyc" or "__pycache__" in relative.parts:
                continue
            source = Path(dist.locate_file(item))
            if not source.is_file():
                continue
            target = deps / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
            files[target.relative_to(runtime).as_posix()] = hashlib.sha256(
                target.read_bytes()).hexdigest()
    manifest = {"pin": PIN, "source": "git blob verified tracked src/",
                "dependencies": versions, "files": files}
    (runtime / "manifest.json").write_text(json.dumps(manifest, sort_keys=True),
                                           encoding="utf-8")
    print(json.dumps({"pin": PIN, "verified_files": len(files),
                      "dependencies": versions}, sort_keys=True))


if __name__ == "__main__":
    main()
