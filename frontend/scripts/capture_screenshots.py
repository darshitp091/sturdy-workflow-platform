"""Capture full-page screenshots of Sturdy's public and workspace routes."""

from __future__ import annotations

import argparse
import getpass
import json
import re
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit


DEFAULT_BASE_URL = "https://sturdy-workflow-platform.vercel.app"
PUBLIC_ROUTES = (
    "/",
    "/product",
    "/pricing",
    "/security",
    "/login",
    "/signup",
    "/reset-password",
    "/update-password",
)
WORKSPACE_ROUTES = (
    "/dashboard",
    "/workflows",
    "/history",
    "/integrations",
    "/settings",
)
WORKFLOW_ROUTE = re.compile(r"^/workflows/([^/]+)$")
EXECUTION_ROUTE = re.compile(r"^/history/([^/]+)$")
DEFAULT_OUTPUT_DIR = Path(__file__).resolve().parents[1] / "artifacts" / "page-screenshots"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Save full-page screenshots for Sturdy's public and authenticated frontend pages."
    )
    parser.add_argument(
        "--base-url",
        default=DEFAULT_BASE_URL,
        help=f"Frontend origin to capture (default: {DEFAULT_BASE_URL}).",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help=f"Screenshot and manifest directory (default: {DEFAULT_OUTPUT_DIR}).",
    )
    parser.add_argument("--viewport-width", type=int, default=1440, help="Browser viewport width in CSS pixels.")
    parser.add_argument("--viewport-height", type=int, default=1000, help="Browser viewport height in CSS pixels.")
    auth = parser.add_mutually_exclusive_group()
    auth.add_argument(
        "--storage-state",
        type=Path,
        help="Playwright storage-state JSON for an already signed-in account.",
    )
    auth.add_argument(
        "--login",
        action="store_true",
        help="Sign in using credentials prompted securely in the terminal, then capture workspace pages.",
    )
    parser.add_argument(
        "--workflow-id",
        action="append",
        default=[],
        help="Capture this workflow editor route; may be supplied multiple times.",
    )
    parser.add_argument(
        "--execution-id",
        action="append",
        default=[],
        help="Capture this run detail route; may be supplied multiple times.",
    )
    args = parser.parse_args()
    if args.viewport_width < 320 or args.viewport_height < 480:
        parser.error("The viewport must be at least 320 pixels wide and 480 pixels high.")
    if (args.workflow_id or args.execution_id) and not (args.login or args.storage_state):
        parser.error("--workflow-id and --execution-id require --login or --storage-state.")
    if args.storage_state and not args.storage_state.is_file():
        parser.error(f"Storage-state file does not exist: {args.storage_state}")
    return args


def route_filename(route: str) -> str:
    parts = [part for part in urlsplit(route).path.strip("/").split("/") if part]
    if not parts:
        return "home.png"
    safe_parts = [re.sub(r"[^A-Za-z0-9._-]+", "-", unquote(part)).strip("-") for part in parts]
    return "--".join(part or "page" for part in safe_parts) + ".png"


def settle_page(page: object, timeout_error: type[Exception], playwright_error: type[Exception]) -> None:
    try:
        page.wait_for_load_state("networkidle", timeout=5_000)
    except timeout_error:
        pass
    try:
        page.evaluate("() => document.fonts.ready.then(() => true)")
    except playwright_error:
        pass


def linked_detail_routes(page: object) -> tuple[set[str], set[str]]:
    workflow_routes: set[str] = set()
    execution_routes: set[str] = set()
    try:
        hrefs = page.locator("a[href]").evaluate_all(
            "anchors => anchors.map(anchor => anchor.getAttribute('href'))"
        )
    except Exception:
        return workflow_routes, execution_routes

    for href in hrefs:
        if not href:
            continue
        path = urlsplit(href).path
        workflow_match = WORKFLOW_ROUTE.fullmatch(path)
        execution_match = EXECUTION_ROUTE.fullmatch(path)
        if workflow_match:
            workflow_routes.add(f"/workflows/{unquote(workflow_match.group(1))}")
        elif execution_match:
            execution_routes.add(f"/history/{unquote(execution_match.group(1))}")
    return workflow_routes, execution_routes


def sign_in(page: object, base_url: str, timeout_error: type[Exception]) -> None:
    email = input("Supabase account email: ").strip()
    password = getpass.getpass("Supabase account password (not saved): ")
    page.goto(f"{base_url.rstrip('/')}/login", wait_until="domcontentloaded", timeout=30_000)
    page.get_by_label("Email address").fill(email)
    page.get_by_label("Password").fill(password)
    page.get_by_role("button", name="Sign in").click()
    try:
        page.wait_for_url(re.compile(r".*/dashboard(?:\?.*)?$"), timeout=30_000)
    except timeout_error as error:
        alert = page.locator('[role="alert"]').first
        message = alert.inner_text() if alert.count() else "No sign-in error was displayed."
        raise RuntimeError(f"Sign-in did not reach the dashboard: {message}") from error


def capture_route(
    page: object,
    base_url: str,
    route: str,
    output_dir: Path,
    timeout_error: type[Exception],
    playwright_error: type[Exception],
) -> dict[str, object]:
    try:
        response = page.goto(
            f"{base_url.rstrip('/')}{route}",
            wait_until="domcontentloaded",
            timeout=30_000,
        )
        settle_page(page, timeout_error, playwright_error)
        final_path = urlsplit(page.url).path
        is_workspace_route = route in WORKSPACE_ROUTES or bool(
            WORKFLOW_ROUTE.fullmatch(route) or EXECUTION_ROUTE.fullmatch(route)
        )
        if is_workspace_route and final_path.startswith("/login"):
            return {"route": route, "skipped": "Redirected to sign in; check the supplied session."}

        filename = route_filename(route)
        page.screenshot(
            path=str(output_dir / filename),
            full_page=True,
            animations="disabled",
            caret="hide",
        )
        return {
            "route": route,
            "screenshot": filename,
            "http_status": response.status if response else None,
        }
    except playwright_error as error:
        return {"route": route, "error": str(error)}


def main() -> int:
    args = parse_args()
    try:
        from playwright.sync_api import Error as PlaywrightError
        from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
        from playwright.sync_api import sync_playwright
    except ImportError:
        print(
            "Playwright is required. Install it with 'python -m pip install playwright' "
            "and 'python -m playwright install chromium'.",
            file=sys.stderr,
        )
        return 2

    args.output_dir.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, object] = {
        "base_url": args.base_url.rstrip("/"),
        "screenshots": [],
        "skipped": [],
        "errors": [],
    }

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        context_options: dict[str, object] = {
            "viewport": {"width": args.viewport_width, "height": args.viewport_height},
            "device_scale_factor": 1,
            "color_scheme": "light",
            "reduced_motion": "reduce",
        }
        if args.storage_state:
            context_options["storage_state"] = str(args.storage_state)
        context = browser.new_context(**context_options)
        page = context.new_page()

        has_session = bool(args.login or args.storage_state)
        if args.login:
            try:
                sign_in(page, args.base_url, PlaywrightTimeoutError)
            except (RuntimeError, PlaywrightError) as error:
                print(f"Sign-in failed: {error}", file=sys.stderr)
                browser.close()
                return 1

        routes = list(PUBLIC_ROUTES)
        if has_session:
            routes.extend(WORKSPACE_ROUTES)
            routes.extend(f"/workflows/{workflow_id}" for workflow_id in args.workflow_id)
            routes.extend(f"/history/{execution_id}" for execution_id in args.execution_id)
        else:
            manifest["skipped"].extend(
                {"route": route, "reason": "Requires --login or --storage-state."}
                for route in WORKSPACE_ROUTES
            )
            manifest["skipped"].extend(
                [
                    {"route": "/workflows/[workflowId]", "reason": "Requires an authenticated workflow ID."},
                    {"route": "/history/[executionId]", "reason": "Requires an authenticated execution ID."},
                ]
            )

        seen: set[str] = set()
        discovered_workflows: set[str] = set()
        discovered_executions: set[str] = set()
        for route in routes:
            if route in seen:
                continue
            seen.add(route)
            result = capture_route(
                page,
                args.base_url,
                route,
                args.output_dir,
                PlaywrightTimeoutError,
                PlaywrightError,
            )
            if "screenshot" in result:
                manifest["screenshots"].append(result)
                workflows, executions = linked_detail_routes(page)
                discovered_workflows.update(workflows)
                discovered_executions.update(executions)
            elif "skipped" in result:
                manifest["skipped"].append({"route": route, "reason": result["skipped"]})
            else:
                manifest["errors"].append(result)

        if has_session:
            explicit_workflows = {f"/workflows/{item}" for item in args.workflow_id}
            explicit_executions = {f"/history/{item}" for item in args.execution_id}
            representative_workflows = set(sorted(discovered_workflows)[:1])
            representative_executions = set(sorted(discovered_executions)[:1])
            detail_routes = sorted(
                explicit_workflows
                | explicit_executions
                | representative_workflows
                | representative_executions
            )
            for route in detail_routes:
                if route in seen:
                    continue
                seen.add(route)
                result = capture_route(
                    page,
                    args.base_url,
                    route,
                    args.output_dir,
                    PlaywrightTimeoutError,
                    PlaywrightError,
                )
                if "screenshot" in result:
                    manifest["screenshots"].append(result)
                elif "skipped" in result:
                    manifest["skipped"].append({"route": route, "reason": result["skipped"]})
                else:
                    manifest["errors"].append(result)
            if not discovered_workflows and not explicit_workflows:
                manifest["skipped"].append(
                    {"route": "/workflows/[workflowId]", "reason": "No workflow link found; pass --workflow-id."}
                )
            if not discovered_executions and not explicit_executions:
                manifest["skipped"].append(
                    {"route": "/history/[executionId]", "reason": "No run link found; pass --execution-id."}
                )

        browser.close()

    manifest_path = args.output_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    captured = len(manifest["screenshots"])
    skipped = len(manifest["skipped"])
    errors = len(manifest["errors"])
    print(f"Captured {captured} page(s) to {args.output_dir.resolve()}")
    print(f"Manifest: {manifest_path.resolve()} | skipped: {skipped} | errors: {errors}")
    if not has_session:
        print("Workspace pages need authentication; rerun with --login or --storage-state to include them.")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())