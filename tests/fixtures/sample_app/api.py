"""HTTP-style endpoint handlers."""

from .service import AccountService


def post_register(token: str, email: str) -> dict:
    """Handle user registration request."""
    svc = AccountService()
    return {"status": "ok", "result": svc.register(token, email)}
