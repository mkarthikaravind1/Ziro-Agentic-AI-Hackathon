class NotFound(Exception):
    pass


class Conflict(Exception):
    """The request is valid but not allowed in the current state."""


class Invalid(Exception):
    def __init__(self, errors: list[str]):
        super().__init__("; ".join(errors))
        self.errors = errors
