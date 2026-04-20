"""
Sends the weekly report as an HTML email via Gmail SMTP.

Setup:
  1. Enable 2-Step Verification on your Google account
  2. Generate an App Password: myaccount.google.com/apppasswords
     (Select app: Mail, device: Windows Computer)
  3. Add to config.json:
       "email": {
         "from": "you@gmail.com",
         "to": "you@gmail.com",
         "app_password": "xxxx xxxx xxxx xxxx"
       }
"""

import logging
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path

log = logging.getLogger(__name__)


def send_report(report_path: str, matched_count: int, config: dict) -> bool:
    """
    Sends the HTML report by email. Returns True on success.
    Silently skips if email is not configured.
    """
    email_cfg = config.get("email")
    if not email_cfg:
        return False

    from_addr = email_cfg.get("from", "")
    to_addr = email_cfg.get("to", from_addr)
    app_password = email_cfg.get("app_password", "")

    if not from_addr or not app_password:
        log.warning("Email configured but 'from' or 'app_password' is missing — skipping.")
        return False

    html_content = Path(report_path).read_text(encoding="utf-8")
    subject = f"LuxeSwap Weekly Report — {matched_count} matches"

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = from_addr
    msg["To"] = to_addr
    msg.attach(MIMEText(html_content, "html", "utf-8"))

    try:
        log.info("Sending report to %s ...", to_addr)
        with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
            server.login(from_addr, app_password)
            server.sendmail(from_addr, to_addr, msg.as_string())
        log.info("Email sent.")
        return True
    except Exception as e:
        log.error("Failed to send email: %s", e)
        return False
