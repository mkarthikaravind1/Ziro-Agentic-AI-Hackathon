"""Walk through the app in a headless browser and save README screenshots.

Needs `pip install playwright` and Microsoft Edge (or Chrome via --channel chrome).
The mock board and the agent (serving the built frontend) must be running on fresh databases.
"""
import argparse
from pathlib import Path

from playwright.sync_api import sync_playwright

OUT = Path(__file__).resolve().parents[2] / "docs" / "screenshots"
PHONE = {"width": 390, "height": 844}
DESKTOP = {"width": 1280, "height": 860}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--channel", default="msedge")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as p:
        browser = p.chromium.launch(channel=args.channel)
        page = browser.new_page(viewport=PHONE, device_scale_factor=2, color_scheme="light")
        page.set_default_timeout(90_000)

        def shot(name: str, top: str | None = None):
            if top:
                page.locator(top).first.evaluate("e => window.scrollTo(0, e.getBoundingClientRect().top + scrollY - 70)")
            else:
                page.evaluate("window.scrollTo(0, 0)")
            page.wait_for_timeout(700)
            page.add_style_tag(content=".toast-area { display: none }")
            page.screenshot(path=OUT / f"{name}.png")
            print("saved", name)

        def nav(label: str):
            page.locator(".bottomnav button:visible, .sidenav button:visible").filter(has_text=label).first.click()
            page.wait_for_timeout(1200)

        page.goto(args.url)
        shot("01-welcome")
        page.get_by_role("button", name="Try the demo student").click()
        page.get_by_role("button", name="Confirm profile").wait_for()
        shot("02-profile-confirm")
        page.get_by_role("button", name="Confirm profile").click()

        page.get_by_role("button", name="Find internships").click()
        page.get_by_text("Strong matches").wait_for()
        page.wait_for_timeout(1500)
        shot("03-matches")

        for title in ("Backend Developer Intern", "Machine Learning Engineering Intern", "NLP Research Intern"):
            nav("Matches")
            card = page.locator("article").filter(has=page.locator(".card-title", has_text=title)).first
            card.get_by_role("button", name="Prepare application").click()
            page.get_by_role("heading", name="Approve").wait_for()
            page.wait_for_timeout(1500)
        nav("Approve")
        page.get_by_text("Truth Firewall").first.wait_for()
        shot("04-approve")
        shot("05-truth-firewall", top=".note")
        shot("06-asks-not-guesses", top="text=Only you can answer this")

        page.get_by_role("button", name="No", exact=True).click()
        page.wait_for_timeout(2500)
        page.get_by_role("button", name="Approve and send all").click()
        page.get_by_role("heading", name="Results").wait_for()
        page.locator(".ticket").nth(2).wait_for()
        shot("07-results")

        page.locator("article").filter(has_text="NLP Research Intern").get_by_role("button", name="Full trace").click()
        page.locator(".timeline").wait_for()
        page.locator(".sheet h4", has_text="Submission").evaluate("h => h.scrollIntoView({ block: 'start' })")
        page.wait_for_timeout(700)
        page.screenshot(path=OUT / "08-trace-timeout.png")
        page.keyboard.press("Escape")

        nav("Trust")
        page.get_by_role("button", name="Run all four").click()
        page.wait_for_timeout(1000)
        page.locator("button:not([disabled])", has_text="Run all four").wait_for()
        page.get_by_text("All four official test cases pass").wait_for()
        shot("09-trust-challenge")

        page.emulate_media(color_scheme="dark")
        nav("Results")
        shot("10-results-dark")

        page.set_viewport_size(DESKTOP)
        shot("11-desktop-results-dark")
        page.emulate_media(color_scheme="light")
        nav("Matches")
        shot("12-desktop-matches")
        browser.close()


if __name__ == "__main__":
    main()
