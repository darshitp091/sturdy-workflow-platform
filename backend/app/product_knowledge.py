PRODUCT_HELP_VERSION = "2026-12-19.1"

ROUTE_ALLOWLIST = {
    "product": {"path": "/product", "label": "Product", "requires_auth": False},
    "pricing": {"path": "/pricing", "label": "Pricing", "requires_auth": False},
    "security": {"path": "/security", "label": "Security", "requires_auth": False},
    "ai_usage": {"path": "/ai-usage", "label": "AI use and copyright", "requires_auth": False},
    "sign_in": {"path": "/login", "label": "Sign in", "requires_auth": False},
    "sign_up": {"path": "/signup", "label": "Create an account", "requires_auth": False},
    "dashboard": {"path": "/dashboard", "label": "Overview", "requires_auth": True},
    "workflows": {"path": "/workflows", "label": "Workflows", "requires_auth": True},
    "workflow_builder": {"path": "/workflows/new/ai", "label": "Workflow builder", "requires_auth": True},
    "integrations": {"path": "/integrations", "label": "Integrations", "requires_auth": True},
    "history": {"path": "/history", "label": "Run history", "requires_auth": True},
    "support": {"path": "/support", "label": "Support", "requires_auth": True},
    "settings": {"path": "/settings", "label": "Settings", "requires_auth": True},
}

PRODUCT_HELP_ARTICLES = [
    {
        "id": "product_overview",
        "title": "What Sturdy does",
        "keywords": "sturdy product workflow automation canvas inspect runs versions teams",
        "content": "Sturdy helps teams design and review workflows in a visual editor. A workflow contains a trigger, configured steps, and connections. Users control account authorization, saving versions, and running workflows. Sturdy only promises capabilities that are shown as available in the workspace.",
    },
    {
        "id": "workflow_builder",
        "title": "Build and save workflows",
        "keywords": "workflow builder edit fields manual trigger canvas save version ai draft",
        "content": "The current built-in workflow nodes are Manual Trigger and Edit Fields. Edit Fields emits a fixed value; it does not transform incoming data or map fields from another step. A workflow draft can be edited on the canvas. Save version is an explicit action, and a saved version must be chosen before running. AI-generated drafts are suggestions only and are not saved or run automatically.",
    },
    {
        "id": "connect_apps",
        "title": "Connect apps and operation availability",
        "keywords": "nango integration connect oauth account app connector connection needs connection",
        "content": "The Integrations page shows apps configured and enabled for the Sturdy environment. A configured app can be connected by a user through its Connect action; Sturdy uses Nango to handle authorization. An app appearing in the catalog or being connected does not mean every action is executable. Only specific operations with a Sturdy configuration contract and execution handler are workflow-ready. AI may include an eligible unconnected app node and mark it Needs connection; it never starts OAuth. PostgreSQL and MySQL are not guaranteed to appear in the current Nango environment.",
    },
    {
        "id": "workflow_runs",
        "title": "Run history and execution details",
        "keywords": "run history execution failed succeeded retry replay workflow version",
        "content": "Run history shows workflow executions and their status. Open an execution to inspect step results and errors. A workflow must have a saved version before it can run. Replay controls, when shown, are explicit user actions and do not imply that an AI assistant ran or retried the workflow.",
    },
    {
        "id": "workspace_support",
        "title": "Support requests",
        "keywords": "support ticket request help staff reply notification email",
        "content": "Workspace members can create support requests from the Support page and follow the conversation there. Staff replies and AI-assisted summaries or reply drafts are separate; an AI reply draft is not sent automatically. Review the subject and message and choose the form's submit action to create a request.",
    },
    {
        "id": "workspace_settings",
        "title": "Workspace settings and access",
        "keywords": "settings account organization team members api keys notifications security",
        "content": "Settings groups account, organization, team, billing, API keys, notifications, and security options. Available actions depend on the signed-in user's workspace role. API keys are shown once at creation and should be stored privately; revoke a key if it is no longer needed.",
    },
    {
        "id": "billing_preview",
        "title": "Plans and billing status",
        "keywords": "pricing plan billing subscription checkout paddle sandbox payment charge",
        "content": "The public Pricing page describes Sturdy's plan preview. Do not promise that a plan, price, trial allowance, payment method, or live checkout is available unless the signed-in Billing section reports it. Sandbox checkout is not a live charge, and the assistant must not start a checkout or change billing settings.",
    },
    {
        "id": "ai_privacy",
        "title": "AI use, privacy, and review",
        "keywords": "ai model sturdy-v1 anyrouter upstream provider data use privacy copyright train disclosure",
        "content": "Sturdy-v1 is the product label for AI-assisted features, not a separately trained model. Workflow drafting uses AnyRouter and may route to upstream models. Prompts are redacted on a best-effort basis, but users should not submit credentials, secrets, payment data, or sensitive personal information. Outputs may be incomplete, inaccurate, non-unique, or subject to third-party rights; users must review them. Sturdy does not claim that outputs are copyright-cleared or that upstream providers never retain or train on submitted data. The AI use notice is at /ai-usage.",
    },
]