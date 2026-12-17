#!/usr/bin/env python3
"""Run the pre-publication audit:  cd backend && uv run python ../scripts/audit_repo.py   (exit 1 on any FAIL)"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))
from app.repo_audit import audit_repo  # noqa: E402

root = Path(__file__).resolve().parent.parent
findings = audit_repo(root)
for f in findings:
    print(f"{f.level}: {f.what}  [{f.where}]")
fails = [f for f in findings if f.level == "FAIL"]
print(f"audit: {len(fails)} FAIL, {len(findings) - len(fails)} WARN")
sys.exit(1 if fails else 0)
