from uuid import UUID
from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes
)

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

logger = get_logger(__name__)


def get_agent_repo() -> AgentRepository:
    return AgentRepository(db)


def get_binding_repo() -> BindingRepository:
    return BindingRepository(db)


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Start command - show help."""
    help_text = """
🤖 <b>Octo Profile Manager</b>

<b>Agent Management:</b>
/agents - Show online agents
/bind &lt;agent_id&gt; - Bind agent to this chat
/unbind [agent_id] - Unbind agent (or all)
/myagents - Show your bindings

<b>Profile Management:</b>
/create - Create new profile (with proxy)
/create_noproxy - Create profile without proxy
/myprofiles - List your profiles

Use /help for detailed instructions.
"""
    await update.message.reply_html(help_text)


async def cmd_agents(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show online agents."""
    repo = get_agent_repo()
    agents = await repo.get_online_agents()
    
    if not agents:
        await update.message.reply_text("❌ No online agents")
        return
    
    lines = ["<b>Online Agents:</b>\n"]
    for agent in agents:
        last_seen = agent.last_seen.strftime("%H:%M:%S")
        lines.append(
            f"• <code>{agent.agent_id}</code>\n"
            f"  {agent.hostname} (seen {last_seen})"
        )
    
    await update.message.reply_html("\n\n".join(lines))


async def cmd_bind(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Bind agent to chat."""
    if not context.args:
        await update.message.reply_text(
            "Usage: /bind <agent_id>\n"
            "Use /agents to see available agents"
        )
        return
    
    try:
        agent_id = UUID(context.args[0])
    except ValueError:
        await update.message.reply_text("❌ Invalid agent_id format")
        return
    
    chat_id = str(update.effective_chat.id)
    binding_repo = get_binding_repo()
    agent_repo = get_agent_repo()
    
    try:
        await binding_repo.bind(chat_id, agent_id)
        agent = await agent_repo.find_by_id(agent_id)
        hostname = agent.hostname if agent else "unknown"
        
        await update.message.reply_html(
            f"✅ Bound to agent:\n"
            f"<code>{agent_id}</code>\n"
            f"<b>{hostname}</b>"
        )
        
        logger.info(
            "telegram_bind",
            chat_id=chat_id,
            agent_id=str(agent_id)
        )
        
    except AgentNotFoundException:
        await update.message.reply_text(
            "❌ Agent not found. Make sure agent is running."
        )
    except BindingLimitExceededException as e:
        await update.message.reply_text(f"❌ {str(e)}")


async def cmd_unbind(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Unbind agent from chat."""
    chat_id = str(update.effective_chat.id)
    binding_repo = get_binding_repo()
    
    agent_id = None
    if context.args:
        try:
            agent_id = UUID(context.args[0])
        except ValueError:
            await update.message.reply_text("❌ Invalid agent_id format")
            return
    
    count = await binding_repo.unbind(chat_id, agent_id)
    
    if count > 0:
        await update.message.reply_text(f"✅ Removed {count} binding(s)")
    else:
        await update.message.reply_text("❌ No bindings to remove")


async def cmd_myagents(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show user's agent bindings."""
    chat_id = str(update.effective_chat.id)
    binding_repo = get_binding_repo()
    
    bindings = await binding_repo.get_chat_bindings(chat_id)
    
    if not bindings:
        await update.message.reply_text(
            "❌ No bindings.\nUse /agents and /bind to connect an agent."
        )
        return
    
    lines = ["<b>Your Agents:</b>\n"]
    for agent, binding in bindings:
        status = "🟢" if agent.is_online() else "🔴"
        bound_time = binding.bound_at.strftime("%Y-%m-%d %H:%M")
        
        lines.append(
            f"{status} <b>{agent.hostname}</b>\n"
            f"  <code>{agent.agent_id}</code>\n"
            f"  Bound: {bound_time}"
        )
    
    await update.message.reply_html("\n\n".join(lines))


def register_handlers(application: Application):
    """Register agent command handlers."""
    application.add_handler(CommandHandler("start", cmd_start))
    application.add_handler(CommandHandler("agents", cmd_agents))
    application.add_handler(CommandHandler("bind", cmd_bind))
    application.add_handler(CommandHandler("unbind", cmd_unbind))
    application.add_handler(CommandHandler("myagents", cmd_myagents))