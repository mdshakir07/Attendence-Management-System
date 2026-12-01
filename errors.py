class ApiError(Exception):
    def __init__(
        self,
        message="Request could not be completed.",
        status_code=400,
        error_code="BAD_REQUEST",
        details=None,
    ):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.error_code = error_code
        self.details = details or {}

    def to_dict(self):
        payload = {
            "success": False,
            "error_code": self.error_code,
            "message": self.message,
        }
        if self.details:
            payload["details"] = self.details
        return payload
