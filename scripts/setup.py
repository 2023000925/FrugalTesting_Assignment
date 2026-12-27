"""Helper setup script to install Python, Playwright Chromium, and Q2 Node dependencies."""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def run(cmd, cwd=ROOT):
    print(f"\n>>> Running: {' '.join(cmd)} (cwd={cwd})")
    subprocess.check_call(cmd, cwd=str(cwd))


def main():
    run([sys.executable, "-m", "pip", "install", "-r", "requirements.txt"])
    run([sys.executable, "-m", "playwright", "install", "chromium"])
    run(["npm", "install", "--no-audit", "--no-fund"], cwd=ROOT / "Q2_API_Security" / "server")
    print("\nSetup completed successfully!")


if __name__ == "__main__":
    main()
