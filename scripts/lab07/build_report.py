"""Builds docs/lab07/report_lab_07.pdf: AI section from AI_USAGE.md + typst compile.

Usage: uv run python scripts/lab07/build_report.py
All numbers in report_lab_07.typ come from docs/lab07/output/ and docs/lab07/results.md.
"""

import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from typst_utils import ROOT, ai_section  # noqa: E402

docs = ROOT / "docs" / "lab07"
(docs / "ai_usage.typ").write_text(ai_section(7) + "\n", encoding="utf-8")
subprocess.run(["typst", "compile", "report_lab_07.typ", "report_lab_07.pdf"], cwd=docs, check=True)
print("Written docs/lab07/report_lab_07.pdf")
