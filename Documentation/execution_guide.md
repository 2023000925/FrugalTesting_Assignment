# Beginner-Friendly Execution Guide (Windows PowerShell)

All commands assume you are inside:
```powershell
cd C:\Users\HP\.gemini\antigravity\scratch\FrugalTesting_Assignment
```

## Run All Tests (Q1 + Q2 + Q3) in One Command
```powershell
.\.venv\Scripts\python.exe scripts\run_all_tests.py
```

## Run Each Question Individually

### Q1 – Canvas Automation
```powershell
.\.venv\Scripts\python.exe -m pytest Q1_Canvas_Automation\tests\test_q1_canvas.py -v --html=Q1_Canvas_Automation\reports\pytest_report.html --self-contained-html
```
Optional manual live view:
```powershell
.\.venv\Scripts\python.exe Q1_Canvas_Automation\app\ws_server.py
# Open http://127.0.0.1:8081/index.html
```

### Q2 – Cryptographic Replay API Security
```powershell
.\.venv\Scripts\python.exe -m pytest Q2_API_Security\tests\test_q2_replay_security.py -v --html=Q2_API_Security\reports\pytest_report.html --self-contained-html
```
Optional manual server start:
```powershell
cd Q2_API_Security\server
node server.js
# Health check: http://127.0.0.1:3002/health
```

### Q3 – Shadow DOM Pathfinding
```powershell
.\.venv\Scripts\python.exe -m pytest Q3_Shadow_DOM\tests\test_q3_shadow_dom.py -v --html=Q3_Shadow_DOM\reports\pytest_report.html --self-contained-html
```
Optional manual live view:
```powershell
.\.venv\Scripts\python.exe -m http.server 8083 --directory Q3_Shadow_DOM\app
# Open http://127.0.0.1:8083/index.html
```

## Where to Find Generated Reports & Screenshots
- **Q1 Reports:** `Q1_Canvas_Automation\reports\` (`pytest_report.html`, `q1_execution_report.json`)
- **Q1 Screenshots:** `Q1_Canvas_Automation\screenshots\`
- **Q2 Reports:** `Q2_API_Security\reports\` (`pytest_report.html`, `q2_replay_report.json`, `q2_security_audit.log`)
- **Q3 Reports:** `Q3_Shadow_DOM\reports\` (`pytest_report.html`, `q3_shadow_dom_report.json`, `q3_shadow_dom_demo.png`)

## Regenerate Final DOCX & PDF Submission
```powershell
.\.venv\Scripts\python.exe scripts\generate_submission.py
```
Outputs:
- `Submission\Final_Assignment.docx`
- `Submission\Final_Assignment.pdf`
- `Submission\Bojja_Sai_Megha_Varshini_GITAM_2023000925.pdf`
