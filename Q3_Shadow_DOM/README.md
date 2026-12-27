# Q3 – Sealed Closed-Boundary Shadow DOM Pathfinding & Accessibility Tree Refactoring

## Overview
Demonstrates **3-level nested custom elements and Shadow DOM boundaries** (matching the exact PDF hierarchy `<enterprise-portal>` → `<payment-terminal>` → `<security-sandbox>`), regenerating obfuscated class names on every reload, honest closed-boundary limitations, and semantic **Accessibility Tree** locator strategies.

## Contents
- `app/index.html` — Live demo containing:
  - **Demo A (PDF scenario):** Open → **Closed** → Open 3-level hierarchy (`Authorize Ledger Funds`).
  - **Demo B (Open traversal):** Open → Open → Open 3-level hierarchy (`Confirm Open Transfer`).
  - **Demo C (Ambiguity safety):** Duplicate `Confirm Action` buttons to verify safe abort/fallback.
- `prompts/accessibility_locator_system_prompt.md` — Auditable AI locator agent system prompt prioritizing ARIA roles, accessible names, live regions, ancestor landmarks, and geometry while explicitly forbidding static IDs, absolute XPath, CSS classes, raw tag selectors, and text-only matching.
- `tests/test_q3_shadow_dom.py` — Automated Playwright + CDP AXTree test suite.

## Closed Shadow DOM Security Explanation
In standard browser JavaScript, `element.shadowRoot` **always returns `null`** for `attachShadow({ mode: "closed" })`. Regular DOM traversal scripts cannot (and should not attempt to bypass) sealed Shadow DOM security boundaries. Recommended alternatives are:
1. Using authorized browser/OS **Accessibility Tree** interfaces (`get_by_role`, CDP `Accessibility.getFullAXTree`, `nsIAccessible` / UIA).
2. Exposing a controlled, test-only contract (e.g., accessible roles/labels or an open test fixture build) coordinated with the owning component team.

## Run Locally (Windows PowerShell)
```powershell
cd C:\Users\HP\.gemini\antigravity\scratch\FrugalTesting_Assignment
.\.venv\Scripts\python.exe -m pytest Q3_Shadow_DOM\tests\test_q3_shadow_dom.py -v --html=Q3_Shadow_DOM\reports\pytest_report.html --self-contained-html
```
