"""Application service layer."""

from .auth import verify_token
from .models import User


class AccountService:
    def register(self, token: str, email: str) -> str:
        verify_token(token)
        user = User(email)
        return user.save()
