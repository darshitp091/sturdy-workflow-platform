PRODUCT_HELP_VERSION = "2026-12-29.2"

ROUTE_ALLOWLIST = {
    "about": {"path": "/about", "label": "About Sturdy", "requires_auth": False},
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
        "id": "about_sturdy",
        "title": "About Sturdy",
        "keywords": "about sturdy brand workflow automation platform product teams",
        "content": "Sturdy is a workflow automation platform for teams. It focuses on visual workflow design, reviewable AI-assisted drafts for supported actions, and traceable execution history. Provider actions depend on backend configuration and workspace connections; a provider appearing in the catalog does not guarantee every action is executable.",
    },
    {
        "id": "product_overview",
        "title": "What Sturdy does",
        "keywords": "sturdy product workflow automation canvas inspect runs versions teams",
        "content": "Sturdy helps teams design and review workflows in a visual editor. A workflow contains a trigger, configured steps, and connections. Users control account authorization, saving versions, and running workflows. Sturdy only promises capabilities that are shown as available in the workspace.",
    },
    {
        "id": "workflow_builder",
        "title": "Build and save workflows",
        "keywords": "workflow builder edit fields manual trigger canvas save version ai draft data mapping",
        "content": "Built-in workflow nodes include Manual Trigger, Edit Fields, filter, sort, limit, field rename, and an AI completion node when its provider setup is ready. Edit Fields can set a fixed value or use a bounded reference to the directly connected previous step. Other action fields support mapping only when the editor lists them. Data operations have specific supported shapes. The AI completion node uses an organization-owned provider key, and connected input is sent to that provider as context. A workflow draft can be edited on the canvas. Saving and running are explicit user actions; AI-generated drafts are not saved or run automatically.",
    },
    {
        "id": "workflow_data_mapping",
        "title": "Pass data between workflow steps",
        "keywords": "map pass data output previous step connected node JSON Pointer input reference fields",
        "content": "For settings that the workflow editor marks as supporting data mapping, use an explicit JSON Pointer reference such as {{input#/email}} to read a field from the directly connected previous step's output. Leave the path empty to pass the whole JSON value where the target field accepts it. This is not a general expression language: arbitrary code and other reference syntaxes are not supported. A missing output path fails that step with a safe error. The AI builder uses a path only when the user states it or the operation contract defines it; otherwise it asks for clarification.",
    },
    {
        "id": "connect_apps",
        "title": "Connect apps and operation availability",
        "keywords": "nango integration connect oauth account app connector connection needs connection",
        "content": "The Integrations page shows apps configured and enabled for the Sturdy environment. A configured app can be connected by a user through its Connect action; Sturdy uses an integration service to handle authorization. An app appearing in the catalog or being connected does not mean every action is executable. Gmail send email; Google Sheets append/read; Slack send message; Google Calendar create event; Notion create page; Airtable create record; Telegram send message; Discord send message; Stripe customer/payment-link actions; and bounded Supabase REST insert/read actions have defined workflow contracts. Other catalog apps may be connectable in preview without runnable actions. PostgreSQL wire-protocol connections are not supported.",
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
        "keywords": "pricing plan billing subscription checkout payment charge",
        "content": "The public Pricing page lists Standard at $49 per month and Pro at $129 per month, with their published execution, workspace, seat, and AI prompt allowances. A seven-day trial requires a payment method; no subscription charge is due during the trial, and cancellation before its end prevents the first charge. The signed-in Billing section reports whether checkout is available and which mode is configured. A preview checkout is not a live charge, and the assistant must not start checkout or change billing settings.",
    },
    {
        "id": "ai_privacy",
        "title": "AI use, privacy, and review",
        "keywords": "ai model sturdy-v1 configured AI provider workflow builder BYOK usage privacy copyright train disclosure",
        "content": "Sturdy's AI workflow builder uses Sturdy's configured AI service and is metered by the organization's Standard or Pro monthly prompt allowance. AI workflow nodes use an organization-owned key for a selected supported provider (OpenAI, Anthropic, OpenRouter, Mistral, DeepSeek, or GLM/Zhipu AI); Sturdy sends the prompt and connected input to that provider, which may charge the organization's account. Keys are encrypted by Sturdy and are not stored in workflow definitions. Prompts are redacted on a best-effort basis, but users should not submit credentials, payment data, or sensitive personal information. Outputs may be incomplete, inaccurate, non-unique, or subject to third-party rights; users must review them. Sturdy does not claim that outputs are copyright-cleared or that providers never retain or train on submitted data. The AI use notice is at /ai-usage.",
    },
]