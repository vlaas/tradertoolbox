"""The licence policy of tools/licences.py (QA-07)."""

import json
from pathlib import Path

import pytest

from licences import (
    expression_allowed,
    installed_differences,
    licence_allowed,
    lock_packages,
    violations,
)


@pytest.mark.parametrize(
    "expression",
    ["MIT", "(MIT)", "MIT OR GPL-3.0", "(Apache-2.0 AND BSD-3-Clause)", "(MIT OR CC0-1.0)",
     "GPL-2.0 OR (MIT AND ISC)"],
)  # fmt: skip
def test_allowed_expressions(expression: str) -> None:
    assert expression_allowed(expression)


@pytest.mark.parametrize(
    "expression",
    ["MPL-2.0", "(MIT AND CC-BY-3.0)", "MIT AND GPL-3.0", "Apache-2.0 WITH LLVM-exception",
     "(MIT", "MIT)", "MIT OR", "AND MIT", "", "MIT*", "UNKNOWN"],
)  # fmt: skip
def test_refused_expressions(expression: str) -> None:
    assert not expression_allowed(expression)


def test_metadata_spellings() -> None:
    assert licence_allowed("3-Clause BSD License")
    assert licence_allowed("MIT License; Apache Software License")
    assert not licence_allowed("MIT License; Mozilla Public License 2.0 (MPL 2.0)")
    assert not licence_allowed("")


def test_exception_needs_the_name_and_the_same_licence() -> None:
    assert violations("python", [("hypothesis", "1", "MPL-2.0")]) == []
    assert violations("python", [("hypothesis", "1", "GPL-3.0")]) != []
    assert violations("python", [("other", "1", "MPL-2.0")]) != []


def test_own_package_is_not_a_dependency() -> None:
    assert violations("python", [("s3t", "0.0.1", "UNKNOWN")]) == []
    assert violations("npm", [("s3t-frontend", "0.0.1", "UNLICENSED")]) == []


LOCK = {
    "packages": {
        "": {"name": "s3t-frontend", "version": "0.0.1"},
        "node_modules/svelte": {"version": "5.57.3", "license": "MIT"},
        "node_modules/@scope/tool": {"version": "1.2.3", "license": "(MIT OR CC0-1.0)"},
        "node_modules/svelte/node_modules/inner": {"version": "0.1.0", "license": "ISC"},
        "node_modules/silent": {"version": "2.0.0"},
        "node_modules/odd": {"version": "3.0.0", "license": {"type": "MIT"}},
        "node_modules/linked": {"link": True, "resolved": "../elsewhere"},
    }
}


def test_the_lock_names_every_package_with_its_licence() -> None:
    assert sorted(lock_packages(LOCK)) == [
        ("@scope/tool", "1.2.3", "(MIT OR CC0-1.0)"),
        ("inner", "0.1.0", "ISC"),
        # No licence in the lock, or one that is no text: unknown, which nothing allows.
        ("odd", "3.0.0", "UNKNOWN"),
        ("silent", "2.0.0", "UNKNOWN"),
        ("svelte", "5.57.3", "MIT"),
    ]
    refused = violations("npm", lock_packages(LOCK))
    assert [line.split(":")[1].split()[0] for line in refused] == ["odd", "silent"]
    assert lock_packages({}) == []


def test_an_installed_package_must_say_what_the_lock_says(tmp_path: Path) -> None:
    def install(path: str, manifest: dict[str, object] | str) -> None:
        folder = tmp_path / path
        folder.mkdir(parents=True)
        text = manifest if isinstance(manifest, str) else json.dumps(manifest)
        (folder / "package.json").write_text(text, encoding="utf-8")

    install("node_modules/svelte", {"name": "svelte", "license": "MIT"})
    install("node_modules/svelte/node_modules/inner", {"name": "inner", "license": "GPL-3.0"})
    # Without a licence of its own, or not readable: nothing to compare.
    install("node_modules/silent", {"name": "silent"})
    install("node_modules/odd", "not json")
    # @scope/tool is not installed here: a package of another platform.
    assert installed_differences(LOCK, tmp_path) == [
        "npm: inner 0.1.0: the lock says 'ISC', the installed package says 'GPL-3.0'"
    ]
    assert installed_differences(LOCK, tmp_path / "nowhere") == []
