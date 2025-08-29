"""
Pydantic models for AI validation and contact enrichment schemas
"""
from pydantic import BaseModel, Field, HttpUrl, validator
from typing import List, Optional, Literal, Dict, Any
from datetime import datetime


class Evidence(BaseModel):
    """Evidence quote with source URL for AI decisions"""
    quote: str = Field(min_length=6, max_length=240, description="Verbatim quote from source")
    source_url: Optional[HttpUrl] = None

    @validator('quote')
    def validate_quote(cls, v):
        """Ensure quote is meaningful and not just whitespace"""
        if not v.strip():
            raise ValueError("Quote cannot be empty or whitespace")
        return v.strip()


class ValidationResult(BaseModel):
    """Structured result from AI candidate validation"""
    key: str = Field(description="Unique candidate key")
    canonical_name: str = Field(min_length=1, max_length=100, description="Standardized restaurant name")
    window_label: Literal["IN_30_60", "LT_30", "GT_60", "UNKNOWN", "CONFLICTING"] = Field(description="Opening window classification")
    normalized_date: Optional[str] = Field(None, pattern=r'^\d{4}-\d{2}-\d{2}$', description="Opening date in YYYY-MM-DD format")
    p_open_30_60: float = Field(ge=0.0, le=1.0, description="Probability of opening in 30-60 days")
    signals: Dict[str, bool] = Field(description="Signal flags (explicit_date, opening_soon, hiring, soft_open)")
    evidence: List[Evidence] = Field(min_items=1, max_items=5, description="Supporting evidence quotes")
    reasons: str = Field(max_length=240, description="Brief explanation of validation decision")
    aka: Optional[List[str]] = Field(None, description="Alternative names/aliases found")
    address_guess: Optional[str] = Field(None, max_length=200, description="Inferred address")
    domain_guess: Optional[str] = Field(None, max_length=100, description="Official website domain")

    @validator('evidence')
    def validate_evidence_count(cls, v):
        """Ensure at least one piece of evidence"""
        if len(v) == 0:
            raise ValueError("At least one piece of evidence required")
        return v

    @validator('p_open_30_60')
    def validate_probability(cls, v):
        """Ensure probability is reasonable"""
        if v < 0 or v > 1:
            raise ValueError("Probability must be between 0 and 1")
        return v


class ContactResult(BaseModel):
    """Structured result from contact extraction"""
    name: str = Field(min_length=1, max_length=100, description="Person's full name")
    title: Optional[str] = Field(None, max_length=50, description="Job title/role")
    email: Optional[str] = Field(None, pattern=r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$')
    phone: Optional[str] = Field(None, pattern=r'[\(\)\-\.\s\d]{10,20}')
    source_url: HttpUrl = Field(description="URL where contact was found")
    confidence: float = Field(ge=0.0, le=1.0, description="Confidence in contact accuracy")
    evidence: List[Evidence] = Field(min_items=1, max_items=3, description="Supporting evidence")

    @validator('confidence')
    def validate_confidence(cls, v):
        """Ensure confidence is reasonable"""
        if v < 0 or v > 1:
            raise ValueError("Confidence must be between 0 and 1")
        return v


class EnrichmentResult(BaseModel):
    """Complete contact enrichment result"""
    restaurant_key: str = Field(description="Restaurant candidate key")
    contacts: List[ContactResult] = Field(max_items=10, description="Extracted contacts")
    owner_guess: Optional[Dict[str, Any]] = Field(None, description="Best guess for owner")
    search_plan: List[str] = Field(description="URLs/strategies that were attempted")
    timestamp: datetime = Field(default_factory=datetime.now, description="When enrichment was performed")


class ValidationBatch(BaseModel):
    """Batch of validation results"""
    results: List[ValidationResult] = Field(description="Individual validation results")
    batch_size: int = Field(description="Number of candidates processed")
    timestamp: datetime = Field(default_factory=datetime.now, description="When batch was processed")
    model_version: str = Field(default="v1.0", description="AI model/version used")
