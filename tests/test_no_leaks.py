"""This repository is public: tracked text carries no local paths, sync folders, secrets, or personal email addresses.

Adapted from SamuelJWebber/abs-risk tests/test_no_leaks.py (REVIEW.md R1-2 & R1-16).
The patterns are written so that none of them matches its own source text, and no private name appears here.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]

SEP = r"(?:/|\\{1,2})"
PATTERNS = {
    "Windows user-profile path": re.compile(r"[A-Za-z]:" + SEP + r"Users" + SEP + r"[^\s/\\\"'<>]"),
    "AppData folder": re.compile(r"\bAppData" + SEP),
    "project-folder slug of a user path": re.compile(r"(?<![A-Za-z0-9])[A-Za-z]--Users-[A-Za-z0-9]"),
    "OneDrive folder": re.compile(r"\bOneDrive(?:" + SEP + r"|-[A-Z])"),
    "Unix home path": re.compile(r"(?<![\w.~-])/(?:home|Users)/[a-z][\w.-]*/"),
    "GitHub or API secret token": re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b|\bgithub_pat_[A-Za-z0-9_]{20,}\b"),
}
EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}\b")
ALLOWED_EMAIL = re.compile(
    r"@(?:users\.noreply\.github\.com|noreply\.github\.com|example\.(?:com|org|net)|anthropic\.com)$",
    re.I,
)


def candidate_files() -> list[str]:
    """Return git tracked files when inside a git checkout, plus all non-ignored repo files."""
    files: set[str] = set()
    try:
        out = subprocess.run(
            ["git", "ls-files", "-z"],
            cwd=REPO,
            capture_output=True,
            check=True,
        ).stdout
        files.update(p for p in out.decode("utf-8").split("\0") if p)
    except (OSError, subprocess.CalledProcessError):
        pass

    ignored_parts = {".git", ".venv", "__pycache__", ".pytest_cache", "macro_cal.egg-info"}
    for p in REPO.rglob("*"):
        if p.is_file() and not any(part in ignored_parts or part.endswith(".egg-info") for part in p.parts):
            files.add(p.relative_to(REPO).as_posix())
    return sorted(files)


def scan_text(text: str) -> list[tuple[str, str]]:
    """Return (rule, line) for every leak in `text`."""
    hits: list[tuple[str, str]] = []
    for line in text.splitlines():
        for name, pat in PATTERNS.items():
            if pat.search(line):
                hits.append((name, line.strip()))
        for m in EMAIL.finditer(line):
            if not ALLOWED_EMAIL.search(m.group(0)):
                hits.append(("email address", line.strip()))
    return hits


def scan_file(path: str) -> list[tuple[str, str]]:
    data = (REPO / path).read_bytes()
    if b"\0" in data[:8192]:
        return []
    return scan_text(data.decode("utf-8", errors="replace"))


def test_tracked_text_has_no_local_paths_secrets_or_personal_emails() -> None:
    found: list[str] = []
    files = candidate_files()
    assert len(files) >= 8, "Expected repository files to be scanned"
    for path in files:
        if not (REPO / path).is_file():
            continue
        for name, line in scan_file(path):
            found.append(f"{path}: {name}: {line[:160]}")
    assert not found, "leaks in repository files:\n" + "\n".join(found)


def test_the_scanner_catches_planted_leaks() -> None:
    """Each rule fires on a planted example; examples are assembled at run time so this file stays clean."""
    user, folder = "someone", "Sync"
    planted = {
        "Windows user-profile path": "C:" + "\\" + "Users" + "\\" + user + "\\" + "code",
        "AppData folder": "x/" + "App" + "Data/" + "Local/Temp",
        "project-folder slug of a user path": "c--" + "Users-" + user + "-Documents",
        "OneDrive folder": "One" + "Drive" + "/" + folder,
        "Unix home path": "/" + "home/" + user + "/data",
        "GitHub or API secret token": "gho" + "_" + ("A1b2C3d4E5" * 3),
    }
    for name, text in planted.items():
        assert name in {n for n, _ in scan_text(f"read from {text} today")}, name
    assert scan_text("mail " + user + "@" + "gmail.com")[0][0] == "email address"
    assert (
        scan_text("bot 70870645+SamuelJWebber@users.noreply.github.com and contact@example.com")
        == []
    )


@pytest.mark.repo_hygiene
def test_git_commits_carry_noreply_addresses() -> None:
    """Every commit in git history uses a GitHub noreply (or example) address."""
    try:
        out = subprocess.run(
            ["git", "log", "--format=%h %ae %ce"],
            cwd=REPO,
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("not a git checkout or no commits yet")
    bad = [
        ln
        for ln in out.splitlines()
        if any(not ALLOWED_EMAIL.search(e) for e in ln.split()[1:])
    ]
    assert not bad, "commits with a personal email address:\n" + "\n".join(bad)
