from html import escape
from typing import Any
from urllib.parse import urlsplit

import httpx

from app.config import get_settings


class EmailDeliveryError(RuntimeError):
    pass


class EmailNotConfigured(EmailDeliveryError):
    pass


def email_delivery_configured() -> bool:
    settings = get_settings()
    return bool(settings.resend_api_key.strip() and settings.resend_from.strip())


def support_notifications_configured() -> bool:
    settings = get_settings()
    return email_delivery_configured() and bool(settings.support_inbox_email.strip())


async def send_resend_email(
    *,
    to: str,
    subject: str,
    html: str,
    text: str,
    idempotency_key: str,
    reply_to: str | None = None,
) -> str:
    settings = get_settings()
    if not settings.resend_api_key.strip() or not settings.resend_from.strip():
        raise EmailNotConfigured("Transactional email is not configured.")
    if not idempotency_key or len(idempotency_key) > 256 or "\r" in idempotency_key or "\n" in idempotency_key:
        raise ValueError("An email idempotency key must be a non-empty value under 257 characters.")
    if any(character in to for character in "\r\n") or any(character in subject for character in "\r\n"):
        raise ValueError("Email recipient and subject must not contain line breaks.")

    payload: dict[str, Any] = {
        "from": settings.resend_from,
        "to": [to],
        "subject": subject,
        "html": html,
        "text": text,
    }
    if reply_to:
        if any(character in reply_to for character in "\r\n"):
            raise ValueError("Reply-to must not contain line breaks.")
        payload["reply_to"] = reply_to

    try:
        async with httpx.AsyncClient(timeout=15, follow_redirects=False, trust_env=False) as client:
            response = await client.post(
                "https://api.resend.com/emails",
                headers={
                    "Authorization": f"Bearer {settings.resend_api_key}",
                    "Content-Type": "application/json",
                    "Idempotency-Key": idempotency_key,
                },
                json=payload,
            )
    except httpx.TimeoutException as error:
        raise EmailDeliveryError("The email provider timed out.") from error
    except httpx.RequestError as error:
        raise EmailDeliveryError("The email provider is unavailable.") from error

    if response.status_code not in {200, 201}:
        raise EmailDeliveryError("The email provider rejected the message.")
    try:
        email_id = response.json().get("id")
    except (ValueError, AttributeError) as error:
        raise EmailDeliveryError("The email provider returned an invalid response.") from error
    if not isinstance(email_id, str) or not email_id:
        raise EmailDeliveryError("The email provider returned an invalid response.")
    return email_id


def render_support_email(
    *,
    heading: str,
    intro: str,
    subject: str,
    message: str,
    action_url: str,
    action_label: str,
) -> tuple[str, str]:
    parsed_url = urlsplit(action_url)
    if parsed_url.scheme not in {"http", "https"} or not parsed_url.netloc or parsed_url.username or parsed_url.password:
        raise ValueError("The support email action URL must be an absolute HTTP(S) URL.")

    safe_heading = escape(heading)
    safe_intro = escape(intro)
    safe_subject = escape(subject)
    safe_message = escape(message)
    safe_url = escape(action_url, quote=True)
    safe_action_label = escape(action_label)
    html = f"""<!doctype html>
<html lang="en">
  <body style="margin:0;background:#f3f6fb;color:#14243a;font-family:Arial,Helvetica,sans-serif;">
    <div style="display:none;max-height:0;overflow:hidden;opacity:0;">{safe_intro}</div>
    <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background:#f3f6fb;padding:32px 12px;">
      <tr><td align="center">
        <table role="presentation" width="600" cellspacing="0" cellpadding="0" style="max-width:600px;background:#ffffff;border:1px solid #dfe6f0;border-radius:16px;overflow:hidden;">
          <tr><td style="padding:24px 32px;background:#143a9b;color:#ffffff;font-size:18px;font-weight:700;letter-spacing:.04em;">STURDY</td></tr>
          <tr><td style="padding:32px;">
            <h1 style="margin:0 0 12px;font-size:24px;line-height:1.3;color:#14243a;">{safe_heading}</h1>
            <p style="margin:0 0 24px;font-size:15px;line-height:1.6;color:#52637a;">{safe_intro}</p>
            <div style="margin:0 0 24px;padding:18px;background:#f5f8fc;border:1px solid #e3eaf3;border-radius:10px;">
              <p style="margin:0 0 10px;font-size:13px;font-weight:700;color:#273c5a;">{safe_subject}</p>
              <p style="margin:0;font-size:14px;line-height:1.65;color:#52637a;white-space:pre-wrap;">{safe_message}</p>
            </div>
            <a href="{safe_url}" style="display:inline-block;padding:12px 18px;border-radius:8px;background:#d9f36a;color:#14243a;font-size:14px;font-weight:700;text-decoration:none;">{safe_action_label}</a>
            <p style="margin:24px 0 0;font-size:12px;line-height:1.6;color:#718198;">If the button doesn’t work, copy this address into your browser:<br><span style="word-break:break-all;">{safe_url}</span></p>
          </td></tr>
          <tr><td style="padding:18px 32px;border-top:1px solid #e3eaf3;color:#718198;font-size:12px;line-height:1.5;">Sturdy support · Secure workflow automation</td></tr>
        </table>
      </td></tr>
    </table>
  </body>
</html>"""
    text = f"{heading}\n\n{intro}\n\n{subject}\n{message}\n\n{action_label}: {action_url}\n\nSturdy support"
    return html, text