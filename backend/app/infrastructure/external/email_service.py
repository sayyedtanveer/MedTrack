from __future__ import annotations

from abc import abstractmethod
from html import escape
from typing import Optional
from urllib.parse import urlencode

from backend.app.infrastructure.logging.logger import get_logger

logger = get_logger(__name__)


class IEmailService:
    """Abstract email service — swap stub for SendGrid/SES in production."""

    @abstractmethod
    async def send_email(
        self,
        to: str,
        subject: str,
        body: str,
        html_body: Optional[str] = None,
    ) -> None: ...


class StubEmailService(IEmailService):
    """Phase 0 stub — logs emails instead of sending."""

    async def send_email(
        self,
        to: str,
        subject: str,
        body: str,
        html_body: Optional[str] = None,
    ) -> None:
        logger.info(
            "Email stub: would send email",
            extra={"to": to, "subject": subject},
        )


async def send_password_reset_link(
    email_service: IEmailService | None,
    *,
    recipient: str,
    frontend_url: str,
    login_path: str,
    token: str,
) -> None:
    if email_service is None or isinstance(email_service, StubEmailService):
        logger.warning("Password reset email delivery is not configured")
        return

    query = urlencode({"mode": "reset"})
    fragment = urlencode({"token": token})
    link = f"{frontend_url.rstrip('/')}{login_path}?{query}#{fragment}"
    try:
        await email_service.send_email(
            to=recipient,
            subject="Reset your MedTrack password",
            body=(
                f"Open this link to reset your MedTrack password:\n\n{link}\n\n"
                "The link expires in one hour and can only be used once. "
                "If you didn't request this, you can ignore this email."
            ),
            html_body=(
                "<h2>Reset your MedTrack password</h2>"
                f'<p><a href="{escape(link, quote=True)}">Set a new password</a></p>'
                "<p>The link expires in one hour and can only be used once.</p>"
                "<p>If you didn't request this, you can ignore this email.</p>"
            ),
        )
    except Exception as exc:
        logger.warning(
            "Password reset email delivery failed",
            extra={"error_type": type(exc).__name__},
        )
