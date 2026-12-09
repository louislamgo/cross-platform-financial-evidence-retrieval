"""Local corpus configuration shared by the web and import commands."""

import os
from pathlib import Path

from dotenv import dotenv_values

CORPUS_VARIABLE = "FINANCIAL_EVIDENCE_FILES"


def configured_value(name: str) -> str | None:
    """Prefer an exported variable, then a value from the local .env file."""
    if name in os.environ:
        return os.environ[name]
    return dotenv_values(".env").get(name)


def sample_path() -> Path:
    """Find the demo corpus in a wheel or an editable checkout."""
    package = Path(__file__).resolve().parent
    bundled = package / "demo.jsonl"
    if bundled.is_file():
        return bundled
    return package.parents[1] / "data" / "samples" / "demo.jsonl"


def corpus_paths() -> tuple[Path, ...]:
    """Read configured paths or use the invented demo corpus when unset."""
    configured = configured_value(CORPUS_VARIABLE)
    if configured is None:
        return (sample_path(),)
    return tuple(Path(path.strip()) for path in configured.split(os.pathsep) if path.strip())
