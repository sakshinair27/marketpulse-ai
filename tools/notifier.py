"""
Tool: notify_approver / send_report_email
Delivery + human-in-the-loop notification tools. notify_approver posts the
pending report summary to Slack with Approve/Reject links pointing at the
FastAPI approval server (webhook_server.py); send_report_email delivers the
final, human-approved report. Both are retried and both fail loudly rather
than silently swallowing delivery errors, since a "successful" run that
never reached a human is worse than a run that raises.
"""
from __future__ import annotations

import logging
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import requests

from src.config import settings
from src.retry import ToolError, with_retries
from tools import tracing

logger = logging.getLogger("marketpulse.tools.notifier")


@with_retries(max_attempts=3, retry_on=(requests.RequestException,))
def _post_slack(payload: dict) -> None:
    resp = requests.post(settings.slack_webhook_url, json=payload, timeout=10)
    resp.raise_for_status()


def notify_approver(run_id: str, report_preview: str, watchlist: list[str]) -> None:
    """Posts a Slack message with Approve/Reject links. In demo/no-webhook
    mode, logs the notification instead of raising, since a missing Slack
    webhook shouldn't block a local demo run from reaching the pending state.
    """
    approve_url = f"{settings.approval_server_base_url}/approve/{run_id}?token={settings.approval_secret}"
    reject_url = f"{settings.approval_server_base_url}/reject/{run_id}?token={settings.approval_secret}"

    trace_url = tracing.get_trace_url(run_id)
    trace_line = f"\n:mag: <{trace_url}|View full trace (cost/latency per step)>" if trace_url else ""

    text = (
        f":rotating_light: *MarketPulse AI — report awaiting approval*\n"
        f"Run `{run_id}` covering: {', '.join(watchlist)}\n\n"
        f"*Preview:*\n{report_preview[:500]}...\n\n"
        f"<{approve_url}|:white_check_mark: Approve & Send> | <{reject_url}|:x: Reject>"
        f"{trace_line}"
    )

    if not settings.slack_webhook_url:
        logger.warning("SLACK_WEBHOOK_URL not set — skipping Slack notification, logging instead:\n%s", text)
        return

    try:
        _post_slack({"text": text})
        logger.info("Slack approval notification sent for run_id=%s", run_id)
    except Exception as exc:  # noqa: BLE001
        logger.error("notify_approver failed for run_id=%s: %s", run_id, exc)
        raise ToolError(f"notify_approver failed: {exc}") from exc


@with_retries(max_attempts=3, retry_on=(smtplib.SMTPException, OSError))
def _send_smtp(subject: str, body_markdown: str) -> None:
    msg = MIMEMultipart()
    msg["From"] = settings.smtp_user
    msg["To"] = settings.report_recipient_email
    msg["Subject"] = subject
    msg.attach(MIMEText(body_markdown, "plain"))

    with smtplib.SMTP(settings.smtp_host, settings.smtp_port) as server:
        server.starttls()
        server.login(settings.smtp_user, settings.smtp_password)
        server.send_message(msg)


def send_report_email(run_id: str, report_markdown: str) -> bool:
    subject = f"MarketPulse AI — Competitive Intelligence Report ({run_id})"
    if not settings.smtp_user or not settings.smtp_password:
        logger.warning("SMTP not configured — skipping email delivery for run_id=%s (report saved to disk instead)", run_id)
        return False
    try:
        _send_smtp(subject, report_markdown)
        logger.info("Report emailed for run_id=%s", run_id)
        return True
    except Exception as exc:  # noqa: BLE001
        logger.error("send_report_email failed for run_id=%s: %s", run_id, exc)
        raise ToolError(f"send_report_email failed: {exc}") from exc
