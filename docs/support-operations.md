# Support tickets and Resend email

Sturdy support is authenticated and workspace-scoped. Members can open tickets and reply; owners and admins can manage status, add internal notes, and review AI-generated summaries or reply drafts. Viewers can read tenant tickets but cannot submit or reply. The ticket creation RPC uses a client submission ID so retrying the same form request does not create another ticket.

## Email setup and delivery

Ticket messages are saved through tenant-scoped Supabase RPCs. Once Resend is configured, new tickets notify the customer and support inbox; staff replies are emailed to the ticket creator only after a staff member explicitly sends them. The message remains saved if delivery fails, and delivery states are `pending`, `sent`, or `failed`. AI drafts are never sent automatically.

Use the Namecheap mailbox as the initial human inbox; Google Workspace is optional. Configure a dedicated Resend sending subdomain and preserve the existing root-domain MX records. Supabase Auth sends confirmation, recovery, email-change, invitation, magic-link, and reauthentication emails through Resend SMTP; ticket notifications/replies use a separate sending-only Resend API key in the backend. See [`email-setup.md`](email-setup.md) for private credential placement, DNS safeguards, and hosted dashboard steps.

The repository includes local Auth templates under `supabase/templates/`, but hosted Supabase does not load these files automatically. Copy the templates into the hosted project's Authentication → Email Templates page after checking the project-specific redirect allowlist. Email sending remains disabled until Resend verifies the sending domain, the Supabase SMTP settings and backend environment are configured, and the forward-only delivery-status migration is applied. These operations are not performed by this repository or its tests.

## AI summary and reply drafts

AI support is disabled by default. To enable it later, set `SUPPORT_AI_ENABLED=true`, `SUPPORT_AI_API_KEY`, `SUPPORT_AI_API_URL` (HTTPS), `SUPPORT_AI_API_FORMAT` (`chat_completions` or `responses`), and `SUPPORT_AI_MODEL` on the backend only. A staff member must explicitly request a draft. The service redacts common email, phone, URL, bearer-token, and credential-assignment patterns before sending up to 20 recent messages to the configured OpenAI-compatible endpoint. The AI output is stored as `pending_review`; approval only copies the text into the reply composer, and a person must still choose `Send reply`. AI requests are rate-limited per ticket in the database, and no content is sent automatically.

The support and email migrations are forward-only. Validate them and their RLS policies against a non-production Supabase database before deployment; tests mock Resend and do not send live mail.