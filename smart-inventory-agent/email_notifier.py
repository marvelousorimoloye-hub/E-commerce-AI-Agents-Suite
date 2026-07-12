#email_notifier.py
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from urllib.parse import quote
from dotenv import load_dotenv
import os
from datetime import datetime

load_dotenv()

# Base URL of your n8n instance - the decision links point at n8n's
# webhook (path: inventory-decision, GET), which forwards to this agent's
# /webhook/decision endpoint. Set N8N_WEBHOOK_BASE_URL in .env, e.g.:
#   N8N_WEBHOOK_BASE_URL=https://n8n.cloud
# or for local testing:
#   N8N_WEBHOOK_BASE_URL=http://localhost:5678
N8N_WEBHOOK_BASE_URL = os.getenv("N8N_WEBHOOK_BASE_URL")


def _build_decision_link(base_url: str, thread_id: str, decision: str) -> str:
    return (
        f"{base_url}/webhook/inventory-decision"
        f"?thread_id={quote(thread_id)}&decision={quote(decision)}"
    )


def send_approval_email(summary_text: str, recipient_email: str = None, thread_id: str = None):
    """Send approval request via email, with clickable approve/reject/modify
    links when both a thread_id and N8N_WEBHOOK_BASE_URL are available."""

    sender_email = os.getenv("SENDER_EMAIL")
    sender_password = os.getenv("SENDER_PASSWORD")   # App password if using Gmail
    
    # KEEPS RECIPIENT FALLBACK: Reads from .env if not passed directly
    if not recipient_email:
        recipient_email = os.getenv("RECIPIENT_EMAIL")

    if not recipient_email:
        print("❌ Error: No RECIPIENT_EMAIL provided as an argument or found in .env")
        return False

    msg = MIMEMultipart("alternative")
    msg['From'] = sender_email
    msg['To'] = recipient_email
    msg['Subject'] = f"Inventory Approval Required - {datetime.now().strftime('%Y-%m-%d')}"

    links_available = bool(thread_id and N8N_WEBHOOK_BASE_URL)

    if links_available:
        approve_url = _build_decision_link(N8N_WEBHOOK_BASE_URL, thread_id, "approve")
        reject_url = _build_decision_link(N8N_WEBHOOK_BASE_URL, thread_id, "reject")
        modify_url = _build_decision_link(N8N_WEBHOOK_BASE_URL, thread_id, "modify")
        thread_note = f"\nReference ID: {thread_id}\n"
        links_plain = (
            f"\nApprove: {approve_url}\n"
            f"Reject:  {reject_url}\n"
            f"Modify:  {modify_url}\n"
        )
    else:
        thread_note = f"\nReference ID: {thread_id}\n" if thread_id else ""
        links_plain = (
            "\nNo decision links available - either thread_id or "
            "N8N_WEBHOOK_BASE_URL is missing. Call /webhook/decision "
            "directly with this Reference ID and one of: approve, reject, modify.\n"
        )

    # ---- Plain text version (fallback for clients that don't render HTML) ----
    body_plain = f"""
Dear Owner,

The Smart Inventory Agent has completed forecasting and generated purchase recommendations.

SUMMARY:
{summary_text}
{thread_note}{links_plain}
NOTE: Automatic email-reply parsing isn't wired up yet (see the TODO in
orchestrator.py) - use the links above, or call /webhook/decision directly
with this Reference ID and one of: approve, reject, modify.

Thank you,
Smart Inventory Agent
    """
    msg.attach(MIMEText(body_plain, 'plain'))

    # ---- HTML version with button-styled links, only if links are available ----
    if links_available:
        summary_html = summary_text.replace("\n", "<br>")
        body_html = f"""
        <html>
          <body style="font-family: Arial, sans-serif; color: #222;">
            <p>Dear Owner,</p>
            <p>The Smart Inventory Agent has completed forecasting and generated purchase recommendations.</p>
            <p><strong>SUMMARY:</strong><br>{summary_html}</p>
            <p style="margin-top: 20px;">
              <a href="{approve_url}" style="background:#2e7d32;color:#fff;padding:10px 18px;border-radius:6px;text-decoration:none;margin-right:8px;">Approve</a>
              <a href="{reject_url}" style="background:#c62828;color:#fff;padding:10px 18px;border-radius:6px;text-decoration:none;margin-right:8px;">Reject</a>
              <a href="{modify_url}" style="background:#ef6c00;color:#fff;padding:10px 18px;border-radius:6px;text-decoration:none;">Modify</a>
            </p>
            <p style="color:#777;font-size:12px;">Reference ID: {thread_id}<br>
            Note: clicking Modify re-runs the forecast/supplier/approval steps and will send a new summary once ready.</p>
          </body>
        </html>
        """
        msg.attach(MIMEText(body_html, 'html'))

    try:
        # CHANGED BACK TO 587: Using a hardcoded IP to bypass DNS 'getaddrinfo' errors
        server = smtplib.SMTP('142.251.4.108', 587)
        server.ehlo()
        server.starttls()
        server.ehlo()
        server.login(sender_email, sender_password)
        server.send_message(msg)
        server.quit()
        print(f"Approval email sent successfully to {recipient_email}!")
        return True
    except Exception as e:
        print(f"Failed to send email: {e}")
        return False
