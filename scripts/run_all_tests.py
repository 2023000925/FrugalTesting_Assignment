r"""
Run all automated test suites (Q1, Q2, Q3) sequentially and save HTML + JSON summary reports.
Usage:
    .\.venv\Scripts\python.exe scripts\run_all_tests.py
"""

import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

SUITES = [
    {
        "id": "Q1",
        "name": "Q1 – Dynamic HTML5 Canvas State Drift",
        "path": ROOT / "Q1_Canvas_Automation" / "tests" / "test_q1_canvas.py",
        "html": ROOT / "Q1_Canvas_Automation" / "reports" / "pytest_report.html",
        "junit": ROOT / "Q1_Canvas_Automation" / "test-results" / "junit.xml",
    },
    {
        "id": "Q2",
        "name": "Q2 – Cryptographic Replay API Security",
        "path": ROOT / "Q2_API_Security" / "tests" / "test_q2_replay_security.py",
        "html": ROOT / "Q2_API_Security" / "reports" / "pytest_report.html",
        "junit": ROOT / "Q2_API_Security" / "test-results" / "junit.xml",
    },
    {
        "id": "Q3",
        "name": "Q3 – Sealed Shadow DOM Pathfinding",
        "path": ROOT / "Q3_Shadow_DOM" / "tests" / "test_q3_shadow_dom.py",
        "html": ROOT / "Q3_Shadow_DOM" / "reports" / "pytest_report.html",
        "junit": ROOT / "Q3_Shadow_DOM" / "reports" / "junit.xml",
    },
]


def main():
    summary = []
    overall_ok = True

    for suite in SUITES:
        suite["html"].parent.mkdir(parents=True, exist_ok=True)
        suite["junit"].parent.mkdir(parents=True, exist_ok=True)
        print(f"\n{'=' * 70}\nRunning {suite['name']}\n{'=' * 70}", flush=True)
        t0 = time.perf_counter()
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                str(suite["path"]),
                "-v",
                f"--html={suite['html']}",
                "--self-contained-html",
                f"--junitxml={suite['junit']}",
            ],
            cwd=str(ROOT),
        )
        duration_s = round(time.perf_counter() - t0, 2)
        passed = proc.returncode == 0
        if not passed:
            overall_ok = False
        summary.append(
            {
                "id": suite["id"],
                "name": suite["name"],
                "exit_code": proc.returncode,
                "status": "PASS" if passed else "FAIL",
                "duration_seconds": duration_s,
                "html_report": str(suite["html"].relative_to(ROOT)),
            }
        )

    out_path = ROOT / "Documentation" / "latest_test_summary.json"
    out_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    print(f"\n{'=' * 70}\nFINAL SUMMARY\n{'=' * 70}")
    for row in summary:
        print(f"  {row['id']}: {row['status']} ({row['duration_seconds']}s) -> {row['html_report']}")
    sys.exit(0 if overall_ok else 1)


if __name__ == "__main__":
    main()
