class LoginError(Exception):
    def __init__(self, message: str = "Failed to login"):
        super().__init__(message)
        self.error = message


class CognitoAuthError(LoginError):
    """Cognito explicitly rejected the authentication credentials."""


_COGNITO_RETRYABLE_ERRORS = frozenset({"TooManyRequestsException"})


class CognitoRequestError(LoginError):
    """A non-authentication error occurred while calling Cognito."""

    def __init__(
        self,
        message: str = "Failed to login",
        status: int | None = None,
        error_type: str = "",
    ) -> None:
        """Keep the HTTP status and Cognito error name, when Cognito answered."""
        super().__init__(message)
        self.status = status
        self.error_type = error_type

    @property
    def retryable(self) -> bool:
        """
        Whether sending the same request again may work.

        True for network errors (no status), server errors and throttling.
        Any other 4xx means Cognito refused the request itself.
        """
        return (
            self.status is None
            or self.status >= 500
            or self.error_type in _COGNITO_RETRYABLE_ERRORS
        )


class CommandNotSentError(Exception):
    """A message couldn't be sent to the robot, which is never retried."""
