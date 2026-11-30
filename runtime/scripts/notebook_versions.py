"""Check or refresh stable notebook IDs, revisions, and content fingerprints."""

import argparse
import hashlib
import os
import re
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SKIP_DIRECTORIES = {"artifacts", "node_modules", "__pycache__"}
# Versioned data (for example a vocabulary pack's CHANGES.md) lives under assets/data and is not a notebook page.
SKIP_PATH_TAILS = {("assets", "data")}
# The repository's front page for visitors is not a notebook page; the notebook index is NOTEBOOK.md.
SKIP_ROOT_FILES = {"README.md"}
HEADER = re.compile(r"\A---\n.*?\n---\n", re.DOTALL)
ID = re.compile(r"voice-agent(?:\.[a-z0-9]+(?:-[a-z0-9]+)*)+")
SHA256 = re.compile(r"[0-9a-f]{64}")


def field(header: str, key: str) -> re.Match[str]:
    matches = list(re.finditer(rf"^{key}:[ \t]*([^\n]*)$", header, re.MULTILINE))
    if len(matches) != 1:
        raise ValueError(f"expected exactly one {key} field")
    return matches[0]


def inspect_document(text: str, update: bool) -> tuple[str, int, str | None]:
    match = HEADER.match(text)
    if match is None:
        raise ValueError("missing YAML frontmatter")
    header = match[0]
    doc_id = field(header, "id")[1]
    version = field(header, "version")
    digest = field(header, "content_sha256")
    if not ID.fullmatch(doc_id):
        raise ValueError("id must use the voice-agent namespace and lowercase slug segments")
    if not re.fullmatch(r"[1-9][0-9]*", version[1]):
        raise ValueError("version must be a positive integer")
    for required in ("type", "title", "description"):
        if not field(header, required)[1].strip():
            raise ValueError(f"{required} must have a value")
    sections = field(header, "sections")
    if sections[1] or not re.match(r"[ \t]+[a-z0-9-]+:[ \t]+\S", header[sections.end() + 1:]):
        raise ValueError("sections must contain a heading anchor and description")
    if digest[1] != "pending" and not SHA256.fullmatch(digest[1]):
        raise ValueError("content_sha256 must be a lowercase SHA-256 or pending for a new file")

    revision = int(version[1])
    if digest[1] == "pending" and revision != 1:
        raise ValueError("a pending fingerprint is only valid at version 1")
    before_hash = text[:digest.start()]
    after_hash = text[digest.end() + 1:]
    fingerprint = hashlib.sha256((before_hash + after_hash).encode("utf-8")).hexdigest()
    if fingerprint == digest[1]:
        return doc_id, revision, None
    if not update:
        raise ValueError(f"{doc_id} version {revision} needs a fingerprint update")

    if digest[1] != "pending":
        revision += 1
        replacement = str(revision)
        # The version may appear on either side of the fingerprint line.
        if version.start() < digest.start():
            before_hash = before_hash[:version.start(1)] + replacement + before_hash[version.end(1):]
        else:
            offset = digest.end() + 1
            start, end = version.start(1) - offset, version.end(1) - offset
            after_hash = after_hash[:start] + replacement + after_hash[end:]
        fingerprint = hashlib.sha256((before_hash + after_hash).encode("utf-8")).hexdigest()

    return doc_id, revision, f"{before_hash}content_sha256: {fingerprint}\n{after_hash}"


def write_document(path: Path, text: str) -> None:
    output = tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="\n", dir=path.parent, delete=False
    )
    temporary = Path(output.name)
    try:
        with output:
            output.write(text)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def run(root: Path, update: bool) -> tuple[int, int]:
    seen = {}
    changes = []
    for folder, directories, files in os.walk(root):
        directories[:] = sorted(
            name for name in directories
            if not name.startswith(".") and name not in SKIP_DIRECTORIES
            and Path(folder, name).parts[-2:] not in SKIP_PATH_TAILS
        )
        for filename in sorted(files):
            path = Path(folder, filename)
            if path.suffix.lower() != ".md" or path.is_symlink():
                continue
            if Path(folder) == root and filename in SKIP_ROOT_FILES:
                continue
            try:
                doc_id, revision, text = inspect_document(path.read_text(encoding="utf-8"), update)
            except ValueError as error:
                raise ValueError(f"{path.relative_to(root)}: {error}") from error
            if doc_id in seen:
                raise ValueError(f"duplicate id {doc_id}: {seen[doc_id]} and {path.relative_to(root)}")
            seen[doc_id] = path.relative_to(root)
            if text is not None:
                changes.append((path, revision, text))

    for path, revision, text in changes:
        write_document(path, text)
        print(f"Updated {path.relative_to(root)} to version {revision}")
    return len(seen), len(changes)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--update", action="store_true", help="stamp new or changed documents")
    try:
        checked, updated = run(ROOT, parser.parse_args().update)
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(f"Checked {checked} Markdown documents, updated {updated}")


if __name__ == "__main__":
    main()
