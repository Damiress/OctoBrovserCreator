from datetime import datetime
from typing import Optional
from uuid import UUID
import asyncpg

from src.domain.models import Agent, ChatBinding, Profile, ProfileStatus
from src.domain.exceptions import AgentNotFoundException, BindingLimitExceededException
from src.infrastructure.database.connection import Database
from src.config.settings import settings
from src.config.logging import get_logger

logger = get_logger(__name__)


class AgentRepository:
    """Repository for agent data access."""
    
    def __init__(self, db: Database):
        self.db = db
    
    async def save(self, agent: Agent) -> None:
        """Save or update agent."""
        async with self.db.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO agents (agent_id, hostname, last_seen, created_at, metadata)
                VALUES ($1, $2, $3, $4, $5)
                ON CONFLICT (agent_id) 
                DO UPDATE SET 
                    hostname = EXCLUDED.hostname,
                    last_seen = EXCLUDED.last_seen,
                    metadata = EXCLUDED.metadata
                """,
                agent.agent_id,
                agent.hostname,
                agent.last_seen,
                agent.created_at,
                agent.metadata
            )
        logger.debug("agent_saved", agent_id=str(agent.agent_id))
    
    async def find_by_id(self, agent_id: UUID) -> Optional[Agent]:
        """Find agent by ID."""
        async with self.db.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT * FROM agents WHERE agent_id = $1",
                agent_id
            )
        
        if not row:
            return None
        
        return Agent(
            agent_id=row["agent_id"],
            hostname=row["hostname"],
            last_seen=row["last_seen"],
            created_at=row["created_at"],
            metadata=row["metadata"] or {}
        )
    
    async def find_by_hostname(self, hostname: str) -> Optional[Agent]:
        """Find most recent agent by hostname."""
        async with self.db.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT * FROM agents 
                WHERE hostname = $1 
                ORDER BY last_seen DESC 
                LIMIT 1
                """,
                hostname
            )
        
        if not row:
            return None
        
        return Agent(
            agent_id=row["agent_id"],
            hostname=row["hostname"],
            last_seen=row["last_seen"],
            created_at=row["created_at"],
            metadata=row["metadata"] or {}
        )
    
    async def get_online_agents(self, timeout_seconds: int = 300) -> list[Agent]:
        """Get all online agents."""
        cutoff = datetime.utcnow().timestamp() - timeout_seconds
        
        async with self.db.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT * FROM agents 
                WHERE EXTRACT(EPOCH FROM last_seen) > $1
                ORDER BY last_seen DESC
                """,
                cutoff
            )
        
        return [
            Agent(
                agent_id=row["agent_id"],
                hostname=row["hostname"],
                last_seen=row["last_seen"],
                created_at=row["created_at"],
                metadata=row["metadata"] or {}
            )
            for row in rows
        ]


class BindingRepository:
    """Repository for chat-agent bindings."""
    
    def __init__(self, db: Database):
        self.db = db
    
    async def bind(self, chat_id: str, agent_id: UUID) -> None:
        """Create binding between chat and agent."""
        async with self.db.transaction() as conn:
            # Check binding limit
            count = await conn.fetchval(
                "SELECT COUNT(*) FROM bindings WHERE chat_id = $1",
                chat_id
            )
            
            if count >= settings.bind_limit_per_chat:
                raise BindingLimitExceededException(
                    f"Chat {chat_id} has reached binding limit: {settings.bind_limit_per_chat}"
                )
            
            # Check agent exists
            agent_exists = await conn.fetchval(
                "SELECT EXISTS(SELECT 1 FROM agents WHERE agent_id = $1)",
                agent_id
            )
            
            if not agent_exists:
                raise AgentNotFoundException(f"Agent {agent_id} not found")
            
            # Create binding
            await conn.execute(
                """
                INSERT INTO bindings (chat_id, agent_id, bound_at)
                VALUES ($1, $2, $3)
                ON CONFLICT (chat_id, agent_id) DO NOTHING
                """,
                chat_id,
                agent_id,
                datetime.utcnow()
            )
        
        logger.info("binding_created", chat_id=chat_id, agent_id=str(agent_id))
    
    async def unbind(self, chat_id: str, agent_id: Optional[UUID] = None) -> int:
        """Remove binding(s)."""
        async with self.db.acquire() as conn:
            if agent_id:
                result = await conn.execute(
                    "DELETE FROM bindings WHERE chat_id = $1 AND agent_id = $2",
                    chat_id,
                    agent_id
                )
            else:
                result = await conn.execute(
                    "DELETE FROM bindings WHERE chat_id = $1",
                    chat_id
                )
        
        count = int(result.split()[-1])
        logger.info("bindings_removed", chat_id=chat_id, count=count)
        return count
    
    async def get_chat_bindings(self, chat_id: str) -> list[tuple[Agent, ChatBinding]]:
        """Get all bindings for a chat with agent details."""
        async with self.db.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT 
                    a.agent_id, a.hostname, a.last_seen, a.created_at, a.metadata,
                    b.chat_id, b.bound_at
                FROM bindings b
                JOIN agents a ON a.agent_id = b.agent_id
                WHERE b.chat_id = $1
                ORDER BY b.bound_at DESC
                """,
                chat_id
            )
        
        result = []
        for row in rows:
            agent = Agent(
                agent_id=row["agent_id"],
                hostname=row["hostname"],
                last_seen=row["last_seen"],
                created_at=row["created_at"],
                metadata=row["metadata"] or {}
            )
            binding = ChatBinding(
                chat_id=row["chat_id"],
                agent_id=row["agent_id"],
                bound_at=row["bound_at"]
            )
            result.append((agent, binding))
        
        return result


class ProfileRepository:
    """Repository for profile data access."""
    
    def __init__(self, db: Database):
        self.db = db
    
    async def save(self, profile: Profile) -> None:
        """Save or update profile."""
        async with self.db.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO profiles (
                    profile_id, title, agent_id, chat_id, status,
                    geolocation, proxy, fingerprint_mode,
                    created_at, updated_at, error_message, metadata
                )
                VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12)
                ON CONFLICT (profile_id)
                DO UPDATE SET
                    status = EXCLUDED.status,
                    updated_at = EXCLUDED.updated_at,
                    error_message = EXCLUDED.error_message,
                    metadata = EXCLUDED.metadata
                """,
                profile.profile_id,
                profile.title,
                profile.agent_id,
                profile.chat_id,
                profile.status.value,
                profile.geolocation.__dict__ if profile.geolocation else None,
                profile.proxy.__dict__ if profile.proxy else None,
                profile.fingerprint_mode.value,
                profile.created_at,
                profile.updated_at,
                profile.error_message,
                profile.metadata
            )
        
        logger.debug("profile_saved", profile_id=profile.profile_id)
    
    async def find_by_id(self, profile_id: str) -> Optional[Profile]:
        """Find profile by ID."""
        async with self.db.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT * FROM profiles WHERE profile_id = $1",
                profile_id
            )
        
        if not row:
            return None
        
        return self._row_to_profile(row)
    
    async def get_by_chat(self, chat_id: str, limit: int = 50) -> list[Profile]:
        """Get profiles for a chat."""
        async with self.db.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT * FROM profiles 
                WHERE chat_id = $1 
                ORDER BY created_at DESC 
                LIMIT $2
                """,
                chat_id,
                limit
            )
        
        return [self._row_to_profile(row) for row in rows]
    
    def _row_to_profile(self, row: asyncpg.Record) -> Profile:
        """Convert database row to Profile entity."""
        from src.domain.models import Geolocation, ProxyCredentials, FingerprintMode
        
        geolocation = None
        if row["geolocation"]:
            geo_data = row["geolocation"]
            geolocation = Geolocation(**geo_data)
        
        proxy = None
        if row["proxy"]:
            proxy_data = row["proxy"]
            proxy = ProxyCredentials(**proxy_data)
        
        return Profile(
            profile_id=row["profile_id"],
            title=row["title"],
            agent_id=row["agent_id"],
            chat_id=row["chat_id"],
            status=ProfileStatus(row["status"]),
            geolocation=geolocation,
            proxy=proxy,
            fingerprint_mode=FingerprintMode(row["fingerprint_mode"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            error_message=row["error_message"],
            metadata=row["metadata"] or {}
        )