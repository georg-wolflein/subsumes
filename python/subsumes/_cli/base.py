"""The commit that the checkout is compared with: which files it has, and what is in them."""

import subprocess
from collections.abc import Sequence
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path, PurePosixPath
from typing import Self

from subsumes._cli.compare import Entry, Settings, compare


class GitError(Exception):
    """Git could not do what the comparison needs. The message is what git said."""


def git(directory: Path, *arguments: str) -> bytes:
    """Runs git in ``directory`` and returns what it prints."""
    try:
        done = subprocess.run(["git", *arguments], cwd=directory, capture_output=True, check=False)
    except FileNotFoundError:
        if not directory.is_dir():
            raise
        raise GitError("git is not installed") from None
    if done.returncode != 0:
        said = done.stderr.decode(errors="replace").strip()
        raise GitError(f"git {arguments[0]} failed: {said}")
    return done.stdout


@dataclass(frozen=True, slots=True)
class Base:
    """A commit, seen from a folder of a checkout. Every path is relative to that folder."""

    directory: Path
    commit: str

    @classmethod
    def find(cls, directory: Path, ref: str) -> Self:
        """Resolve a local revision without fetching from a remote."""
        commit = git(directory, "rev-parse", "--verify", "--end-of-options", f"{ref}^{{commit}}")
        return cls(directory, commit.decode().strip())

    def paths(self) -> Sequence[str]:
        """Only regular files, excluding symlinks and submodule commits."""
        listed = git(self.directory, "ls-tree", "-r", "-z", self.commit)
        return [
            record.split(b"\t", 1)[1].decode(errors="surrogateescape")
            for record in listed.split(b"\0")
            if record.startswith((b"100644 ", b"100755 "))
        ]

    def read(self, path: str) -> bytes:
        """What the file at ``path`` holds in the commit."""
        return git(self.directory, "show", f"{self.commit}:./{path}")

    def changes(self, patterns: Sequence[str], settings: Settings) -> Sequence[Entry]:
        """Compare matching files, including untracked schemas generated in the checkout."""
        before = {path for path in self.paths() if matches(path, patterns)}
        now = self._working_files(patterns)
        entries: list[Entry] = []
        for path in sorted(before | now):
            old = self.read(path) if path in before else None
            new = (self.directory / path).read_bytes() if path in now else None
            entry = compare(path, old, new, settings)
            if entry is not None:
                entries.append(entry)
        return entries

    def _working_files(self, patterns: Sequence[str]) -> set[str]:
        """Walk only matching folders, without following links or entering other checkouts."""
        found: set[str] = set()
        for root, dirs, files in self.directory.walk():
            if root != self.directory and (".git" in dirs or ".git" in files):
                dirs.clear()
                continue
            relative = root.relative_to(self.directory)
            dirs[:] = [
                name
                for name in dirs
                if name != ".git"
                and matches((relative / name).as_posix(), patterns, directory=True)
                and not (root / name).is_junction()
            ]
            # Path.walk lists symlinks to directories among the files.
            for name in files:
                path = (relative / name).as_posix()
                if name != ".git" and matches(path, patterns):
                    file = root / name
                    if not file.is_symlink() and file.is_file():
                        found.add(path)
        return found


def patterns(values: Sequence[str]) -> Sequence[str]:
    """Normalize patterns relative to the working directory on every platform."""
    result: list[str] = []
    for value in values:
        path = PurePosixPath(value)
        if (
            not path.parts
            or path.is_absolute()
            or ".." in path.parts
            or "\\" in value
            or ":" in path.parts[0]
            or ".git" in path.parts
        ):
            raise ValueError(f"the pattern {value!r} must be relative to the checkout")
        if any("**" in part and part != "**" for part in path.parts):
            raise ValueError("** must be a whole path component")
        # A trailing ** also matches the folder itself. Require a file beneath it.
        result.append((path / "*" if path.name == "**" else path).as_posix())
    if not result:
        raise ValueError("expected at least one file pattern")
    return result


def matches(path: str, patterns: Sequence[str], *, directory: bool = False) -> bool:
    """Does a pattern match the file, or could it match a file below the directory?"""
    parts = path.split("/")
    for pattern in patterns:
        # Keep the possible positions after each component. A ** can consume any
        # number of components, including zero, starting at the earliest position.
        positions = {0}
        for component in pattern.split("/"):
            if directory and len(parts) in positions:
                return True
            if component == "**":
                positions = set(range(min(positions), len(parts) + 1))
            else:
                positions = {
                    i + 1 for i in positions if i < len(parts) and fnmatchcase(parts[i], component)
                }
            if not positions:
                break
        if not directory and len(parts) in positions:
            return True
    return False
