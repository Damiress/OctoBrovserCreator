from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    ConversationHandler,
    MessageHandler,
    ContextTypes,
    filters
)
import asyncio

from src.application.services.profile_service import ProfileService
from src.application.services.geo_service import GeoService
from src.application.services.proxy_service import ProxyService
from src.application.services.octo_service import OctoService
from src.infrastructure.database.repositories import (
    ProfileRepository,
    AgentRepository,
    BindingRepository
)
from src.infrastructure.database.connection import db
from src.infrastructure.http.client import http_client
from src.infrastructure.messaging.redis_bus import event_bus
from src.domain.models import FingerprintMode
from src.config.settings import settings
from src.config.logging import get_logger

logger = get_logger(__name__)

# Conversation states
LOCATION_INPUT = 1

# Global semaphore
profile_semaphore = asyncio.Semaphore(settings.octo_concurrency)


def get_profile_service() -> ProfileService:
    """Create ProfileService with all dependencies."""
    profile_repo = ProfileRepository(db)
    agent_repo = AgentRepository(db)
    geo_service = GeoService()
    proxy_service = ProxyService(http_client)
    octo_service = OctoService(http_client)
    
    return ProfileService(
        profile_repo=profile_repo,
        agent_repo=agent_repo,
        geo_service=geo_service,
        proxy_service=proxy_service,
        octo_service=octo_service,
        event_bus=event_bus,
        semaphore=profile_semaphore
    )


async def get_user_agent_id(chat_id: str):
    """Get first bound agent for user."""
    binding_repo = BindingRepository(db)
    bindings = await binding_repo.get_chat_bindings(chat_id)
    
    if not bindings:
        return None
    
    return bindings[0][0].agent_id  # First agent's ID


async def cmd_create(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Start profile creation with proxy."""
    context.user_data["use_proxy"] = True
    
    await update.message.reply_html(
        "🌍 <b>Create Profile (with proxy)</b>\n\n"
        "Enter city name or coordinates (lat,lon)\n"
        "Or send <b>Skip</b> for default (Moscow)\n\n"
        "Examples:\n"
        "• Moscow\n"
        "• 55.7558,37.6173\n"
        "• Dubai"
    )
    
    return LOCATION_INPUT


async def cmd_create_noproxy(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Start profile creation without proxy."""
    context.user_data["use_proxy"] = False
    
    await update.message.reply_html(
        "🌍 <b>Create Profile (no proxy)</b>\n\n"
        "Enter city name or coordinates (lat,lon)\n"
        "Or send <b>Skip</b> for default (Moscow)"
    )
    
    return LOCATION_INPUT


async def location_received(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle location input and create profile."""
    chat_id = str(update.effective_chat.id)
    location_input = update.message.text.strip()
    use_proxy = context.user_data.get("use_proxy", True)
    
    # Check if user has bound agent
    agent_id = await get_user_agent_id(chat_id)
    if not agent_id:
        await update.message.reply_text(
            "❌ No agent bound.\nUse /agents and /bind first."
        )
        return ConversationHandler.END
    
    # Parse skip
    if location_input.lower() in ("skip", "пропустить", "-"):
        location_input = None
    
    # Send processing message
    proxy_text = "with proxy" if use_proxy else "without proxy"
    msg = await update.message.reply_html(
        f"⏳ Creating profile {proxy_text}...\n"
        f"Location: <code>{location_input or 'Moscow'}</code>"
    )
    
    # Create profile
    service = get_profile_service()
    
    try:
        profile = await service.create_profile(
            chat_id=chat_id,
            agent_id=agent_id,
            location_input=location_input,
            use_proxy=use_proxy,
            fingerprint_mode=FingerprintMode.NOISE
        )
        
        # Success message
        proxy_info = ""
        if profile.proxy:
            proxy_info = f"\n🔗 Proxy: <code>{profile.proxy.host}:{profile.proxy.port}</code>"
        
        geo_info = ""
        if profile.geolocation:
            geo_info = (
                f"\n📍 Location: {profile.geolocation.label} "
                f"({profile.geolocation.latitude:.4f}, {profile.geolocation.longitude:.4f})"
            )
        
        await msg.edit_text(
            f"✅ <b>Profile Created</b>\n\n"
            f"🆔 ID: <code>{profile.profile_id}</code>\n"
            f"📝 Title: <b>{profile.title}</b>"
            f"{geo_info}"
            f"{proxy_info}",
            parse_mode="HTML"
        )
        
        logger.info(
            "telegram_profile_created",
            chat_id=chat_id,
            profile_id=profile.profile_id
        )
        
    except Exception as e:
        await msg.edit_text(
            f"❌ <b>Failed to create profile</b>\n\n"
            f"Error: <code>{str(e)[:200]}</code>",
            parse_mode="HTML"
        )
        
        logger.error(
            "telegram_profile_creation_failed",
            chat_id=chat_id,
            error=str(e),
            exc_info=True
        )
    
    return ConversationHandler.END


async def cancel_creation(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Cancel profile creation."""
    await update.message.reply_text("❌ Cancelled")
    return ConversationHandler.END


async def cmd_myprofiles(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show user's profiles."""
    chat_id = str(update.effective_chat.id)
    
    profile_repo = ProfileRepository(db)
    profiles = await profile_repo.get_by_chat(chat_id, limit=10)
    
    if not profiles:
        await update.message.reply_text(
            "❌ No profiles yet.\nUse /create to create one."
        )
        return
    
    lines = ["<b>Your Profiles (last 10):</b>\n"]
    
    for profile in profiles:
        status_emoji = {
            "active": "✅",
            "creating": "⏳",
            "failed": "❌",
            "deleted": "🗑️"
        }.get(profile.status.value, "❓")
        
        created = profile.created_at.strftime("%Y-%m-%d %H:%M")
        
        lines.append(
            f"{status_emoji} <b>{profile.title}</b>\n"
            f"  ID: <code>{profile.profile_id}</code>\n"
            f"  Created: {created}"
        )
    
    await update.message.reply_html("\n\n".join(lines))


def register_handlers(application: Application):
    """Register profile command handlers."""
    
    # Profile creation conversation
    conv_handler = ConversationHandler(
        entry_points=[
            CommandHandler("create", cmd_create),
            CommandHandler("create_noproxy", cmd_create_noproxy),
        ],
        states={
            LOCATION_INPUT: [
                MessageHandler(
                    filters.TEXT & ~filters.COMMAND,
                    location_received
                )
            ],
        },
        fallbacks=[CommandHandler("cancel", cancel_creation)],
        allow_reentry=True,
    )
    
    application.add_handler(conv_handler)
    application.add_handler(CommandHandler("myprofiles", cmd_myprofiles))
