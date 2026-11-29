import json
from urllib.parse import quote
from urllib.request import Request, urlopen

from app.application.ports import NotificationGateway
from app.infrastructure.config import settings


class ConsoleNotifications(NotificationGateway):
    def send_password_reset(self, email: str, token: str) -> None:
        # Development adapter: replace with an email provider before public deployment.
        print(f"Password reset for {email}: {token}")


class ResendNotifications(NotificationGateway):
    def send_password_reset(self, email: str, token: str) -> None:
        reset_url = f"{settings.frontend_url.rstrip('/')}/?reset_token={quote(token, safe='')}"
        payload = json.dumps(
            {
                "from": settings.email_from,
                "to": [email],
                "subject": "Recuperação de acesso — Verde Soluções",
                "html": (
                    "<p>Use o link abaixo para definir uma nova senha. "
                    "Ele expira em 20 minutos.</p>"
                    f'<p><a href="{reset_url}">Redefinir minha senha</a></p>'
                ),
            }
        ).encode("utf-8")
        request = Request(
            "https://api.resend.com/emails",
            data=payload,
            headers={
                "Authorization": f"Bearer {settings.resend_api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        with urlopen(request, timeout=10) as response:
            if response.status >= 300:
                raise RuntimeError(f"Email delivery failed with HTTP {response.status}.")
