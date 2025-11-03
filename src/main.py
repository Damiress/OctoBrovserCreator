import asyncio
import signal
from typing import Optional

import uvicorn
from telegram import Update
from telegram.ext import Application

from src.config.settings import settings
from src.config.logging import setup_logging, get_logger
from src.interfaces.api.app import create_app
from src.interfaces.bot.app import create_bot_application
from src.infrastructure.messaging.redis_bus import event_bus

logger = get_logger(__name__)


class ApplicationManager:
    """Manage all application components lifecycle."""
    
    def __init__(self):
        self.api_server: Optional[uvicorn.Server] = None
        self.bot_app: Optional[Application] = None
        self.shutdown_event = asyncio.Event()
    
    async def start_api_server(self):
        """Start FastAPI server."""
        app = create_app()
        
        config = uvicorn.Config(
            app,
            host=settings.api_host,
            port=settings.api_port,
            workers=1,  # Use 1 worker for async
            log_level=settings.log_level.lower(),
            access_log=True
        )
        
        self.api_server = uvicorn.Server(config)
        
        logger.info(
            "api_server_starting",
            host=settings.api_host,
            port=settings.api_port
        )
        
        await self.api_server.serve()
    
    async def start_telegram_bot(self):
        """Start Telegram bot."""
        self.bot_app = await create_bot_application()
        
        await self.bot_app.initialize()
        await self.bot_app.start()
        
        logger.info("telegram_bot_starting")
        
        await self.bot_app.updater.start_polling(
            allowed_updates=Update.ALL_TYPES,
            drop_pending_updates=True
        )
        
        # Wait for shutdown
        await self.shutdown_event.wait()
        
        # Cleanup
        await self.bot_app.updater.stop()
        await self.bot_app.stop()
        await self.bot_app.shutdown()
        
        logger.info("telegram_bot_stopped")
    
    async def start(self):
        """Start all components."""
        setup_logging()
        
        logger.info(
            "application_starting",
            environment=settings.environment,
            version="1.0.0"
        )
        
        # Connect event bus
        await event_bus.connect()
        
        # Start components
        tasks = [
            asyncio.create_task(self.start_api_server(), name="api"),
            asyncio.create_task(self.start_telegram_bot(), name="bot")
        ]
        
        # Wait for all tasks
        try:
            await asyncio.gather(*tasks)
        except asyncio.CancelledError:
            logger.info("application_cancelled")
        finally:
            await self.shutdown()
    
    async def shutdown(self):
        """Graceful shutdown."""
        logger.info("application_shutting_down")
        
        # Signal bot to stop
        self.shutdown_event.set()
        
        # Stop API server
        if self.api_server:
            self.api_server.should_exit = True
        
        # Disconnect event bus
        await event_bus.disconnect()
        
        logger.info("application_shutdown_complete")
    
    def handle_signal(self, sig):
        """Handle shutdown signals."""
        logger.info("shutdown_signal_received", signal=sig)
        asyncio.create_task(self.shutdown())


async def main():
    """Main entry point."""
    manager = ApplicationManager()
    
    # Setup signal handlers
    loop = asyncio.get_event_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(
            sig,
            lambda s=sig: manager.handle_signal(s)
        )
    
    try:
        await manager.start()
    except KeyboardInterrupt:
        logger.info("keyboard_interrupt")
    finally:
        await manager.shutdown()


if __name__ == "__main__":
    asyncio.run(main())