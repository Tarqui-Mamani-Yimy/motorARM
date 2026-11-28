class EngineError(Exception):
    """A request that is valid JSON but cannot be evaluated. Maps to the contract's Error schema."""

    def __init__(self, code: str, message: str, details: dict | None = None, status_code: int = 422):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details
        self.status_code = status_code

    def to_body(self) -> dict:
        error = {"code": self.code, "message": self.message}
        if self.details is not None:
            error["details"] = self.details
        return {"error": error}
