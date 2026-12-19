"""Domain models for sample_app."""


class BaseEntity:
    def validate(self) -> bool:
        return True


class User(BaseEntity):
    def __init__(self, email: str) -> None:
        self.email = email

    def save(self) -> str:
        self.validate()
        return f"saved:{self.email}"
