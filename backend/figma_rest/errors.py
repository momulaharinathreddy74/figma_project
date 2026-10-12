"""The one exception the REST import raises."""


class FigmaError(Exception):
    """A problem the caller can show: `status` is the HTTP status the backend answers with."""

    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.status = status
