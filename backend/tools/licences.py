"""The licence check (QA-07): every dependency of backend/ and frontend/, runtime and
development, carries an allowed licence or is a named exception.

    uv run python tools/licences.py

The licences of the backend are collected by pip-licenses (its environment, with its system
packages). Those of the frontend are read from ``frontend/package-lock.json``, which states
the licence of every package it locks: the packages of every platform, also those that are not
installed on this machine. Where a package is installed, its own ``package.json`` must say the
same as the lock. The policy is applied here, not by a tool: an SPDX expression is evaluated
properly, so ``MIT AND CC-BY-3.0`` needs both parts allowed and ``MIT OR CC0-1.0`` needs one.

Decided 2026-11-22. The lists below are also given under QA-07 in the technical requirements.

Decided 2026-12-04 (owner): the frontend's licences come from the lock, not from
license-checker-rseidelsohn. That tool brought 129 of the 268 locked packages, npm's own
internals among them, and every advisory that ``make audit`` found; newer versions did not
cure them. The lock's licences were the tool's for all 238 installed packages on that day.
"""

import json
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]

# Permissive licences, as SPDX identifiers and as the metadata spellings Python packages use.
ALLOWED = frozenset(
    {
        "MIT",
        "Apache-2.0",
        "BSD-2-Clause",
        "BSD-3-Clause",
        "ISC",
        "0BSD",
        "Zlib",
        "PSF-2.0",
        "Python-2.0",
        "BlueOak-1.0.0",
        "CC0-1.0",
        # Trove classifiers, as pip-licenses reports them.
        "MIT License",
        "Apache Software License",
        "BSD License",
        "3-Clause BSD License",
        "ISC License (ISCL)",
        "Python Software Foundation License",
    }
)


@dataclass(frozen=True)
class Exception_:
    licence: str
    """The licence exactly as reported: a change of licence ends the exception."""
    reason: str


_MPL_LIGHTNINGCSS = Exception_(
    "MPL-2.0", "build tool of Vite, used unmodified, not part of the built app"
)
_MPL_AXE = "accessibility checks of the browser suite; development only, used unmodified"

EXCEPTIONS: dict[str, dict[str, Exception_]] = {
    "python": {
        "hypothesis": Exception_("MPL-2.0", "development only, used unmodified"),
        # Decided 2026-11-22 (WP-0.3): brought in by httpx; reported by its classifier.
        "certifi": Exception_(
            "Mozilla Public License 2.0 (MPL 2.0)",
            "CA certificate bundle of httpx, data used unmodified",
        ),
        # Decided 2026-11-26 (WP-0.7): brought in by argon2-cffi. MIT without the duty to name
        # the author.
        "cffi": Exception_("MIT-0", "the binding of argon2-cffi to its C code, used unmodified"),
    },
    "npm": {
        "lightningcss": _MPL_LIGHTNINGCSS,
        # Its platform binaries, every one the lock names; only the one for the running
        # machine is installed.
        **{
            f"lightningcss-{platform}": _MPL_LIGHTNINGCSS
            for platform in (
                "android-arm64",
                "darwin-x64",
                "darwin-arm64",
                "freebsd-x64",
                "linux-arm-gnueabihf",
                "linux-x64-gnu",
                "linux-x64-musl",
                "linux-arm64-gnu",
                "linux-arm64-musl",
                "win32-arm64-msvc",
                "win32-x64-msvc",
            )
        },
        # Decided 2026-11-27 (owner, WP-0.8 review): the accessibility checks of the browser suite
        # (plan 3.5), as the backtester viewer has them.
        "@axe-core/playwright": Exception_("MPL-2.0", _MPL_AXE),
        "axe-core": Exception_("MPL-2.0", _MPL_AXE),
        # Decided 2026-11-27 (owner, WP-0.8 review): the font of prices, as in the mock-ups.
        "@fontsource/jetbrains-mono": Exception_(
            "OFL-1.1", "the font of prices, in the built app, used unmodified"
        ),
    },
}

# The projects themselves are not dependencies; their licence is still open.
OWN_PACKAGES = {"python": {"s3t"}, "npm": {"s3t-frontend"}}

_TOKEN = re.compile(r"\(|\)|[^\s()]+")


def expression_allowed(expression: str, allowed: frozenset[str] = ALLOWED) -> bool:
    """Whether an SPDX licence expression is satisfied by the allowed set.

    OR needs one side, AND needs both; ``X WITH Y`` counts as one licence that must itself be
    allowed. Anything that does not parse is not allowed.
    """
    tokens = _TOKEN.findall(expression)
    pos = 0

    def peek() -> str | None:
        return tokens[pos] if pos < len(tokens) else None

    def take() -> str:
        nonlocal pos
        if pos >= len(tokens):
            raise ValueError("unexpected end")
        pos += 1
        return tokens[pos - 1]

    def parse_or() -> bool:
        result = parse_and()
        while peek() == "OR":
            take()
            right = parse_and()
            result = result or right
        return result

    def parse_and() -> bool:
        result = parse_atom()
        while peek() == "AND":
            take()
            right = parse_atom()
            result = result and right
        return result

    def parse_atom() -> bool:
        token = take()
        if token == "(":
            result = parse_or()
            if take() != ")":
                raise ValueError("unbalanced parenthesis")
            return result
        if token in {")", "AND", "OR", "WITH"}:
            raise ValueError(f"unexpected {token}")
        if peek() == "WITH":
            take()
            token = f"{token} WITH {take()}"
        return token in allowed

    try:
        result = parse_or()
    except ValueError:
        return False
    return result and pos == len(tokens)


def licence_allowed(reported: str, allowed: frozenset[str] = ALLOWED) -> bool:
    """A reported licence string: one metadata spelling, an SPDX expression, or several
    classifiers joined by "; " (then every one must be allowed)."""
    parts = [p.strip() for p in reported.split(";") if p.strip()]
    return bool(parts) and all(p in allowed or expression_allowed(p, allowed) for p in parts)


Package = tuple[str, str, str]
"""Name, version, reported licence."""


def violations(ecosystem: str, packages: list[Package]) -> list[str]:
    exceptions = EXCEPTIONS[ecosystem]
    found = []
    for name, version, reported in sorted(packages):
        if name in OWN_PACKAGES[ecosystem] or licence_allowed(reported):
            continue
        exception = exceptions.get(name)
        if exception is not None and exception.licence == reported:
            continue
        found.append(f"{ecosystem}: {name} {version}: {reported!r} is not allowed")
    return found


def python_packages() -> list[Package]:
    out = subprocess.run(
        ["pip-licenses", "--from=mixed", "--with-system", "--format=json"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    return [(p["Name"], p["Version"], p["License"]) for p in json.loads(out)]


def lock_packages(lock: dict) -> list[Package]:
    """The packages of an npm lock file with the licence it states for each. The project itself
    is left out. A package without a licence in the lock is UNKNOWN, which nothing allows."""
    packages = []
    for path, entry in lock.get("packages", {}).items():
        if path == "" or entry.get("link"):
            continue
        licence = entry.get("license")
        packages.append(
            (
                path.rpartition("node_modules/")[2],
                str(entry.get("version", "")),
                licence if isinstance(licence, str) and licence else "UNKNOWN",
            )
        )
    return packages


def installed_differences(lock: dict, root: Path) -> list[str]:
    """Where an installed package states another licence than the lock does. The lock has the
    licence from the registry's record of the package; what is installed is the package itself.
    A package that is not installed here (another platform's) is not looked at."""
    found = []
    for path, entry in sorted(lock.get("packages", {}).items()):
        manifest = root / path / "package.json"
        if path == "" or not manifest.is_file():
            continue
        try:
            installed = json.loads(manifest.read_text(encoding="utf-8")).get("license")
        except ValueError:
            installed = None
        locked = entry.get("license")
        if isinstance(installed, str) and installed != locked:
            name = path.rpartition("node_modules/")[2]
            found.append(
                f"npm: {name} {entry.get('version', '')}: the lock says {locked!r}, "
                f"the installed package says {installed!r}"
            )
    return found


def read_lock() -> dict:
    lock = REPO / "frontend" / "package-lock.json"
    return dict(json.loads(lock.read_text(encoding="utf-8")))


def main() -> int:
    lock = read_lock()
    python, npm = python_packages(), lock_packages(lock)
    problems = (
        violations("python", python)
        + violations("npm", npm)
        + installed_differences(lock, REPO / "frontend")
    )
    if problems:
        print("licences: not allowed and not a named exception (tools/licences.py):")
        for line in problems:
            print(f"  {line}")
        return 1
    print(f"licences: {len(python)} Python and {len(npm)} npm packages allowed or excepted")
    return 0


if __name__ == "__main__":
    sys.exit(main())
