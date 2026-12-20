from pydantic import BaseModel, Field
from datetime import datetime
from typing import Literal
import uuid

def _id() -> str:
    return uuid.uuid4().hex[:8]

class Weights(BaseModel):
    capability: float = 0.30
    load: float = 0.15
    reliability: float = 0.20
    eta: float = 0.20
    confidence: float = 0.15

class Master(BaseModel):
    kind: Literal["ai", "human"] = "human"
    name: str = "Human Master"

class Goal(BaseModel):
    text: str = ""
    brief: str = ""
    success_criteria: str = ""
    status: Literal["active", "awaiting_review", "completed"] = "active"
    final_summary: str = ""

class User(BaseModel):
    username: str = Field(min_length=3, max_length=32)
    password_hash: str
    recovery_hash: str = ""
    created_at: datetime = Field(default_factory=datetime.utcnow)
    workspace_ids: list[str] = Field(default_factory=list)

class Agent(BaseModel):
    id: str = Field(default_factory=_id)
    name: str = Field(min_length=2, max_length=40)
    kind: Literal["ai", "human"] = "ai"
    provider: Literal["gemini", "custom", "human"] = "gemini"
    endpoint: str = ""
    capabilities: list[str] = Field(default_factory=list)
    reliability: float = 0.9
    load: float = 0.0
    status: Literal["available", "busy", "offline"] = "available"
    created_at: datetime = Field(default_factory=datetime.utcnow)

class Bid(BaseModel):
    agent_id: str
    agent_name: str
    capability_match: float = Field(ge=0.0, le=1.0)
    load: float = Field(ge=0.0, le=1.0)
    reliability: float = Field(ge=0.0, le=1.0)
    eta_minutes: float = Field(gt=0)
    confidence: float = Field(ge=0.0, le=1.0)
    note: str = ""
    score: float = 0.0

class Visibility(BaseModel):
    manager: bool = True
    user: bool = True
    agents: bool = True

class QualityCheck(BaseModel):
    passed: bool = True
    score: float = 0.0
    reason: str = ""
    checked_at: str = ""

class Task(BaseModel):
    id: str = Field(default_factory=_id)
    title: str = Field(min_length=2, max_length=120)
    description: str = ""
    capability_needed: str = ""
    success_criteria: str = ""
    depends_on: list[str] = Field(default_factory=list)
    status: Literal[
        "created", "blocked", "bidding", "assigned",
        "in_progress", "pending_review", "done", "rejected"
    ] = "created"
    assigned_to: str | None = None
    assigned_name: str | None = None
    bids: list[Bid] = Field(default_factory=list)
    visibility: Visibility = Field(default_factory=Visibility)
    result: str = ""
    approval: Literal["pending", "approved", "rejected"] = "pending"
    rejected_reasons: list[str] = Field(default_factory=list)
    rejected_agents: list[str] = Field(default_factory=list)
    attempts: int = 0
    quality: QualityCheck = Field(default_factory=QualityCheck)
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)

class Workspace(BaseModel):
    id: str = Field(default_factory=_id)
    name: str = Field(min_length=2, max_length=60)
    description: str = ""
    mode: Literal["ai", "human", "hybrid"] = "hybrid"
    owner: str
    master: Master = Field(default_factory=Master)
    goal: Goal = Field(default_factory=Goal)
    weights: Weights = Field(default_factory=Weights)
    agents: list[Agent] = Field(default_factory=list)
    tasks: list[Task] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=datetime.utcnow)

class ActivityEvent(BaseModel):
    id: str = Field(default_factory=_id)
    ts: datetime = Field(default_factory=datetime.utcnow)
    kind: str
    message: str
    actor: str = "manager"
    task_id: str | None = None