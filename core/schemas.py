from pydantic import BaseModel
from typing import Optional
from enum import Enum

class UseCaseCategory(str, Enum):
    RESIDENTIAL = "Residential"
    AGRICULTURE = "Agriculture"
    DAIRY_POULTRY = "Dairy/Poultry"
    COMMERCIAL = "Commercial"

class CustomerProfile(BaseModel):
    location_or_village: Optional[str] = None
    district_or_city: Optional[str] = None  
    state: Optional[str] = None
    tds: Optional[int] = None
    pipe_size: Optional[float] = None
    flow_rate: Optional[int] = None
    daily_consumption: Optional[int] = None
    pumping_hours: Optional[int] = None
    use_case: Optional[UseCaseCategory] = None
    selected_model: Optional[str] = None 