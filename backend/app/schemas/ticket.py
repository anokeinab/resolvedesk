from typing import Literal
from pydantic import BaseModel, Field, field_validator

Category = Literal['Hardware','Software','Network','Access','Cloud','Other']
Priority = Literal['Low','Medium','High','Urgent']
Status = Literal['Open','In progress','Resolved']

class TicketCreate(BaseModel):
    title: str = Field(min_length=3, max_length=120)
    requester: str = Field(min_length=2, max_length=100)
    category: Category
    priority: Priority = 'Medium'
    description: str = Field(min_length=5, max_length=3000)
    @field_validator('title','requester','description',mode='before')
    @classmethod
    def strip(cls, value):
        return value.strip() if isinstance(value,str) else value

class TicketUpdate(BaseModel):
    status: Status
    priority: Priority
    assignee: str = Field(default='', max_length=100)
    @field_validator('assignee',mode='before')
    @classmethod
    def strip(cls, value):
        return value.strip() if isinstance(value,str) else value

