"""Smoke-test a fresh local event in a temporary database using Chromium."""
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]


def run_flow(browser, base):
    errors = []
    page = browser.new_page(viewport={"width": 1380, "height": 870})
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.set_default_timeout(12000)

    def click(name):
        page.get_by_role("button", name=name, exact=True).click()

    def view(tag):
        dest = os.environ.get("RIPPLE_SCREENSHOTS")
        if dest:
            page.wait_for_timeout(200)
            page.screenshot(path=Path(dest) / (tag + ".png"), full_page=True)

    def current():
        return page.request.get(base + "/api/state").json()

    page.goto(base)
    expect(page.locator(".map-chip")).to_have_count(13)
    assert current()["version"] == 1
    view("overview")
    page.get_by_text("Catering", exact=True).first.click()
    expect(page.get_by_role("dialog")).to_contain_text("Food counters")
    click("Close")
    # Keep one link open across an approval, without using an organiser account in the vendor tab.
    click("Stakeholders")
    page.locator(".people button").first.click()
    click("Create private link")
    link = page.get_by_label("Stakeholder URL").input_value()
    click("Close")
    vendor = browser.new_page(viewport={"width": 390, "height": 850})
    vendor.on("pageerror", lambda e: errors.append(str(e)))
    vendor.goto(link)
    expect(vendor.get_by_text("Current assignment · v1")).to_be_visible()
    revision = current()["revision"]
    click("Overview")
    click("Simulate")
    click("Heavy rainfall")
    click("Simulate impact")
    expect(page.locator(".map-chip.critical")).to_have_count(1)
    expect(page.locator(".map-chip.warning")).to_have_count(12)
    assert current()["revision"] == revision and current()["analysis"] is None
    view("impact")
    page.get_by_role("button", name="Compare ").click()
    expect(page.get_by_role("radio")).to_have_count(2)
    expect(page.get_by_text("4 Strands tool calls", exact=True)).to_be_visible()
    click("Use this report")
    expect(page.get_by_role("dialog", name="Recovery council")).to_be_visible()
    expect(page.get_by_role("dialog").get_by_role("radio")).to_have_count(2)
    page.get_by_role("dialog").get_by_role("button", name="Close", exact=True).click()
    click("Recovery plans")
    page.get_by_text("Other recovery options (").click()
    expect(page.locator(".plan")).to_have_count(4)
    view("plans")
    page.locator(".plan").filter(has_text="Pichola Hall B Only").first.get_by_role("button").click()
    expect(page.get_by_role("button", name="Approval blocked")).to_be_disabled()
    expect(page.get_by_role("dialog").locator(".fail").filter(has_text="Capacity")).to_be_visible()
    view("blocked")
    page.keyboard.press("Escape")
    page.get_by_label("Sort by").select_option(label="Minimum cost")
    expect(page.locator(".plan").first).to_contain_text("Split Indoor Halls")
    page.locator(".plan").first.get_by_role("button").click()
    page.get_by_role("dialog").get_by_role("button", name="Approve plan", exact=True).click()
    click("Confirm approval")
    expect(page.get_by_role("button", name="Current version Version 2")).to_be_visible()
    assert current()["version"] == 2 and current()["event"]["budget"] == 95000
    page.get_by_role("button", name="Guest Arrivals").click()
    page.get_by_role("button", name="G003 ·").click()
    expect(page.get_by_text("G003 · Version 2", exact=True)).to_be_visible()
    pass_url = page.get_by_role("link", name="Open guest pass").get_attribute("href")
    assert "guestId=G003" in pass_url
    guest = browser.new_page(viewport={"width": 390, "height": 844})
    guest.on("pageerror", lambda e: errors.append(str(e)))
    guest.goto(pass_url)
    expect(guest.get_by_text("G003 · Version 2", exact=True)).to_be_visible()
    guest.get_by_role("button", name="Need Assistance").click()
    expect(guest.get_by_role("button", name="Resolve assistance")).to_be_enabled()
    expect(guest.get_by_role("button", name="Check in", exact=True)).to_be_enabled()
    guest.get_by_role("button", name="Check in", exact=True).click()
    expect(guest.get_by_role("button", name="Checked in")).to_be_disabled()
    guest.close()
    page.goto(base)
    click("View requests")
    expect(page.get_by_text("G003 · Version 2", exact=True)).to_be_visible()
    click("Resolve assistance")
    expect(page.get_by_role("button", name="Need Assistance")).to_be_enabled()
    click("Event team")
    vendor.reload()
    expect(vendor.get_by_text("Current assignment · v2")).to_be_visible()
    if os.environ.get("RIPPLE_SCREENSHOTS"):
        vendor.screenshot(path=Path(os.environ["RIPPLE_SCREENSHOTS"]) / "portal.png", full_page=True)
    vendor.get_by_role("button", name="Accept", exact=True).click()
    expect(vendor.get_by_role("status").first).to_contain_text("Response saved")
    click("Refresh")
    expect(page.locator(".people button").first).to_contain_text("Accepted")
    vendor.get_by_role("textbox").fill("Two food counters are missing.")
    vendor.get_by_role("button", name="Report issue", exact=True).click()
    expect(vendor.locator(".badge").first).to_contain_text("Issue reported")
    click("Refresh")
    expect(page.locator(".alert-bar")).to_contain_text("Vendor cancellation")
    assert "catering" in current()["analysis"]["affected"]
    page.locator(".people button").first.click()
    click("Revoke link")
    click("Confirm revocation")
    expect(page.get_by_role("button", name="Create private link")).to_be_visible()
    click("Close")
    vendor.reload()
    expect(vendor.get_by_text("This event link is invalid, expired or revoked.")).to_be_visible()
    click("Timeline")
    page.get_by_text("Original winter wedding plan").click()
    click("Validate restore")
    click("Confirm restore")
    expect(page.get_by_text("Restored version 1")).to_be_visible()
    assert current()["event"]["budget"] == 95000
    assert page.request.get(base + "/api/pass/G003").json()["checked_in"]
    click("Event builder")
    click("Arrangements")
    click("Add")
    page.get_by_role("textbox", name="Name", exact=True).fill("Welcome desk")
    page.get_by_role("textbox", name="Instructions", exact=True).fill("Set out guest passes")
    click("Documents")
    page.locator("input[type=file]").set_input_files({
        "name": "layout.pdf", "mimeType": "application/pdf", "buffer": b"%PDF-1.7\n%sample"
    })
    expect(page.get_by_text("layout.pdf")).to_be_visible()
    click("Save event")
    expect(page.locator(".map-chip")).to_have_count(14)
    assert current()["version"] == 4
    click("Stakeholders")
    click("Add member")
    page.get_by_role("textbox", name="Name").fill("Dia Singh")
    page.get_by_label("Assigned arrangement").select_option(label="Welcome desk")
    click("Add to team")
    click("Create private link")
    vendor.goto(page.get_by_label("Stakeholder URL").input_value())
    expect(vendor.get_by_text("Set out guest passes")).to_be_visible()
    expect(vendor.get_by_text("Previously")).to_have_count(0)
    click("Close")
    page.set_viewport_size({"width": 390, "height": 844})
    for name in ["Ripple graph", "Event builder", "Stakeholders", "Timeline", "Disruptions",
                 "Recovery plans", "Simulation lab", "Overview"]:
        click("Open navigation")
        click(name)
        expect(page.locator(".top-title h1")).to_have_text(name)
        assert page.evaluate("document.body.scrollWidth<=innerWidth"), name
    click("Report disruption")
    click("Dense fog")
    click("Analyse & Triage")
    expect(page.get_by_role("radio")).to_have_count(2)
    click("Open navigation")
    click("Disruptions")
    expect(page.locator(".map-chip.critical")).to_have_count(1)
    expect(page.locator(".map-chip.warning")).to_have_count(2)
    view("phone")
    assert not errors, errors
    print("Passed browser flow including approvals, portal, rollback, builder, uploads and mobile navigation.")


if __name__ == "__main__":
    if not (ROOT / "frontend/out/index.html").is_file():
        sys.exit("Build the frontend first.")
    with tempfile.TemporaryDirectory() as path, sync_playwright() as playwright:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        base = f"http://127.0.0.1:{port}"
        env = {**os.environ, "RIPPLE_DB": str(Path(path) / "qa.sqlite3"), "APP_MODE": "local", "RIPPLE_MODE": "local"}
        proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "main:app", "--app-dir", "backend",
             "--port", str(port), "--host", "127.0.0.1", "--no-access-log"], cwd=ROOT, env=env
        )
        try:
            for _ in range(60):
                try:
                    with urllib.request.urlopen(base, timeout=1):
                        break
                except OSError:
                    time.sleep(0.2)
            browser = playwright.chromium.launch(executable_path=shutil.which("chromium"))
            run_flow(browser, base)
            browser.close()
        finally:
            proc.terminate()
            proc.wait(timeout=10)
