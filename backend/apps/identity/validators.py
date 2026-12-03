from django.core.exceptions import ValidationError


class MinimumDistinctCharactersValidator:
    """Reject passwords made of very few distinct characters, such as 'aaaaaaaaaaaa'."""

    def __init__(self, min_distinct=6):
        self.min_distinct = min_distinct

    def validate(self, password, user=None):
        if len(set(password)) < self.min_distinct:
            raise ValidationError(
                f"A senha precisa ter pelo menos {self.min_distinct} caracteres diferentes.",
                code="password_too_repetitive",
            )

    def get_help_text(self):
        return f"A senha precisa ter pelo menos {self.min_distinct} caracteres diferentes."
