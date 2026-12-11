# Support tickets and workspace email

Sturdy support is authenticated and workspace-scoped. Members can open tickets and reply; owners and admins can manage status, add internal notes, and review AI-generated summaries or reply drafts. Viewers can read tenant tickets but cannot submit or reply. The ticket creation RPC uses a client submission ID so retrying the same form request does not create another ticket.

## Email and domain gate

Ticket messages are saved in Supabase now, but outbound Workspace email is intentionally not configured. Public staff replies receive `awaiting_workspace_email` delivery status and the UI says the reply remains in the ticket; no email is claimed as sent. Configure Workspace SMTP/provider credentials and Supabase Auth mail settings only after the domain is registered, DNS is verified, and the intended mailbox is ready. This repository does not buy a domain, configure DNS, or send mail.

## AI summary and reply drafts

AI support is disabled by default. To enable it later, set `SUPPORT_AI_ENABLED=true`, `SUPPORT_AI_API_KEY`, `SUPPORT_AI_API_URL` (HTTPS), and `SUPPORT_AI_MODEL` on the backend only. A staff member must explicitly request a draft. The service redacts common email, phone, URL, bearer-token, and credential-assignment patterns before sending up to 20 recent messages to the configured OpenAI-compatible chat-completions endpoint. The AI output is stored as `pending_review`; approval only copies the text into the reply composer, and a person must still choose `Send reply`. AI requests are rate-limited per ticket in the database, and no content is sent automatically.

The support migration is forward-only. Validate it and its RLS policies against a non-production Supabase database before deployment; no live mailbox or AI provider was used in automated tests.