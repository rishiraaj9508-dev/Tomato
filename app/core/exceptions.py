from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

class AppError(Exception):
    def __init__(self, status: int, code: str, message: str):
        self.status, self.code, self.message = status, code, message

def reply(status, code, message):
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status)

def install(app):
    @app.exception_handler(AppError)
    def app_error(_, e):
        return reply(e.status, e.code, e.message)

    @app.exception_handler(RequestValidationError)
    def invalid(_, e):
        first = e.errors()[0]
        field = ".".join(str(p) for p in first["loc"])
        return reply(422, "VALIDATION_ERROR", f"{field}: {first['msg']}")

    @app.exception_handler(HTTPException)
    def http_error(_, e):
        return reply(e.status_code, "HTTP_ERROR", str(e.detail))
