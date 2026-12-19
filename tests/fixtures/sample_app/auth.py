"""Token verification helpers."""


def verify_token(token: str) -> dict:
    """Decode and validate a bearer token."""
    if not token.startswith("tok_"):
        raise ValueError("invalid token")
    return {"user": token[4:]}
