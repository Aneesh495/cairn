#!/usr/bin/env python3
"""Create and verify a relocatable source kit for Cairn's offline recovery.

The kit contains checked-in source, tests and documentation only. Generated
acceptance receipts, archives, compiler state and local datasets are excluded.
The detached walkthrough only uses the existing deterministic synthetic demo.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
from pathlib import Path
import subprocess
import tarfile
import tempfile

from bootstrap import compiler

ROOT = Path(__file__).resolve().parents[1]
ROOT_FILES = (
    ".editorconfig", ".gitattributes", "LICENSE", "Makefile", "README.md",
    "SECURITY.md", "cairn.nimble", "config.nims",
)
SOURCE_DIRS = ("src", "tests", "tools", "docs", "examples", "bench")
SOURCE_SUFFIXES = {".nim", ".nims", ".py", ".md", ".jpg"}


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def selected_paths(root: Path) -> list[str]:
    selected = set(ROOT_FILES)
    for directory in SOURCE_DIRS:
        for path in (root / directory).rglob("*"):
            if "__pycache__" in path.parts:
                continue
            if path.is_symlink():
                raise ValueError(f"unexpected source symlink: {path}")
            if path.is_file() and (
                path.suffix in SOURCE_SUFFIXES or path == root / "tools/nim"
            ):
                selected.add(path.relative_to(root).as_posix())
    for name in selected:
        path = root / name
        if not path.is_file() or path.is_symlink():
            raise ValueError(f"missing or nonregular source: {name}")
    # In the checkout, check that the source kit exactly matches the intended
    # tracked roots, not an accidental local file.
    if (root / ".git").exists():
        tracked = set(subprocess.check_output(
            ["git", "ls-files", "-z", "--", *ROOT_FILES, *SOURCE_DIRS],
            cwd=root,
        ).decode().rstrip("\0").split("\0"))
        if tracked != selected:
            raise ValueError(
                f"source inventory mismatch: missing={sorted(tracked-selected)} "
                f"extra={sorted(selected-tracked)}"
            )
    return sorted(selected)


def inputs(root: Path) -> dict[str, bytes]:
    return {name: (root / name).read_bytes() for name in selected_paths(root)}


def manifest(files: dict[str, bytes]) -> bytes:
    return "".join(
        f"{digest(data)}  {name}\n" for name, data in sorted(files.items())
    ).encode()


def make_kit(root: Path) -> bytes:
    files = inputs(root)
    records = {**files, "SHA256SUMS": manifest(files)}
    result = io.BytesIO()
    with tarfile.open(fileobj=result, mode="w", format=tarfile.USTAR_FORMAT) as archive:
        for name, data in sorted(records.items()):
            entry = tarfile.TarInfo("cairn-source/" + name)
            entry.size = len(data)
            entry.mode = 0o755 if name == "tools/nim" else 0o644
            entry.mtime = entry.uid = entry.gid = 0
            archive.addfile(entry, io.BytesIO(data))
    return result.getvalue()


def validate_tree(root: Path, expected: dict[str, bytes]) -> None:
    actual = inputs(root)
    if actual.keys() != expected.keys():
        raise ValueError("detached source inventory differs")
    if manifest(actual) != (root / "SHA256SUMS").read_bytes():
        raise ValueError("detached source digest mismatch")
    if actual != expected:
        raise ValueError("detached source differs from checked-out bytes")


def run() -> None:
    expected = inputs(ROOT)
    package = make_kit(ROOT)
    if package != make_kit(ROOT):
        raise AssertionError("source kit generation is not reproducible")
    toolchain = compiler().resolve()
    environment = {**os.environ, "CAIRN_OFFLINE": "1"}
    with tempfile.TemporaryDirectory(prefix="cairn detached ") as directory:
        workspace = Path(directory)
        with tarfile.open(fileobj=io.BytesIO(package), mode="r:") as archive:
            archive.extractall(workspace, filter="data")
        detached = workspace / "cairn-source"
        validate_tree(detached, expected)
        if make_kit(detached) != package:
            raise AssertionError("relocated source kit is not byte-identical")
        # One negative control ensures the manifest validator actually checks bytes.
        marker = detached / "config.nims"
        original = marker.read_bytes()
        try:
            marker.write_bytes(original + b"\n# modified for digest control\n")
            try:
                validate_tree(detached, expected)
            except ValueError as error:
                if str(error) != "detached source digest mismatch":
                    raise
            else:
                raise AssertionError("modified source accepted")
        finally:
            marker.write_bytes(original)
        validate_tree(detached, expected)
        subprocess.run(
            ["make", f"NIM={toolchain}", "build", "test"],
            cwd=detached, env=environment, check=True,
        )
        executable = detached / "bin/cairn"
        version = subprocess.check_output([executable, "--version"], text=True).strip()
        declared = re.search(r'^version\s*=\s*"([^"]+)"', (detached / "cairn.nimble").read_text(), re.MULTILINE)
        if declared is None or version != "cairn " + declared.group(1):
            raise AssertionError(f"unexpected version: {version}")
        demo = workspace / "synthetic-demo"
        result = json.loads(subprocess.check_output(
            [executable, "demo", demo], cwd=workspace, env=environment,
        ))
        if result["byte_comparison"] != "passed" or result["restored_files"] != 4:
            raise AssertionError("detached walkthrough did not restore four files")
        source, restored = demo / "source", demo / "restored"
        files = ("measurements/run-a.bin", "measurements/run-b.bin",
                 "notes/readme.txt", "notes/events.log")
        for name in files:
            if digest((source / name).read_bytes()) != digest((restored / name).read_bytes()):
                raise AssertionError(f"independent detached byte mismatch: {name}")
        if not (restored / "empty").is_dir():
            raise AssertionError("detached restore omitted the empty directory")
        if os.readlink(restored / "latest") != os.readlink(source / "latest"):
            raise AssertionError("detached restore changed the fixture link")
        damage = json.loads((demo / "damage.json").read_text())
        if damage["lost_files"] != 0 or damage["recoverable_files"] != 4:
            raise AssertionError("unexpected synthetic recovery classification")
        report = (demo / "report.html").read_text()
        if "Exact minimum additional losses: 1" not in report:
            raise AssertionError("detached report omitted the exact loss frontier")
    output = ROOT / "build/source-kit"
    output.mkdir(parents=True, exist_ok=True)
    (output / "cairn-source.tar").write_bytes(package)
    receipt = {
        "source_files": len(expected), "archive_bytes": len(package),
        "archive_sha256": digest(package), "repacked_identically": True,
        "modified_source_rejected": True, "offline_detached_native_tests": True,
        "independent_restored_file_checks": len(files),
        "empty_directory_and_link_preserved": True,
        "exact_loss_frontier_present": True,
    }
    (output / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    run()
