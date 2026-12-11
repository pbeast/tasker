class TaskerError(Exception):
    exit_code = 1
    code = "error"

    def __init__(self, message: str, *, hint: str | None = None, candidates: list[dict] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.hint = hint
        self.candidates = candidates or []

    def to_dict(self) -> dict:
        error: dict = {"code": self.code, "message": self.message}
        if self.hint:
            error["hint"] = self.hint
        if self.candidates:
            error["candidates"] = self.candidates
        return {"error": error}


class UsageError(TaskerError):
    exit_code = 2
    code = "usage"


class NotInitialized(UsageError):
    code = "not_initialized"

    def __init__(self) -> None:
        super().__init__(
            "Tasker is not initialized.",
            hint="Run `tasker init` in the folder that should hold tasker data.",
        )


class NotFound(TaskerError):
    exit_code = 3
    code = "not_found"


class Ambiguous(TaskerError):
    exit_code = 4
    code = "ambiguous"


class TransitionNotAllowed(TaskerError):
    exit_code = 5
    code = "transition_not_allowed"


class ExternalError(TaskerError):
    exit_code = 6
    code = "external"
