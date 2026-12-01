"""Opt-in collection counts for trusted synthetic fixtures. No test execution."""
from collections import Counter
import json
import os
from pathlib import Path, PureWindowsPath
import stat

import pytest


def confined_output(root: Path, value: str) -> Path:
    """Reject traversal and reparse points before resolving a destination."""
    root = Path(root)
    path = Path(value)
    windows = PureWindowsPath(value)
    if ".." in windows.parts or ".." in path.parts:
        raise ValueError("audit output must stay inside synthetic root")
    if windows.drive and (os.name != "nt" or windows.drive.startswith("\\\\")):
        raise ValueError("audit output must stay inside synthetic root")
    candidate = path if path.is_absolute() else root / path
    for endpoint in (root, candidate):
        for part in (endpoint, *endpoint.parents):
            if part.is_symlink():
                raise ValueError("audit output must stay inside synthetic root")
            if part.exists():
                tag = getattr(part.lstat(), "st_reparse_tag", 0)
                if tag in (stat.IO_REPARSE_TAG_MOUNT_POINT,
                           stat.IO_REPARSE_TAG_SYMLINK):
                    raise ValueError("audit output must stay inside synthetic root")
    resolved_root = root.resolve(strict=True)
    resolved = candidate.resolve()
    if not resolved.is_relative_to(resolved_root) or resolved == resolved_root:
        raise ValueError("audit output must stay inside synthetic root")
    if not resolved.parent.is_dir() or resolved.exists():
        raise ValueError("audit output requires a new file in an existing directory")
    return resolved


class AuditPlugin:
    """Root is explicitly supplied by the trusted embedding caller."""

    def __init__(self, root):
        self.root = Path(root).resolve(strict=True)
        self.output = None
        self.limit = None

    def pytest_addoption(self, parser):
        group = parser.getgroup("collection audit")
        group.addoption("--audit-output", help="New JSON file under synthetic root")
        group.addoption("--audit-limit", help="Nonnegative per-file count ceiling")

    def pytest_configure(self, config):
        raw_limit = config.getoption("audit_limit")
        if raw_limit is not None:
            if not raw_limit.isascii() or not raw_limit.isdecimal():
                raise pytest.UsageError("audit limit must be a nonnegative integer")
            try:
                self.limit = int(raw_limit)
            except ValueError:
                raise pytest.UsageError("audit limit must be a nonnegative integer") from None
        value = config.getoption("audit_output")
        if value is None:
            return
        if not config.option.collectonly:
            raise pytest.UsageError("audit output requires --collect-only")
        if config.rootpath.resolve() != self.root:
            raise pytest.UsageError("audit root must equal synthetic root")
        try:
            self.output = confined_output(self.root, value)
        except ValueError as exc:
            raise pytest.UsageError(str(exc)) from None

    def pytest_collection_finish(self, session):
        if self.output is None or session.testsfailed:
            return
        counts = Counter()
        for item in session.items:
            path = item.path.resolve(strict=True)
            if not path.is_relative_to(self.root):
                raise pytest.UsageError("audit item must stay inside synthetic root")
            counts[path.relative_to(self.root).as_posix()] += 1
        report = {"files": [
            {"path": path, "count": count,
             "over_budget": self.limit is not None and count > self.limit}
            for path, count in sorted(counts.items())]}
        # Recheck immediately before exclusive creation; trusted, nonconcurrent tree.
        destination = confined_output(self.root, str(self.output))
        with destination.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(json.dumps(report, separators=(",", ":")) + "\n")
