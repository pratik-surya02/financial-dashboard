"""Welcome e-mail. Two ways to send, chosen by environment variables (nothing is sent if neither is set):

  Gmail / any SMTP server:  SMTP_HOST=smtp.gmail.com  SMTP_PORT=587  SMTP_USER=you@gmail.com
                            SMTP_PASS=<16-character Google app password>  MAIL_FROM="RedFlag Terminal <you@gmail.com>"
  Resend (HTTPS API):       RESEND_API_KEY=re_...  MAIL_FROM="RedFlag Terminal <hello@yourdomain.com>"

By default the welcome mail goes to Gmail sign-ups only (gmail.com / googlemail.com). WELCOME_EMAIL_ALL=1 sends it to
every new account."""
import html
import json
import os
import smtplib
import ssl
import urllib.request
from email.message import EmailMessage

GMAIL = ("gmail.com", "googlemail.com")


def configured():
    return bool(os.environ.get("RESEND_API_KEY") or (os.environ.get("SMTP_HOST") and os.environ.get("SMTP_USER")))


def wants_welcome(email: str) -> bool:
    return os.environ.get("WELCOME_EMAIL_ALL") == "1" or email.lower().rsplit("@", 1)[-1] in GMAIL


def _sender():
    return os.environ.get("MAIL_FROM") or os.environ.get("SMTP_USER") or "RedFlag Terminal <onboarding@resend.dev>"


def welcome_content(name: str, app_url: str):
    first = (name or "there").split()[0]
    subject = "Thanks for signing up to RedFlag Terminal"
    text = (f"Hi {first},\n\nThanks for signing up to RedFlag Terminal.\n\n"
            "You can now screen any US-listed company's SEC filings for forensic-accounting red flags: 45 sub-industries, "
            "1,620 flags, each calculated on a trailing-twelve-month basis from 10-K and 10-Q data, with every figure traced "
            "to its filing.\n\n"
            f"Open the terminal: {app_url}\n\n"
            "Information only. Not investment advice.\n\n— The RedFlag Terminal team\n")
    e = html.escape
    body = f"""<!doctype html><html><body style="margin:0;background:#f4f5f7;font-family:Inter,Segoe UI,Arial,sans-serif;color:#111827">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="padding:32px 12px"><tr><td align="center">
<table role="presentation" width="560" cellpadding="0" cellspacing="0" style="max-width:560px;background:#ffffff;border-radius:12px;overflow:hidden;border:1px solid #e5e7eb">
<tr><td style="background:#0b1220;padding:22px 28px;color:#fff;font-weight:700;font-size:18px;letter-spacing:.3px">
<span style="display:inline-block;width:10px;height:10px;border-radius:2px;background:#ef4444;margin-right:8px"></span>RedFlag Terminal</td></tr>
<tr><td style="padding:28px">
<h1 style="margin:0 0 12px;font-size:22px">Thanks for signing up, {e(first)}.</h1>
<p style="margin:0 0 14px;line-height:1.6;color:#374151">Your account is ready. RedFlag Terminal screens any US-listed company's SEC filings
for forensic-accounting signals: 45 sub-industries and 1,620 flags, each calculated on a trailing-twelve-month basis from
10-K and 10-Q data, with every figure traced back to its filing.</p>
<ul style="margin:0 0 18px;padding-left:18px;line-height:1.7;color:#374151">
<li>A health score for each of the last three years</li><li>Every flag with its formula, figures, filing and threshold</li>
<li>Your own thresholds and watchlist, saved to your account</li></ul>
<a href="{e(app_url)}" style="display:inline-block;background:#2563eb;color:#fff;text-decoration:none;padding:11px 20px;border-radius:8px;font-weight:600">Open the terminal</a>
<p style="margin:22px 0 0;font-size:12px;color:#6b7280;line-height:1.5">Information only. Not investment advice. Figures are drawn from public SEC filings
and screened against default thresholds; a signal is not an accusation or an opinion on any company.</p>
</td></tr></table></td></tr></table></body></html>"""
    return subject, text, body


def send(to: str, subject: str, text: str, body_html: str) -> str:
    """Returns 'sent', 'not-configured' or 'failed: <reason>'."""
    try:
        if os.environ.get("RESEND_API_KEY"):
            req = urllib.request.Request("https://api.resend.com/emails", method="POST",
                                         data=json.dumps({"from": _sender(), "to": [to], "subject": subject, "html": body_html, "text": text}).encode(),
                                         headers={"Authorization": "Bearer " + os.environ["RESEND_API_KEY"], "Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=10) as r:
                r.read()
            return "sent"
        if os.environ.get("SMTP_HOST") and os.environ.get("SMTP_USER"):
            msg = EmailMessage()
            msg["From"], msg["To"], msg["Subject"] = _sender(), to, subject
            msg.set_content(text)
            msg.add_alternative(body_html, subtype="html")
            port = int(os.environ.get("SMTP_PORT", "587"))
            ctx = ssl.create_default_context()
            if port == 465:
                with smtplib.SMTP_SSL(os.environ["SMTP_HOST"], port, context=ctx, timeout=10) as s:
                    s.login(os.environ["SMTP_USER"], os.environ.get("SMTP_PASS", ""))
                    s.send_message(msg)
            else:
                with smtplib.SMTP(os.environ["SMTP_HOST"], port, timeout=10) as s:
                    s.starttls(context=ctx)
                    s.login(os.environ["SMTP_USER"], os.environ.get("SMTP_PASS", ""))
                    s.send_message(msg)
            return "sent"
        return "not-configured"
    except Exception as e:  # never block sign-up on e-mail
        return f"failed: {type(e).__name__}"
