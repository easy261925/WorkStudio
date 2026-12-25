from pydantic import BaseModel, Field
from typing import Any, Optional
class Project(BaseModel): id:str; name:str; description:str=''
class PendingReviewItem(BaseModel):
 id:str; project_id:str; module:str; supplier:str='未指定'; source_path:str; vault_path:str=''; payload:dict[str,Any]=Field(default_factory=dict); confidence:float=0.0; uncertain_fields:list[str]=Field(default_factory=list); status:str='pending'
class ApprovalRequest(BaseModel): payload:dict[str,Any]
class Material(BaseModel): name:str; specification:str=''; unit:str=''; quantity:str='0.00'; unit_price:str='0.00'; amount:str='0.00'; paid:bool=False; supplier:str=''
class Labor(BaseModel): name:str; month:str=''; amount:str='0.00'; paid:bool=False
class Change(BaseModel): date:str; drawing_no:str=''; content:str=''; quantity:str='0.00'; amount:str='0.00'
