from __future__ import annotations

import logging
from datetime import UTC, datetime
from enum import StrEnum
from typing import TYPE_CHECKING, Any
from uuid import uuid4

from fastapi import HTTPException
from pydantic import BaseModel, Field

from app.utils.logging_utils import log_event

if TYPE_CHECKING:
    from fastapi import FastAPI, Request
    from fastapi.exceptions import RequestValidationError

# Models


class ErrorCode(StrEnum):
    """Коды ошибок для API feature flags и экспериментов."""

    # Общие HTTP ошибки
    BAD_REQUEST = "BAD_REQUEST"
    VALIDATION_FAILED = "VALIDATION_FAILED"
    UNAUTHORIZED = "UNAUTHORIZED"
    FORBIDDEN = "FORBIDDEN"
    NOT_FOUND = "NOT_FOUND"
    INTERNAL_SERVER_ERROR = "INTERNAL_SERVER_ERROR"

    # Feature Flags
    FLAG_NOT_FOUND = "FLAG_NOT_FOUND"
    FLAG_KEY_ALREADY_EXISTS = "FLAG_KEY_ALREADY_EXISTS"
    FLAG_IN_USE = "FLAG_IN_USE"

    # Experiments
    EXPERIMENT_NOT_FOUND = "EXPERIMENT_NOT_FOUND"
    EXPERIMENT_NAME_ALREADY_EXISTS = "EXPERIMENT_NAME_ALREADY_EXISTS"
    EXPERIMENT_INVALID_STATUS_TRANSITION = "EXPERIMENT_INVALID_STATUS_TRANSITION"
    EXPERIMENT_INVALID_TRAFFIC = "EXPERIMENT_INVALID_TRAFFIC"
    EXPERIMENT_NO_VARIANTS = "EXPERIMENT_NO_VARIANTS"
    EXPERIMENT_WEIGHTS_INVALID = "EXPERIMENT_WEIGHTS_INVALID"

    # Variants
    VARIANT_NOT_FOUND = "VARIANT_NOT_FOUND"
    VARIANT_NAME_DUPLICATE = "VARIANT_NAME_DUPLICATE"

    # Events
    EVENT_INVALID_TYPE = "EVENT_INVALID_TYPE"
    EVENT_BATCH_TOO_LARGE = "EVENT_BATCH_TOO_LARGE"
    EVENT_DECISION_NOT_FOUND = "EVENT_DECISION_NOT_FOUND"

    # Authentication & Users
    INVALID_CREDENTIALS = "INVALID_CREDENTIALS"
    TOKEN_EXPIRED = "TOKEN_EXPIRED"
    TOKEN_INVALID = "TOKEN_INVALID"
    USER_NOT_FOUND = "USER_NOT_FOUND"
    USER_ALREADY_EXISTS = "USER_ALREADY_EXISTS"
    USER_INACTIVE = "USER_INACTIVE"
    PERMISSION_DENIED = "PERMISSION_DENIED"

    # Approver Groups
    APPROVER_GROUP_NOT_FOUND = "APPROVER_GROUP_NOT_FOUND"
    APPROVER_GROUP_ALREADY_EXISTS = "APPROVER_GROUP_ALREADY_EXISTS"
    INVALID_APPROVER = "INVALID_APPROVER"

    # Approvals
    APPROVAL_NOT_FOUND = "APPROVAL_NOT_FOUND"
    APPROVAL_ALREADY_EXISTS = "APPROVAL_ALREADY_EXISTS"
    EXPERIMENT_NOT_APPROVED = "EXPERIMENT_NOT_APPROVED"
    EXPERIMENT_ALREADY_APPROVED = "EXPERIMENT_ALREADY_APPROVED"
    INSUFFICIENT_APPROVALS = "INSUFFICIENT_APPROVALS"
    NOT_ELIGIBLE_APPROVER = "NOT_ELIGIBLE_APPROVER"


class ApiHTTPException(HTTPException):
    def __init__(
        self,
        *,
        status_code: int,
        code: ErrorCode,
        message: str,
        details: dict[str, Any] | None = None,
    ):
        super().__init__(status_code=status_code, detail=message)
        self.api_code = code
        self.api_details = details
        self.api_message = message

    def to_api_error(self, api_path: str):
        return ApiError(
            code=self.api_code,
            message=self.api_message,
            traceId=str(uuid4()),
            timestamp=datetime.now(UTC),
            path=api_path,
            details=self.api_details,
        )


class ApiError(BaseModel):
    code: ErrorCode = Field(
        description="Код ошибки (машиночитаемый). Используется для программной обработки ошибок на клиенте."
    )
    message: str = Field(description="Человекочитаемое сообщение (для отображения пользователю)")
    traceId: str = Field(
        description="Уникальный идентификатор запроса для трейсинга. Используется для поиска в логах при отладке"
    )
    timestamp: datetime = Field(
        default_factory=lambda: datetime.now(UTC),
        description="Время возникновения ошибки (ISO 8601, UTC)",
    )
    path: str = Field(description="Путь запроса, на котором произошла ошибка")
    details: dict[str, Any] | None = Field(default=None, description="Дополнительные детали ошибки")


class FieldError(BaseModel):
    field: str = Field(
        description="Имя поля с ошибкой (может быть вложенным, например 'location.latitude')"
    )
    issue: str = Field(description="Описание проблемы")
    rejectedValue: Any | None = Field(
        default=None, description="Значение, которое не прошло валидацию"
    )


class ValidationError(BaseModel):
    code: ErrorCode = Field(
        description="Код ошибки (машиночитаемый). Используется для программной обработки ошибок на клиенте."
    )
    message: str = Field(description="Человекочитаемое сообщение (для отображения пользователю)")
    traceId: str = Field(
        description="Уникальный идентификатор запроса для трейсинга. Используется для поиска в логах при отладке"
    )
    timestamp: datetime = Field(
        default_factory=lambda: datetime.now(UTC),
        description="Время возникновения ошибки (ISO 8601, UTC)",
    )
    path: str = Field(description="Путь запроса, на котором произошла ошибка")
    fieldErrors: list[FieldError]


class FlagError(BaseModel):
    flag_key: str
    error: ErrorCode


class DomainError(Exception):
    """Базовый класс для доменных ошибок."""

    pass


class ApproverGroupError(DomainError):
    """Ошибка, связанная с группой утверждающих."""

    def __init__(self, group_id: str, error: ErrorCode):
        self.group_id = group_id
        self.error = error
        super().__init__(f"ApproverGroup {group_id}: {error}")


# Exception Handlers
logger = logging.getLogger(__name__)


async def validation_exception_handler(request: Request, exc: RequestValidationError):
    """Обработчик ошибок валидации FastAPI/Pydantic (422/400)."""
    from fastapi import status
    from fastapi.encoders import jsonable_encoder
    from fastapi.responses import JSONResponse

    errors = exc.errors()
    log_event(
        logger,
        level=logging.WARNING,
        event="request.validation_failed",
        service="ab-api",
        path=str(request.url.path),
        errors_count=len(errors),
    )
    is_parse_error = [
        err.get("type")
        for err in errors
        if err.get("type") in {"json_invalid", "json_decode_error", "value_error.jsondecode"}
    ]
    if is_parse_error:
        if "json_invalid" in is_parse_error:
            payload = ApiError(
                code=ErrorCode.BAD_REQUEST,
                message="Невалидный JSON",
                traceId=str(uuid4()),
                path=str(
                    request.url.path,
                ),
                details={"errors": errors},
            )
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content=jsonable_encoder(payload.model_dump(mode="json", exclude_none=True)),
            )
        elif "json_decode_error" in is_parse_error:
            payload = ApiError(
                code=ErrorCode.BAD_REQUEST,
                message="Слишком большой payload",
                traceId=str(uuid4()),
                path=str(
                    request.url.path,
                ),
                details={"errors": errors},
            )
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content=jsonable_encoder(payload.model_dump(mode="json", exclude_none=True)),
            )
        elif "value_error.jsondecode" in is_parse_error:
            payload = ApiError(
                code=ErrorCode.BAD_REQUEST,
                message="неподдерживаемый Content-Type",
                traceId=str(uuid4()),
                path=str(request.url.path),
                details={"errors": errors},
            )
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content=jsonable_encoder(payload.model_dump(mode="json", exclude_none=True)),
            )

    # Семантическая валидация — 422 с ValidationError
    field_errors = []
    for err in errors:
        rejected = err.get("input")
        if not isinstance(rejected, (str, int, float, bool, list, dict, type(None))):
            rejected = str(rejected)
        field_errors.append(
            FieldError(
                field=".".join(str(loc) for loc in err["loc"][1:]),
                issue=err["msg"],
                rejectedValue=rejected,
            )
        )
    validation_payload = ValidationError(
        code=ErrorCode.VALIDATION_FAILED,
        message="Некоторые поля не прошли валидацию",
        traceId=str(uuid4()),
        path=str(request.url.path),
        fieldErrors=field_errors,
    )
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content=jsonable_encoder(validation_payload.model_dump(mode="json", exclude_none=True)),
    )


async def http_exception_handler(request: Request, exc: ApiHTTPException):
    """Обработчик бизнес-исключений `ApiHTTPException`."""
    from fastapi.encoders import jsonable_encoder
    from fastapi.responses import JSONResponse

    payload = ApiError(
        code=exc.api_code,
        message=exc.api_message,
        traceId=str(uuid4()),
        path=str(
            request.url.path,
        ),
        details=exc.api_details,
    )
    log_event(
        logger,
        level=logging.WARNING,
        event="request.business_error",
        service="ab-api",
        path=str(request.url.path),
        status_code=exc.status_code,
        error_code=exc.api_code,
        message=exc.api_message,
    )
    return JSONResponse(
        status_code=exc.status_code,
        content=jsonable_encoder(payload.model_dump(mode="json", exclude_none=True)),
    )


def register_exception_handlers(app: FastAPI) -> None:
    """Регистрирует обработчики исключений на приложении FastAPI.

    Args:
        app: Экземпляр FastAPI.
    """
    from fastapi.exceptions import RequestValidationError

    app.add_exception_handler(RequestValidationError, validation_exception_handler)  # type: ignore[arg-type]
    app.add_exception_handler(ApiHTTPException, http_exception_handler)  # type: ignore[arg-type]
