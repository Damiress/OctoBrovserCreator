from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ConversationHandler,
    filters
)
from telegram import Update

from src.config.settings import settings
from src.config.logging import get_logger
from src.interfaces.bot.handlers import agent_commands, profile_commands

logger = get_logger(__name__)


async def create_bot_application() -> Application:
    """Create and configure Telegram bot application."""
    
    application = (
        Application.builder()
        .token(settings.telegram_bot_token.get_secret_value())
        .build()
    )
    
    # Register handlers
    agent_commands.register_handlers(application)
    profile_commands.register_handlers(application)
    
    logger.info("telegram_bot_configured")
    
    return application
