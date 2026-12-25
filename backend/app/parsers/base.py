from pydantic import BaseModel, Field
class ParseResult(BaseModel):
    module: str = 'adhoc'; extracted_records: list[dict] = Field(default_factory=list)
    uncertain_fields: list[str] = Field(default_factory=list); validation_warnings: list[str] = Field(default_factory=list)
    confidence: float = 0.0; source_anchors: list[dict] = Field(default_factory=list)
