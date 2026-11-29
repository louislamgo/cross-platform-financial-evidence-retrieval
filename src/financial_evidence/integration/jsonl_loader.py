"""Load a union of JSONL files and retain diagnostics for rejected rows."""

import argparse
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError

from financial_evidence.config import CORPUS_VARIABLE, corpus_paths
from financial_evidence.models.document import FinancialDocument


@dataclass(frozen=True, slots=True)
class ImportIssue:
    path: Path
    line: int | None
    message: str

    def __str__(self) -> str:
        location = str(self.path) if self.line is None else f"{self.path}:{self.line}"
        return f"{location}: {self.message}"


@dataclass(frozen=True, slots=True)
class ImportReport:
    documents: tuple[FinancialDocument, ...]
    issues: tuple[ImportIssue, ...]
    files_requested: int
    records_seen: int
    duplicates: int
    incomplete_citations: int

    def summary(self) -> str:
        return (
            f"{len(self.documents)} loaded, {self.records_seen} records read across "
            f"{self.files_requested} requested files, {self.duplicates} duplicates, "
            f"{self.incomplete_citations} incomplete citations, {len(self.issues)} issues."
        )


def load_jsonl(
    paths: str | Path | Iterable[str | Path], *, allow_incomplete: bool = True
) -> ImportReport:
    """Keep the first valid occurrence of each ID in file and line order."""
    paths = (paths,) if isinstance(paths, (str, Path)) else tuple(paths)
    documents: dict[str, FinancialDocument] = {}
    issues: list[ImportIssue] = []
    records_seen = duplicates = incomplete = 0
    for item in paths:
        path = Path(item)
        try:
            with path.open("rb") as file:
                for line_number, raw_line in enumerate(file, start=1):
                    if line_number == 1:
                        raw_line = raw_line.removeprefix(b"\xef\xbb\xbf")
                    if not raw_line.strip():
                        continue
                    records_seen += 1
                    try:
                        document = FinancialDocument.from_jsonl(
                            raw_line.decode("utf-8"), allow_incomplete=allow_incomplete
                        )
                    except UnicodeDecodeError:
                        issues.append(ImportIssue(path, line_number, "invalid UTF-8"))
                        continue
                    except ValidationError as error:
                        details = error.errors(
                            include_url=False, include_context=False, include_input=False
                        )
                        message = ", ".join(
                            f"{'.'.join(map(str, detail['loc'])) or 'record'} ({detail['type']})"
                            for detail in details
                        )
                        issues.append(ImportIssue(path, line_number, message))
                        continue
                    except ValueError:
                        issues.append(ImportIssue(path, line_number, "invalid JSON"))
                        continue
                    if document.id in documents:
                        duplicates += 1
                        issues.append(ImportIssue(path, line_number, "duplicate document ID"))
                        continue
                    documents[document.id] = document
                    incomplete += any(
                        field is None
                        for field in (document.company, document.source_type, document.source_url)
                    )
        except OSError as error:
            issues.append(ImportIssue(path, None, error.strerror or "cannot read file"))
        except ValueError:
            issues.append(ImportIssue(path, None, "invalid file path"))

    return ImportReport(
        tuple(documents.values()), tuple(issues), len(paths), records_seen, duplicates, incomplete
    )


def main() -> int:
    """Validate a corpus and print file and line diagnostics."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", metavar="FILE", nargs="*", type=Path)
    parser.add_argument("--strict", action="store_true", help="require complete citations")
    args = parser.parse_args()
    paths = args.files or corpus_paths()
    if not paths:
        parser.error(f"{CORPUS_VARIABLE} is set but contains no paths")
    report = load_jsonl(paths, allow_incomplete=not args.strict)
    for issue in report.issues:
        print(issue, file=sys.stderr)
    print(report.summary())
    return int(bool(report.issues))


if __name__ == "__main__":
    raise SystemExit(main())
