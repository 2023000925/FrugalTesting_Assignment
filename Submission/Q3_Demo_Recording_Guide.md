# Q3 Demo Video Recording Guide

> **Note:** No video has been recorded yet. Record **one single continuous walkthrough video** covering all 3 mandatory checkpoints.

- **Recommended Filename:** `Q3_Shadow_DOM_Demo.mp4`
- **Upload To:** Google Drive folder `Q3_Shadow_DOM` (sharing: **Anyone with the link – Viewer**)

## Checkpoint 1 – Output Window (~45–60s)
1. Run:
   ```powershell
   .\.venv\Scripts\python.exe -m pytest Q3_Shadow_DOM\tests\test_q3_shadow_dom.py -v
   ```
2. Show all passing tests (dynamic class regeneration, brittle selector failure after reload, open 3-level recursive traversal, honest closed `shadowRoot === null` check, Accessibility role + AXTree lookup, ambiguous fallback abort).
3. Open `Q3_Shadow_DOM\reports\q3_shadow_dom_report.json` and `Q3_Shadow_DOM\reports\q3_shadow_dom_demo.png`.

## Checkpoint 2 – Source Code (~60s)
1. Open VS Code / Antigravity showing `Q3_Shadow_DOM/`.
2. Scroll through:
   - `app/index.html` (Open → Closed → Open 3-level custom elements matching the PDF)
   - `prompts/accessibility_locator_system_prompt.md` (AXTree rules & strict prohibitions)
   - `tests/test_q3_shadow_dom.py`

## Checkpoint 3 – GenAI Usage & Prompt History (~30–45s)
1. Show your actual Antigravity/AI chat window used during Q3 development and debugging.
