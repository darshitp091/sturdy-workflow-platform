# Sturdy email setup: Resend, Supabase, and Namecheap

Sturdy uses two outbound paths and one inbox provider:

- Resend SMTP sends Supabase Auth emails.
- The Sturdy backend uses the Resend Email API for support notifications and staff replies.
- Namecheap hosts the human-readable inbox. Google Workspace is optional; it is not required for Resend or Supabase SMTP.

The examples below use `usesturdy.online`. Keep every secret in the corresponding service settings; never put Resend keys in Vercel's `NEXT_PUBLIC_*` variables or send them in chat.

## 1. Keep the Namecheap inbox working

Create the mailbox addresses you actually need in the Namecheap email product. A practical starting point is `support@usesturdy.online` for the support queue, with `billing@usesturdy.online` and `hello@usesturdy.online` as additional human inboxes or aliases if your plan supports them. Auth confirmation and password-reset mail does not need its own receiving mailbox.

Do not replace or delete the current root (`@`) MX records used by Namecheap. If Namecheap Private Email is what you purchased, its documented root MX records are `mx1.privateemail.com` and `mx2.privateemail.com`; use the values shown by your own Namecheap email plan if they differ. Keep its existing SPF/DKIM records as well.

## 2. Verify a separate sending domain in Resend

1. In Resend, open **Domains** and add `send.usesturdy.online` as a dedicated sending subdomain.
2. Copy the exact DNS records Resend displays into Namecheap Advanced DNS. Record types and values can vary by account and domain, so do not substitute guessed records.
3. Add records only for the `send` subdomain. Do not edit the Namecheap root MX records or remove its existing mailbox authentication records.
4. Wait for Resend to show the domain as verified before sending to customer addresses. DNS verification may take time to propagate.

Resend may show a return-path MX/TXT pair or different records for newer domains. Follow its dashboard exactly. If you already have a record with the same host/name, stop and reconcile the records instead of creating conflicting SPF entries. Configure DMARC deliberately; do not create a second `_dmarc` TXT record if one already exists.

## 3. Create two restricted Resend API keys

Create one key for each system, choose **Sending access** (not full access), and restrict each key to `send.usesturdy.online` if Resend offers the domain restriction:

- `Sturdy Supabase Auth SMTP` — copy this key into Supabase's SMTP password field.
- `Sturdy backend support mail` — put this key in Render as `RESEND_API_KEY` and locally in `backend/.env` only when testing locally.

Resend shows a key only once. If a key is lost or exposed, revoke it and create a replacement. A sending-only key is sufficient for the backend's `POST /emails` calls.

## 4. Connect Resend SMTP to hosted Supabase Auth

In the Sturdy Supabase project, open **Authentication → Email** under **Notifications**, then choose **SMTP Settings** and enable custom SMTP. Enter:

| Setting | Value |
| --- | --- |
| Sender name | `Sturdy` |
| Sender email | `notifications@send.usesturdy.online` |
| SMTP host | `smtp.resend.com` |
| SMTP port | `465` |
| SMTP username | `resend` |
| SMTP password | The `Sturdy Supabase Auth SMTP` sending-only API key |

Save, then send a test signup confirmation and password reset to an inbox you control. Keep email confirmation enabled. Check both the inbox and spam folder, and verify that links return to `https://www.usesturdy.online` rather than localhost or an unrecognized domain.

## 5. Configure the branded hosted templates

The source templates are in `supabase/templates/` and are referenced by `supabase/config.toml` for local Supabase. They use Sturdy’s blue-and-meadow palette, a responsive table layout, inline styles, and text-based branding so the message remains readable if images are blocked. Hosted Supabase does **not** automatically read those files; open **Authentication → Email Templates** in the hosted dashboard and copy the matching HTML file into each template:

- Confirm signup → `confirmation.html`
- Reset password → `recovery.html`
- Magic link → `magic_link.html`
- Invite user → `invite.html`
- Change email address → `email_change.html`
- Reauthentication → `reauthentication.html`

The repository also includes password-changed and email-changed security notification templates. Enable those only from the hosted Auth security-notification controls and review the wording/available variables before saving. Keep every Supabase placeholder intact when copying the HTML. After a template edit, save the corresponding hosted template; changing this repository alone does not change emails sent by the live project. Leave Resend click/open tracking disabled for Auth messages because link rewriting and link-prefetching scanners can consume one-time confirmation URLs. Test each enabled flow; confirmation, recovery, email change, invite, reauthentication, and magic link are distinct templates and should not all be assumed to have fired after one test.

## 6. Configure Sturdy's support sender

The backend settings are listed in `backend/.env.example`. For local development, set them in the ignored `backend/.env`; in production, add the same settings to Render's `sturdy-api` service environment and redeploy after reviewing the release:

```dotenv
RESEND_API_KEY=<backend sending-only key>
RESEND_FROM="Sturdy <notifications@send.usesturdy.online>"
SUPPORT_INBOX_EMAIL=support@usesturdy.online
SUPPORT_REPLY_TO=support@usesturdy.online
PUBLIC_APP_URL=https://www.usesturdy.online
```

Only `RESEND_API_KEY` is secret. The backend uses unique Resend idempotency keys for ticket notifications and staff replies; Resend retains these keys for 24 hours. Staff replies are written to the ticket first and only emailed when an owner/admin explicitly sends the reply. A failed delivery leaves the message in the ticket and is shown as a failed status. Replies sent from Sturdy go to the ticket creator; a customer who replies directly to the notification reaches the Namecheap inbox, but that inbound reply is not automatically imported into the Sturdy ticket.

Before deploying, apply and verify the forward-only migration `202612130001_resend_support_email.sql` on a non-production database. Then test a real signup/recovery email, a customer support request (receipt plus inbox notification), and an admin reply. Confirm `support@usesturdy.online` can receive and reply using the Namecheap mail client. These steps require your account/DNS actions; no email is sent by the automated test suite.

## References

- [Resend: Supabase SMTP setup](https://resend.com/docs/send-with-supabase-smtp)
- [Resend: API key creation and permissions](https://resend.com/docs/create-an-api-key)
- [Resend: domain setup](https://resend.com/docs/add-a-domain)
- [Resend: idempotency keys](https://resend.com/docs/dashboard/emails/idempotency-keys)
- [Supabase: custom SMTP](https://supabase.com/docs/guides/auth/auth-smtp)
- [Supabase: hosted email templates](https://supabase.com/docs/guides/auth/auth-email-templates)
- [Namecheap: Private Email DNS records](https://www.namecheap.com/support/knowledgebase/article.aspx/1338/2176/how-to-set-up-namecheap-private-email-dns-records-for-domains-on-namecheap-basicpremium-nameservers)