"""Export permitted earnings-call passages for the configured companies and events."""

from financial_evidence.collectors.sec.pipeline import main_for


def main() -> int:
    return main_for("earnings")


if __name__ == "__main__":
    raise SystemExit(main())
