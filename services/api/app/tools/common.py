"""Models and helpers shared by all tools (metrics, search, ...)."""
from datetime import date
from pydantic import BaseModel


class DatasetInfo(BaseModel):
    """Which data produced the numbers."""

    dataset: str
    category: str
    data_version: str
    first_review_date: date
    last_review_date: date
