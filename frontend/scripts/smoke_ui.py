from playwright.sync_api import sync_playwright

BASE_URL = "http://127.0.0.1:3000"


def main() -> None:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page()

        for route, heading in [
            ("/", "Keep the workflows your business depends on"),
            ("/pricing", "Production-ready from day one."),
            ("/security", "Keep each team’s work in its own lane."),
            ("/login", "Welcome back"),
            ("/signup", "Make room for reliable"),
            ("/reset-password", "Reset your password"),
            ("/update-password", "Choose a new password"),
        ]:
            response = page.goto(f"{BASE_URL}{route}")
            page.wait_for_load_state("networkidle")
            assert response is not None and response.status == 200, f"{route} did not return HTTP 200"
            assert heading in page.locator("h1").inner_text(), f"Unexpected heading on {route}"
            print(f"{route}: {response.status} · {page.title()}")

        page.goto(f"{BASE_URL}/dashboard")
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(500)
        body = page.locator("body").inner_text()
        assert "Connect your workspace" in body or "/login" in page.url, "Dashboard was not gated by authentication"
        print(f"/dashboard auth gate: {page.url}")
        browser.close()


if __name__ == "__main__":
    main()