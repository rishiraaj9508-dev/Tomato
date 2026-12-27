from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from slowapi.errors import RateLimitExceeded
from starlette.exceptions import HTTPException


class AppError(Exception):
    def __init__(self, status: int, code: str, message: str):
        self.status, self.code, self.message = status, code, message


def reply(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status)


def install(app) -> None:
    @app.exception_handler(AppError)
    def app_error(_, e: AppError) -> JSONResponse:
        return reply(e.status, e.code, e.message)

    @app.exception_handler(RequestValidationError)
    def invalid(_, e: RequestValidationError) -> JSONResponse:
        first = e.errors()[0]
        field = ".".join(str(p) for p in first["loc"])
        return reply(422, "VALIDATION_ERROR", f"{field}: {first['msg']}")

    @app.exception_handler(HTTPException)
    def http_error(_, e: HTTPException) -> JSONResponse:
        # Map common HTTP codes to consistent error codes
        code_map = {
            401: "UNAUTHENTICATED",
            403: "FORBIDDEN",
            404: "NOT_FOUND",
            405: "METHOD_NOT_ALLOWED",
            409: "CONFLICT",
        }
        code = code_map.get(e.status_code, "HTTP_ERROR")
        return reply(e.status_code, code, str(e.detail))

    @app.exception_handler(RateLimitExceeded)
    def rate_limit_error(_, e: RateLimitExceeded) -> JSONResponse:
        # Override slowapi's default plain-text 429 response with our envelope
        return reply(
            429,
            "RATE_LIMIT_EXCEEDED",
            f"Too many requests. Limit: {e.detail}. Please slow down.",
        )
