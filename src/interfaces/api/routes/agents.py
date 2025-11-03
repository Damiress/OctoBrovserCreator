from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from src.infrastructure.database.repositories import (
    AgentRepository,
    BindingRepository
)
from src.infrastructure.database.connection import db
from src.domain.exceptions import (
    AgentNotFoundException,
    BindingLimitExceededException
)
from src.config.logging import get_logger

router = APIRouter()
logger = get_logger(__name__)


class RegisterAgentRequest(BaseModel):
    hostname: str = Field(..., min_length=1, max_length=100)
    agent_id: UUID | None = None


class RegisterAgentResponse(BaseModel):
    ok: bool
    agent_id: UUID


class BindAgentRequest(BaseModel):
    chat_id: str = Field(..., min_length=1)
    agent_id: UUID


class BindAgentResponse(BaseModel):
    ok: bool
    message: str


class AgentInfo(BaseModel):
    agent_id: UUID
    hostname: str
    last_seen: str
    is_online: bool


class OnlineAgentsResponse(BaseModel):
    ok: bool
    agents: list[AgentInfo]
    count: int


def get_agent_repo() -> AgentRepository:
    """Dependency injection for AgentRepository."""
    return AgentRepository(db)


def get_binding_repo() -> BindingRepository:
    """Dependency injection for BindingRepository."""
    return BindingRepository(db)


@router.post("/register", response_model=RegisterAgentResponse)
async def register_agent(
    request: RegisterAgentRequest,
    repo: AgentRepository = Depends(get_agent_repo)
):
    """Register a new agent or update existing."""
    from src.domain.models import Agent
    from datetime import datetime
    
    agent_id = request.agent_id or UUID(uuid4().hex)
    
    agent = Agent(
        agent_id=agent_id,
        hostname=request.hostname,
        last_seen=datetime.utcnow(),
        created_at=datetime.utcnow()
    )
    
    await repo.save(agent)
    
    logger.info("agent_registered", agent_id=str(agent_id), hostname=request.hostname)
    
    return RegisterAgentResponse(ok=True, agent_id=agent_id)


@router.post("/heartbeat")
async def agent_heartbeat(
    agent_id: UUID,
    repo: AgentRepository = Depends(get_agent_repo)
):
    """Update agent heartbeat."""
    agent = await repo.find_by_id(agent_id)
    
    if not agent:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Agent not found"
        )
    
    agent.heartbeat()
    await repo.save(agent)
    
    return {"ok": True}


@router.get("/online", response_model=OnlineAgentsResponse)
async def get_online_agents(
    repo: AgentRepository = Depends(get_agent_repo)
):
    """Get list of online agents."""
    agents = await repo.get_online_agents()
    
    agent_infos = [
        AgentInfo(
            agent_id=agent.agent_id,
            hostname=agent.hostname,
            last_seen=agent.last_seen.isoformat(),
            is_online=agent.is_online()
        )
        for agent in agents
    ]
    
    return OnlineAgentsResponse(
        ok=True,
        agents=agent_infos,
        count=len(agent_infos)
    )


@router.post("/bind", response_model=BindAgentResponse)
async def bind_agent(
    request: BindAgentRequest,
    binding_repo: BindingRepository = Depends(get_binding_repo),
    agent_repo: AgentRepository = Depends(get_agent_repo)
):
    """Bind agent to chat."""
    try:
        await binding_repo.bind(request.chat_id, request.agent_id)
        
        agent = await agent_repo.find_by_id(request.agent_id)
        hostname = agent.hostname if agent else "unknown"
        
        logger.info(
            "agent_bound",
            chat_id=request.chat_id,
            agent_id=str(request.agent_id),
            hostname=hostname
        )
        
        return BindAgentResponse(
            ok=True,
            message=f"Bound to {hostname}"
        )
    except (AgentNotFoundException, BindingLimitExceededException) as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )


@router.delete("/bind/{chat_id}")
async def unbind_agent(
    chat_id: str,
    agent_id: UUID | None = None,
    repo: BindingRepository = Depends(get_binding_repo)
):
    """Unbind agent from chat."""
    count = await repo.unbind(chat_id, agent_id)
    
    return {
        "ok": True,
        "removed": count
    }