"""
Q3 Automated Test Suite: Sealed Shadow DOM Pathfinding & Accessibility Tree Strategy.

Tests:
  1. Dynamic obfuscated class names regenerate on every page reload.
  2. Brittle class-name selector recorded before reload fails after reload.
  3. Recursive JS Shadow DOM traversal finds open 3-level target cleanly.
  4. Honest security boundary verification: standard page JS returns null for closed shadowRoot.
  5. Accessibility-role locator (`get_by_role`) locates and activates "Authorize Ledger Funds".
  6. CDP Accessibility Tree (`Accessibility.getFullAXTree`) exposes semantic role & name.
  7. Safe fallback strategy refuses to guess when multiple identical ambiguous buttons exist.
"""

import functools
import http.server
import json
import threading
import time
from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
APP_DIR = ROOT / "app"
REPORTS_DIR = ROOT / "reports"
REPORTS_DIR.mkdir(parents=True, exist_ok=True)


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


@pytest.fixture(scope="module")
def q3_server():
    port = 18083
    handler = functools.partial(QuietHandler, directory=str(APP_DIR))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{port}/index.html"
    server.shutdown()
    server.server_close()


RECURSIVE_OPEN_TRAVERSAL_JS = """
(root, targetAriaLabel) => {
  const visited = [];
  function walk(node, depth, path) {
    if (!node) return null;
    if (node.nodeType === 1) {
      const role = node.getAttribute("role") || (node.tagName === "BUTTON" ? "button" : null);
      const label = node.getAttribute("aria-label") || "";
      if (node.shadowRoot) {
        visited.push({ host: node.tagName.toLowerCase(), mode: "open", depth });
        const inner = walk(node.shadowRoot, depth + 1, [...path, node.tagName.toLowerCase()]);
        if (inner) return inner;
      } else if (node.tagName.toLowerCase() === "payment-terminal") {
        visited.push({ host: "payment-terminal", mode: "closed_inaccessible_to_js", depth });
      }
      if (role === "button" && label === targetAriaLabel) {
        return { found: true, role, label, depth, hostPath: path, visited };
      }
    }
    const children = node.children || node.childNodes || [];
    for (const child of children) {
      const hit = walk(child, depth, path);
      if (hit) return hit;
    }
    return null;
  }
  return walk(root, 0, []) || { found: false, visited };
}
"""


def safe_semantic_click(page, role: str, name: str, region_name: str = None):
    """
    Robust fallback strategy:
      - Uses semantic role + accessible name (+ optional ancestor region)
      - Refuses to guess if 0 or >1 candidates match (no index guessing!)
    """
    scope = page.get_by_role("region", name=region_name) if region_name else page
    locator = scope.get_by_role(role, name=name)
    count = locator.count()
    if count == 0:
        return {"status": "NOT_FOUND", "count": 0, "confidence": 0.0, "fallback": "ABORT_AND_ESCALATE"}
    if count > 1:
        return {"status": "AMBIGUOUS", "count": count, "confidence": round(1.0 / count, 2), "fallback": "ABORT_AND_ESCALATE"}
    locator.click()
    return {"status": "UNIQUE_MATCH", "count": 1, "confidence": 0.96, "fallback": "PROCEED"}


def test_dynamic_classes_regenerate_and_brittle_selector_fails(q3_server):
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.goto(q3_server, wait_until="domcontentloaded")
        classes_first = page.evaluate("() => window.__Q3_GENERATED_CLASSES__")

        page.reload(wait_until="domcontentloaded")
        classes_second = page.evaluate("() => window.__Q3_GENERATED_CLASSES__")

        # Confirm every dynamic class changed on reload
        assert classes_first["sealedPayment"] != classes_second["sealedPayment"]
        assert classes_first["sealedButton"] != classes_second["sealedButton"]
        assert classes_first["openButton"] != classes_second["openButton"]

        # Confirm brittle class selector from load 1 finds ZERO elements on load 2
        stale_hits = page.locator(f".{classes_first['openButton']}").count()
        assert stale_hits == 0
        browser.close()


def test_open_shadow_dom_recursive_traversal_and_closed_boundary_limit(q3_server):
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.goto(q3_server, wait_until="domcontentloaded")

        # Open 3-level branch succeeds via standard recursive JS
        open_result = page.evaluate(
            f"""() => {{
              const fn = {RECURSIVE_OPEN_TRAVERSAL_JS};
              return fn(document.getElementById("mount-open"), "Confirm Open Transfer");
            }}"""
        )

        # Closed branch: standard page JS CANNOT pierce closed shadowRoot (honest boundary check)
        closed_result = page.evaluate(
            f"""() => {{
              const fn = {RECURSIVE_OPEN_TRAVERSAL_JS};
              return fn(document.getElementById("mount-sealed"), "Authorize Ledger Funds");
            }}"""
        )
        direct_shadow_root_is_null = page.evaluate(
            """() => {
              const portal = document.getElementById("root-gateway");
              const terminal = portal.shadowRoot.querySelector("payment-terminal");
              return terminal.shadowRoot === null;
            }"""
        )
        browser.close()

    assert open_result["found"] is True
    assert open_result["depth"] >= 2
    assert closed_result["found"] is False
    assert direct_shadow_root_is_null is True


def click_via_axtree(page, cdp, role: str, name: str):
    """
    Authorized Accessibility-Tree resolution fallback for CLOSED Shadow DOM targets:
      1. Query CDP Accessibility.getFullAXTree() (mirrors OS AXTree / nsIAccessible)
      2. Require unique match on (role, accessible name)
      3. Resolve rendered box geometry via DOM.getBoxModel(backendDOMNodeId)
      4. Click center coordinates — zero CSS classes, IDs, XPath, or prototype hacks!
    """
    ax_tree = cdp.send("Accessibility.getFullAXTree")
    matches = [
        node
        for node in ax_tree.get("nodes", [])
        if node.get("role", {}).get("value") == role
        and node.get("name", {}).get("value") == name
        and not node.get("ignored", False)
    ]
    if len(matches) == 0:
        return {"status": "NOT_FOUND", "count": 0, "confidence": 0.0, "fallback": "ABORT_AND_ESCALATE"}
    if len(matches) > 1:
        return {"status": "AMBIGUOUS", "count": len(matches), "confidence": round(1.0 / len(matches), 2), "fallback": "ABORT_AND_ESCALATE"}

    backend_node_id = matches[0].get("backendDOMNodeId")
    box = cdp.send("DOM.getBoxModel", {"backendNodeId": backend_node_id})
    quad = box["model"]["content"]
    cx = (quad[0] + quad[2] + quad[4] + quad[6]) / 4.0
    cy = (quad[1] + quad[3] + quad[5] + quad[7]) / 4.0
    page.mouse.click(cx, cy)
    return {
        "status": "UNIQUE_MATCH",
        "method": "CDP_AXTREE_BOX_GEOMETRY",
        "count": 1,
        "confidence": 0.94,
        "click_coords": [round(cx, 1), round(cy, 1)],
        "fallback": "PROCEED",
    }


def test_accessibility_role_and_axtree_resolution(q3_server):
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.goto(q3_server, wait_until="domcontentloaded")

        # Open 3-level branch resolves directly via Playwright semantic role locator
        open_click = safe_semantic_click(page, "button", "Confirm Open Transfer", region_name="Open enterprise portal")
        open_status = page.get_by_test_id("status-region").inner_text()

        # Closed Shadow DOM branch: demonstrate honestly that standard DOM role locator cannot pierce it
        dom_locator_on_closed = safe_semantic_click(page, "button", "Authorize Ledger Funds")

        # Authorized Accessibility Tree fallback (CDP AXTree -> geometry -> click) succeeds cleanly!
        cdp = page.context.new_cdp_session(page)
        axtree_click = click_via_axtree(page, cdp, "button", "Authorize Ledger Funds")
        sealed_status = page.get_by_test_id("status-region").inner_text()

        # Capture full AXTree buttons for evidence
        ax_tree = cdp.send("Accessibility.getFullAXTree")
        ax_buttons = [
            {
                "role": node.get("role", {}).get("value"),
                "name": node.get("name", {}).get("value"),
            }
            for node in ax_tree.get("nodes", [])
            if node.get("role", {}).get("value") == "button"
        ]

        # Test safe fallback against ambiguous controls
        ambiguous_result = safe_semantic_click(page, "button", "Confirm Action", region_name="Ambiguous test controls")

        page.screenshot(path=str(REPORTS_DIR / "q3_shadow_dom_demo.png"))
        browser.close()

    report = {
        "open_branch_click": open_click,
        "open_branch_status": open_status,
        "dom_locator_on_closed_result": dom_locator_on_closed,
        "axtree_click_on_closed_result": axtree_click,
        "sealed_branch_status": sealed_status,
        "ax_tree_buttons": ax_buttons,
        "ambiguous_fallback_result": ambiguous_result,
    }
    with open(REPORTS_DIR / "q3_shadow_dom_report.json", "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    assert open_click["status"] == "UNIQUE_MATCH"
    assert "Confirm Open Transfer" in open_status
    assert dom_locator_on_closed["status"] == "NOT_FOUND"  # Honest proof: DOM locator cannot pierce closed root
    assert axtree_click["status"] == "UNIQUE_MATCH"
    assert "Authorize Ledger Funds" in sealed_status
    assert any(b["name"] == "Authorize Ledger Funds" for b in ax_buttons)
    assert ambiguous_result["status"] == "AMBIGUOUS"
    assert ambiguous_result["fallback"] == "ABORT_AND_ESCALATE"
