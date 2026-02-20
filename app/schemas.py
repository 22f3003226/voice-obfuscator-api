from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: str
    model_config = {"json_schema_extra": {"example": {"status": "ok"}}}


class ErrorResponse(BaseModel):
    detail: str
    model_config = {"json_schema_extra": {"example": {"detail": "Unsupported file type '.txt'."}}}

