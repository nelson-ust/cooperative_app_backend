#app/email/smtp_utils.py
"""
app/email/smtp_utils.py

SMTP email utility functions for the Cooperative App.

Purpose
-------
This module provides:

- generic SMTP email sending
- OTP email delivery
- SMS fallback abstraction
- "best available channel" delivery logic

Supported Features
------------------
- STARTTLS support for Office 365 / port 587
- SMTP SSL support for providers using port 465
- configurable timeout and retry behavior
- multipart email with both plain text and HTML bodies
- OTP delivery by email first, then SMS fallback if available

Important Note
--------------
This module reads all SMTP configuration from `app.configurations.config.settings`.
Because settings now explicitly loads `.env`, SMTP values should be available
as long as the `.env` file is present and app restart has occurred.
"""

from __future__ import annotations

import smtplib
import ssl
import time
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Optional

from app.configurations.config import settings
from app.configurations.logging_config import logger


def _to_bool(value: object) -> bool:
    """
    Convert a value into a boolean using common truthy strings.

    Truthy values:
    - 1
    - true
    - yes
    - on
    """
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def _clean(value: object) -> str:
    """
    Normalize string-like configuration values.

    This removes:
    - surrounding whitespace
    - accidental surrounding quotes
    """
    return str(value or "").strip().strip('"').strip("'").strip()


# ---------------------------------------------------------------------------
# SMTP CONFIGURATION
# ---------------------------------------------------------------------------
# Read SMTP values from centralized settings. These are resolved once when
# the module is imported, which is why the application must be restarted
# after updating .env values.
SMTP_SERVER = _clean(getattr(settings, "SMTP_SERVER", ""))
SMTP_PORT = int(getattr(settings, "SMTP_PORT", 587) or 587)
SMTP_USERNAME = _clean(getattr(settings, "SMTP_USERNAME", ""))
SMTP_PASSWORD = _clean(getattr(settings, "SMTP_PASSWORD", ""))

# Prefer DEFAULT_FROM_EMAIL, then FROM_EMAIL, then SMTP_USERNAME.
FROM_EMAIL = (
    _clean(getattr(settings, "DEFAULT_FROM_EMAIL", None))
    or _clean(getattr(settings, "FROM_EMAIL", None))
    or SMTP_USERNAME
)

SMTP_TIMEOUT = int(getattr(settings, "SMTP_TIMEOUT", 20) or 20)
SMTP_RETRIES = int(getattr(settings, "SMTP_RETRIES", 2) or 2)
SMTP_DEBUG = _to_bool(getattr(settings, "SMTP_DEBUG", False))

SMTP_USE_SSL = _to_bool(getattr(settings, "SMTP_USE_SSL", False))
SMTP_USE_TLS = _to_bool(
    getattr(settings, "SMTP_USE_TLS", False)
    or getattr(settings, "SMTP_USE_STARTTLS", False)
)

# If transport flags were not explicitly set, infer a reasonable default.
if not SMTP_USE_SSL and not SMTP_USE_TLS:
    SMTP_USE_SSL = SMTP_PORT == 465
    SMTP_USE_TLS = SMTP_PORT in {25, 587} and not SMTP_USE_SSL


# ---------------------------------------------------------------------------
# INTERNAL HELPERS
# ---------------------------------------------------------------------------

def _validate_smtp_config() -> None:
    """
    Validate SMTP configuration before attempting email delivery.

    Raises:
        ValueError: If one or more required SMTP settings are missing.
    """
    missing_fields: list[str] = []

    if not SMTP_SERVER:
        missing_fields.append("SMTP_SERVER")
    if not SMTP_PORT:
        missing_fields.append("SMTP_PORT")
    if not SMTP_USERNAME:
        missing_fields.append("SMTP_USERNAME")
    if not SMTP_PASSWORD:
        missing_fields.append("SMTP_PASSWORD")
    if not FROM_EMAIL:
        missing_fields.append("DEFAULT_FROM_EMAIL/FROM_EMAIL")

    if missing_fields:
        raise ValueError(
            "SMTP configuration is incomplete. Missing: "
            + ", ".join(missing_fields)
        )


def _build_message(
    *,
    recipient: str,
    subject: str,
    html_body: str,
    plain_body: Optional[str] = None,
) -> MIMEMultipart:
    """
    Build a multipart email message with plain text and HTML versions.

    Args:
        recipient: Destination email address.
        subject: Email subject.
        html_body: HTML email body.
        plain_body: Optional plain-text alternative body.

    Returns:
        A fully prepared MIMEMultipart message.

    Raises:
        ValueError: If recipient is missing.
    """
    cleaned_recipient = _clean(recipient)
    if not cleaned_recipient:
        raise ValueError("Recipient email is required.")

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = FROM_EMAIL
    msg["To"] = cleaned_recipient

    # Fallback plain text body for non-HTML email clients.
    fallback_plain = (
        _clean(plain_body)
        or "Please open this email in an HTML-capable email client."
    )

    msg.attach(MIMEText(fallback_plain, "plain"))
    msg.attach(MIMEText(html_body or "", "html"))
    return msg


# ---------------------------------------------------------------------------
# GENERIC EMAIL SENDER
# ---------------------------------------------------------------------------

def send_email(
    *,
    recipient: str,
    subject: str,
    html_body: str,
    plain_body: Optional[str] = None,
) -> bool:
    """
    Send an email using configured SMTP transport.

    Supports:
    - implicit SSL/TLS (usually port 465)
    - STARTTLS (usually port 587)
    - retry with exponential backoff
    - multipart plain-text + HTML email body

    Args:
        recipient: Destination email address.
        subject: Email subject line.
        html_body: HTML content of the email.
        plain_body: Optional plain-text version.

    Returns:
        True if email was sent successfully, otherwise False.
    """
    cleaned_recipient = _clean(recipient)

    try:
        _validate_smtp_config()
        msg = _build_message(
            recipient=cleaned_recipient,
            subject=subject,
            html_body=html_body,
            plain_body=plain_body,
        )
    except Exception as exc:
        logger.exception("Failed to prepare email message: %s", exc)
        return False

    last_exc: Optional[Exception] = None

    for attempt in range(1, max(1, SMTP_RETRIES) + 1):
        server = None
        try:
            context = ssl.create_default_context()

            # Use SMTP_SSL for providers expecting implicit TLS.
            if SMTP_USE_SSL:
                server = smtplib.SMTP_SSL(
                    SMTP_SERVER,
                    SMTP_PORT,
                    timeout=SMTP_TIMEOUT,
                    context=context,
                )
            else:
                # Use standard SMTP connection, then upgrade with STARTTLS if enabled.
                server = smtplib.SMTP(
                    SMTP_SERVER,
                    SMTP_PORT,
                    timeout=SMTP_TIMEOUT,
                )

            server.set_debuglevel(1 if SMTP_DEBUG else 0)
            server.ehlo()

            if not SMTP_USE_SSL and SMTP_USE_TLS:
                server.starttls(context=context)
                server.ehlo()

            server.login(SMTP_USERNAME, SMTP_PASSWORD)
            server.sendmail(FROM_EMAIL, [cleaned_recipient], msg.as_string())

            logger.info(
                "Email sent successfully to %s with subject=%r",
                cleaned_recipient,
                subject,
            )
            return True

        except smtplib.SMTPAuthenticationError as exc:
            # Authentication errors are not retryable until config/credentials change.
            last_exc = exc
            logger.exception(
                "SMTP authentication failed while sending to %s: %s",
                cleaned_recipient,
                exc,
            )
            break

        except (
            smtplib.SMTPConnectError,
            smtplib.SMTPServerDisconnected,
            smtplib.SMTPRecipientsRefused,
            smtplib.SMTPDataError,
            TimeoutError,
            OSError,
        ) as exc:
            # Temporary network/server issues may succeed on retry.
            last_exc = exc
            logger.exception(
                "SMTP send attempt %s/%s failed for %s: %s",
                attempt,
                SMTP_RETRIES,
                cleaned_recipient,
                exc,
            )
            if attempt < max(1, SMTP_RETRIES):
                time.sleep(min(2 ** attempt, 8))

        except Exception as exc:
            # Unexpected issues should be logged and stop retry loop.
            last_exc = exc
            logger.exception(
                "Unexpected email send error for %s: %s",
                cleaned_recipient,
                exc,
            )
            break

        finally:
            # Close SMTP connection cleanly if possible.
            if server is not None:
                try:
                    server.quit()
                except Exception:
                    try:
                        server.close()
                    except Exception:
                        pass

    if last_exc:
        logger.error("Email delivery failed for %s after retries.", cleaned_recipient)
    return False


# ---------------------------------------------------------------------------
# OTP EMAIL
# ---------------------------------------------------------------------------

def send_otp_email(
    *,
    recipient_email: str,
    otp: str,
    expiry_minutes: int,
    app_name: str = "Cooperative Application",
) -> bool:
    """
    Send an OTP email for second-factor authentication.

    Args:
        recipient_email: Destination email address.
        otp: One-time password code.
        expiry_minutes: OTP expiry duration in minutes.
        app_name: Application label shown in email subject/content.

    Returns:
        True if email was delivered successfully, otherwise False.
    """
    subject = f"{app_name} Login OTP"

    plain_body = (
        f"Your OTP is {otp}. "
        f"It expires in {expiry_minutes} minute(s). "
        f"If you did not request this, please ignore this message."
    )

    html_body = f"""
    <html>
      <body style="font-family: Arial, sans-serif; color: #333; line-height: 1.6;">
        <p>Your one-time password (OTP) is:</p>
        <h2 style="letter-spacing: 4px;">{otp}</h2>
        <p>This code expires in <strong>{expiry_minutes} minute(s)</strong>.</p>
        <p>If you did not request this login, please ignore this email.</p>
      </body>
    </html>
    """

    ok = send_email(
        recipient=recipient_email,
        subject=subject,
        html_body=html_body,
        plain_body=plain_body,
    )

    if ok:
        logger.info("OTP email sent to %s", recipient_email)
    else:
        logger.error("Failed to send OTP email to %s", recipient_email)

    return ok


# ---------------------------------------------------------------------------
# SMS ABSTRACTION
# ---------------------------------------------------------------------------

def send_sms(*, recipient_phone: str, message: str) -> bool:
    """
    SMS abstraction placeholder.

    This method is intentionally a stub. Replace its body with your actual
    SMS provider implementation such as:
    - Termii
    - Twilio
    - Infobip

    Args:
        recipient_phone: Recipient phone number.
        message: SMS body.

    Returns:
        True if SMS provider configuration exists and send logic succeeds.
        Currently returns False when SMS provider config is incomplete.
    """
    provider = getattr(settings, "SMS_PROVIDER", None)
    api_key = getattr(settings, "SMS_API_KEY", None)

    if not provider or not api_key:
        logger.warning(
            "SMS delivery skipped because SMS provider configuration is incomplete."
        )
        return False

    logger.info(
        "SMS provider abstraction reached for %s via provider=%s",
        recipient_phone,
        provider,
    )
    logger.debug("SMS message payload: %s", message)
    return True


def send_otp_sms(
    *,
    recipient_phone: str,
    otp: str,
    expiry_minutes: int,
    app_name: str = "Cooperative Application",
) -> bool:
    """
    Send an OTP through SMS using the SMS abstraction.

    Args:
        recipient_phone: Destination phone number.
        otp: One-time password code.
        expiry_minutes: OTP expiry duration in minutes.
        app_name: Application label.

    Returns:
        True if SMS send succeeds, otherwise False.
    """
    message = (
        f"{app_name} OTP: {otp}. "
        f"It expires in {expiry_minutes} minute(s). "
        f"Do not share this code."
    )
    return send_sms(recipient_phone=recipient_phone, message=message)


# ---------------------------------------------------------------------------
# BEST-AVAILABLE CHANNEL DELIVERY
# ---------------------------------------------------------------------------

def send_otp_via_best_available_channel(
    *,
    email: Optional[str],
    phone_number: Optional[str],
    otp: str,
    expiry_minutes: int,
    app_name: str = "Cooperative Application",
) -> str:
    """
    Send OTP using the best available delivery channel.

    Delivery priority:
    1. Email
    2. SMS fallback

    Args:
        email: Contributor/user email address.
        phone_number: Contributor/user phone number.
        otp: One-time password.
        expiry_minutes: OTP expiry duration.
        app_name: Application label.

    Returns:
        "EMAIL" if email delivery succeeds.
        "SMS" if SMS delivery succeeds.

    Raises:
        ValueError: If no delivery channel succeeds.
    """
    if email:
        try:
            if send_otp_email(
                recipient_email=email,
                otp=otp,
                expiry_minutes=expiry_minutes,
                app_name=app_name,
            ):
                return "EMAIL"
        except Exception as exc:
            logger.warning("OTP email delivery failed for %s: %s", email, exc)

    if phone_number:
        try:
            if send_otp_sms(
                recipient_phone=phone_number,
                otp=otp,
                expiry_minutes=expiry_minutes,
                app_name=app_name,
            ):
                return "SMS"
        except Exception as exc:
            logger.warning("OTP SMS delivery failed for %s: %s", phone_number, exc)

    raise ValueError("No available delivery channel succeeded for OTP.")