"""Generate pytest's required version module with existing offline build tools."""
import argparse
import hashlib
from importlib import metadata
import json
import os
from pathlib import Path
import socket
import subprocess
import sys

sys.dont_write_bytecode = True
base = Path(__file__).resolve().parent
runtime = base / ".runtime"
manifest_path = runtime / "manifest.json"
manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
target = runtime / "src/_pytest/_version.py"
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--upstream", required=True, type=Path, help="Local pytest checkout at the study pin")
parser.add_argument("--verify", action="store_true")
args = parser.parse_args()
upstream = args.upstream.resolve(strict=True)
verify = args.verify
pin = "ead31721f3a48e0e51a9f0f7c661b77a93386e62"
assert manifest["pin"] == pin
git = ["git", "--no-optional-locks", "-C", str(upstream)]
assert subprocess.check_output([*git, "rev-parse", "HEAD"], text=True).strip() == pin
assert not subprocess.check_output([*git, "status", "--porcelain"]).strip()
assert metadata.version("setuptools-scm") == "10.3.4"
assert metadata.version("vcs-versioning") == "2.6.0"
assert verify or not target.exists(), "Preserve existing generated version"
sys.path.insert(0, str(runtime / "deps"))
for name in list(os.environ):
    if name.startswith(("SETUPTOOLS_SCM", "VCS_VERSIONING")):
        del os.environ[name]
os.environ["GIT_OPTIONAL_LOCKS"] = "0"


def denied(*args, **kwargs):
    raise PermissionError("offline version generator")


socket.socket.connect = socket.socket.bind = denied
socket.getaddrinfo = denied
from setuptools_scm import get_version
from vcs_versioning._dump_version import dump_version
version = get_version(root=str(upstream))
assert version == "9.2.0.dev398+gead31721f", version
if verify:
    (base / ".checks").mkdir(exist_ok=True)
    relative = ".checks/rebuilt_version.py"
    dump_version(base, version, relative, scm_version=None)
    assert (base / relative).read_bytes() == target.read_bytes()
    print("PASS reproducible generated version " + version)
    sys.exit(0)
dump_version(runtime, version, "src/_pytest/_version.py", scm_version=None)
manifest["files"]["src/_pytest/_version.py"] = hashlib.sha256(target.read_bytes()).hexdigest()
manifest["generated_version"] = version
manifest["version_generator"] = "setuptools-scm 10.3.4 / vcs-versioning 2.6.0"
manifest_path.write_text(json.dumps(manifest, sort_keys=True), encoding="utf-8")
print(json.dumps({"generated_version": version, "sha256":
                  manifest["files"]["src/_pytest/_version.py"]}, sort_keys=True))
