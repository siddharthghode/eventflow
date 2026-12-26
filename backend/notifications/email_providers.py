from dataclasses import dataclass
from html import escape
import logging
import uuid

import boto3
from botocore.exceptions import (
    BotoCoreError,
    ClientError,
    ConnectTimeoutError,
    ConnectionClosedError,
    EndpointConnectionError,
    NoCredentialsError,
    PartialCredentialsError,
    ReadTimeoutError,
)
from django.conf import settings

logger = logging.getLogger(__name__)

_TRANSIENT_SES_ERROR_CODES = frozenset(
    {
        "Throttling",
        "ThrottlingException",
        "LimitExceededException",
        "ServiceUnavailable",
        "ServiceUnavailableException",
        "InternalFailure",
        "RequestTimeout",
        "RequestTimeoutException",
        "PriorRequestNotComplete",
        "TooManyRequestsException",
    }
)


class EmailDeliveryError(RuntimeError):
    """Base error raised when an email provider cannot deliver a notification."""


class TransientEmailDeliveryError(EmailDeliveryError):
    """Retryable provider failure (network timeout, throttling, 5xx)."""


class PermanentEmailDeliveryError(EmailDeliveryError):
    """Non-retryable provider or configuration failure."""


@dataclass(frozen=True)
class EmailDeliveryResult:
    provider: str
    message_id: str


class EmailProvider:
    name = "base"

    def send(self, notification):
        raise NotImplementedError


class ConsoleEmailProvider(EmailProvider):
    """Local development provider that simulates delivery without sending email."""

    name = "console"

    def send(self, notification):
        message_id = f"console-{uuid.uuid4()}"
        logger.info(
            "Simulated email delivery",
            extra={
                "provider": self.name,
                "provider_message_id": message_id,
                "notification_id": str(notification.pk),
                "tenant_id": str(notification.tenant_id),
            },
        )
        return EmailDeliveryResult(provider=self.name, message_id=message_id)


def _render_html_body(subject, message):
    safe_subject = escape(subject)
    safe_message = escape(message).replace("\n", "<br>\n")
    return (
        "<!doctype html>"
        "<html><body>"
        f"<h2>{safe_subject}</h2>"
        f"<p>{safe_message}</p>"
        "</body></html>"
    )


def classify_ses_client_error(error):
    response = getattr(error, "response", None) or {}
    error_info = response.get("Error") or {}
    code = error_info.get("Code", "Unknown")
    http_status = (response.get("ResponseMetadata") or {}).get("HTTPStatusCode")
    detail = f"SES error ({code}, HTTP {http_status})" if http_status else f"SES error ({code})"

    if code in _TRANSIENT_SES_ERROR_CODES or http_status == 429 or (isinstance(http_status, int) and http_status >= 500):
        return TransientEmailDeliveryError(detail)
    return PermanentEmailDeliveryError(detail)


class SesEmailProvider(EmailProvider):
    """Amazon SES email delivery provider using the AWS default credential chain."""

    name = "ses"

    def __init__(self, *, region_name=None, from_email=None, client=None):
        self.region_name = (region_name or settings.AWS_REGION).strip()
        self.from_email = (from_email if from_email is not None else settings.SES_FROM_EMAIL).strip()
        self._client = client

    def _get_client(self):
        if self._client is None:
            self._client = boto3.client("ses", region_name=self.region_name)
        return self._client

    def send(self, notification):
        if not self.from_email:
            raise PermanentEmailDeliveryError("SES_FROM_EMAIL is not configured.")

        client = self._get_client()
        try:
            response = client.send_email(
                Source=self.from_email,
                Destination={"ToAddresses": [notification.recipient]},
                Message={
                    "Subject": {"Data": notification.subject, "Charset": "UTF-8"},
                    "Body": {
                        "Text": {"Data": notification.message, "Charset": "UTF-8"},
                        "Html": {
                            "Data": _render_html_body(notification.subject, notification.message),
                            "Charset": "UTF-8",
                        },
                    },
                },
            )
        except (NoCredentialsError, PartialCredentialsError) as error:
            raise PermanentEmailDeliveryError(
                f"AWS credentials unavailable for SES: {error.__class__.__name__}"
            ) from error
        except ClientError as error:
            raise classify_ses_client_error(error) from error
        except (EndpointConnectionError, ConnectionClosedError, ConnectTimeoutError, ReadTimeoutError) as error:
            raise TransientEmailDeliveryError(
                f"SES connection failed: {error.__class__.__name__}"
            ) from error
        except BotoCoreError as error:
            raise PermanentEmailDeliveryError(
                f"SES client error: {error.__class__.__name__}"
            ) from error

        message_id = str(response.get("MessageId") or "")
        logger.info(
            "Email accepted by Amazon SES",
            extra={
                "provider": self.name,
                "provider_message_id": message_id,
                "notification_id": str(notification.pk),
                "tenant_id": str(notification.tenant_id),
                "aws_region": self.region_name,
            },
        )
        return EmailDeliveryResult(provider=self.name, message_id=message_id)


def get_email_provider(provider_name=None):
    name = (provider_name if provider_name is not None else settings.EMAIL_PROVIDER).strip().lower()
    if name == ConsoleEmailProvider.name:
        return ConsoleEmailProvider()
    if name == SesEmailProvider.name:
        return SesEmailProvider()
    raise PermanentEmailDeliveryError(f"Unsupported EMAIL_PROVIDER: {name!r}.")
