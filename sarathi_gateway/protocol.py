from typing import Optional, Dict, Any, List
from pydantic import BaseModel, Field

class ChatTurnRequest(BaseModel):
    query: str = Field(description="User prompt or instruction for Sarathi.")
    session_id: Optional[str] = Field(default="default", description="Session identifier.")

class HITLApprovalResponse(BaseModel):
    approval_id: str = Field(description="ID of the pending security approval request.")
    approved: bool = Field(description="Whether the user approved (True) or denied (False) the operation.")
    mode: str = Field(default="once", description="Approval mode: 'once', 'always', 'deny'.")

class GatewayEvent(BaseModel):
    type: str = Field(description="Event type: 'token', 'tool_call', 'tool_result', 'hitl_request', 'final_answer', 'error'")
    payload: Dict[str, Any] = Field(default_factory=dict, description="Event data.")

class SystemStatusResponse(BaseModel):
    status: str
    active_model: str
    active_provider: str
    base_url: str
    ctx_size: int
    working_dir: str
    security_mode: str
    thinking_effort: str = "medium"
