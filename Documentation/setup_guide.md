# Beginner-Friendly Setup Guide (Windows PowerShell)

## 1. Required Software
- **Python 3.12+** (if not installed on a new machine, run `winget install Python.Python.3.12 --source winget`)
- **Node.js 20+** (already installed here: `v24.14.1`)
- **Git** (already installed here: `2.56.1`)
- **VS Code / Antigravity** (recommended IDE)

## 2. Project Folder Location
```powershell
cd C:\Users\HP\.gemini\antigravity\scratch\FrugalTesting_Assignment
```

## 3. Environment Setup (Fresh Machine)
```powershell
# Create virtual environment
python -m venv .venv

# Install Python packages
.\.venv\Scripts\pip.exe install -r requirements.txt

# Install Playwright Chromium browser
.\.venv\Scripts\python.exe -m playwright install chromium

# Install Q2 Node.js Express server packages
cd Q2_API_Security\server
npm install
cd ..\..

# Create your local .env from template (optional — tests also generate isolated runtime secrets)
Copy-Item .env.example .env
```

> On this machine, `.venv`, Python packages, and Q2 `node_modules` have **already been set up** for you.
