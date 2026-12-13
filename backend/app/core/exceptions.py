from fastapi import HTTPException, status


class AppError(HTTPException):
    """Base domain HTTP error."""

    def __init__(self, status_code: int, detail: str, code: str = "app_error") -> None:
        super().__init__(status_code=status_code, detail={"message": detail, "code": code})


class NotFoundError(AppError):
    def __init__(self, resource: str) -> None:
        super().__init__(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"{resource} not found",
            code="not_found",
        )


class ForbiddenError(AppError):
    def __init__(self, detail: str = "You do not have access to this resource") -> None:
        super().__init__(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=detail,
            code="forbidden",
        )


class ConflictError(AppError):
    def __init__(self, detail: str) -> None:
        super().__init__(
            status_code=status.HTTP_409_CONFLICT,
            detail=detail,
            code="conflict",
        )


class BadRequestError(AppError):
    def __init__(self, detail: str) -> None:
        super().__init__(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=detail,
            code="bad_request",
        )


class ExternalServiceError(AppError):
    def __init__(self, detail: str) -> None:
        super().__init__(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=detail,
            code="external_service_unavailable",
        )
