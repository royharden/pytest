"""Run one offline collection check on a fixed synthetic fixture."""
from contextlib import redirect_stderr, redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
import socket
import sys


SCENARIOS = ("baseline", "report", "repeat", "no-output", "invalid-limit", "invalid-text")
if len(sys.argv) != 2 or sys.argv[1] not in SCENARIOS:
    raise SystemExit("Choose one of: " + ", ".join(SCENARIOS))
assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
assert "pytest" not in sys.modules

scenario = sys.argv[1]
base = Path(__file__).resolve().parent
scenario_dir = base / ".checks" / scenario
attempt = 1
while (scenario_dir / f"attempt-{attempt:03d}").exists():
    attempt += 1
work = scenario_dir / f"attempt-{attempt:03d}"
root = work / "tests"
root.mkdir(parents=True)

system_root = os.environ.get("SYSTEMROOT")
os.environ.clear()
os.environ.update({
    "HOME": str(work), "USERPROFILE": str(work),
    "TEMP": str(work), "TMP": str(work), "XDG_CACHE_HOME": str(work),
    "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1", "PYTHONNOUSERSITE": "1",
})
if system_root:
    os.environ.update({"SYSTEMROOT": system_root, "WINDIR": system_root})
os.chdir(work)


def reject_network(*args, **kwargs):
    raise PermissionError("Networking is disabled in this offline fixture runner")


socket.create_connection = socket.getaddrinfo = reject_network


def guard(event, args):
    if event.startswith(("socket.", "subprocess.", "os.exec", "os.spawn")) or event in {
        "os.system", "os.posix_spawn", "os.fork", "pty.spawn",
    }:
        raise PermissionError("Networking and child processes are disabled in fixture checks")
    if event == "open":
        path, mode, flags = args
        writing = (isinstance(mode, str) and any(char in mode for char in "wax+")) or (
            flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC)
        )
        paths = [path] if writing else []
    elif event in {"os.mkdir", "os.remove", "os.rmdir", "os.chmod", "os.utime"}:
        paths = [args[0]]
    elif event in {"os.rename", "os.link", "os.symlink"}:
        paths = list(args[:2])
    else:
        paths = []
    for path in paths:
        if not isinstance(path, int) and not Path(os.fsdecode(path)).resolve().is_relative_to(work):
            raise PermissionError("Writes must remain inside the temporary fixture directory")


sys.addaudithook(guard)
runtime = base / ".runtime"
manifest = json.loads((runtime / "manifest.json").read_text(encoding="utf-8"))
assert manifest["pin"] == "ead31721f3a48e0e51a9f0f7c661b77a93386e62"
runtime_files = {p.relative_to(runtime).as_posix() for p in runtime.rglob("*") if p.is_file()}
assert runtime_files == set(manifest["files"]) | {"manifest.json"}
for relative, digest in manifest["files"].items():
    assert hashlib.sha256((runtime / relative).read_bytes()).hexdigest() == digest
sys.path[:0] = [str(runtime / "src"), str(runtime / "deps"), str(base)]

sources = {
    "test_a.py": 'def test_one():\n    raise AssertionError("Test body ran")\n\n'
                 'def test_two():\n    raise AssertionError("Test body ran")\n',
    "test_b.py": 'def test_three():\n    raise AssertionError("Test body ran")\n',
}
for name, source in sources.items():
    (root / name).write_text(source, encoding="utf-8")


def inspect_fixture():
    assert all(not (parent / "conftest.py").exists() for parent in (root, *root.parents))
    assert {path.name for path in root.iterdir()} == set(sources)
    for name, source in sources.items():
        assert (root / name).read_text(encoding="utf-8") == source


inspect_fixture()
import pytest
from _pytest.config import default_plugins
from collection_audit import AuditPlugin

assert Path(pytest.__file__).is_relative_to(runtime / "src")
plugin = AuditPlugin(root)
plugins = [] if scenario == "baseline" else [plugin]
config = work / "empty.ini"
config.write_text("[pytest]\n", encoding="utf-8")
destination = root / "report.json"
args = [
    "--noconftest", "-c", str(config), "--rootdir", str(root), "--collect-only", "-q",
    "-o", f"cache_dir={work / 'cache'}", "-o", f"log_file={work / 'pytest.log'}",
    "--basetemp", str(work / "basetemp"),
]
limits = {"report": "1", "repeat": "1", "invalid-limit": "-1", "invalid-text": "not-a-number"}
if scenario in limits:
    args += ["--audit-output", str(destination), "--audit-limit", limits[scenario]]
args.append(str(root))

ordered_ids = []
original_collect = pytest.Session.perform_collect


def checked_collect(session, *positional, **keywords):
    inspect_fixture()
    actual = set()
    for name, instance in session.config.pluginmanager.list_name_plugin():
        if instance is plugin:
            actual.add("audit")
        elif instance is session.config.pluginmanager:
            actual.add("pluginmanager")
        else:
            assert getattr(instance, "__name__", type(instance).__module__).startswith("_pytest.")
            actual.add(name)
    expected = set(default_plugins) | {
        "pytestconfig", "session", "capturemanager", "terminalreporter",
        "logging-plugin", "funcmanage", "lfplugin", "nfplugin", "legacypath-tmpdir",
        "terminalprogress", "pluginmanager",
    }
    if plugins:
        expected.add("audit")
    assert actual == expected
    result = original_collect(session, *positional, **keywords)
    ordered_ids.extend(str(item.nodeid) for item in session.items)
    return result


pytest.Session.perform_collect = checked_collect
streams = io.StringIO()
with redirect_stdout(streams), redirect_stderr(streams):
    code = pytest.main(args, plugins=plugins)
output = streams.getvalue()
assert "Test body ran" not in output
if scenario in {"invalid-limit", "invalid-text"}:
    assert int(code) == 4 and "audit limit must be a nonnegative integer" in output
    assert not ordered_ids
else:
    assert int(code) == 0, output
    assert ordered_ids == ["test_a.py::test_one", "test_a.py::test_two", "test_b.py::test_three"]
if scenario in {"report", "repeat"}:
    assert json.loads(destination.read_bytes()) == {"files": [
        {"path": "test_a.py", "count": 2, "over_budget": True},
        {"path": "test_b.py", "count": 1, "over_budget": False},
    ]}
else:
    assert not destination.exists()

(work / "evidence.json").write_text(json.dumps({
    "scenario": scenario, "status": "PASS", "pytest_exit_code": int(code),
    "ordered_ids": ordered_ids, "report_written": destination.is_file(),
}, indent=2) + "\n", encoding="utf-8")
print("PASS", scenario)
