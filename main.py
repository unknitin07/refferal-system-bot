#!/usr/bin/env python3
"""
Main Bot File
Integrates all modules: verification, dashboard, referral system, and point redemption
"""

import os
import logging
from telegram.ext import Application, CommandHandler
from telegram import Update
from telegram.ext import ContextTypes

# Configure logging
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# Load environment configuration
BOT_TOKEN = os.getenv('BOT_TOKEN')
if not BOT_TOKEN:
    raise ValueError("BOT_TOKEN environment variable is required")

# Load optional configurations
BOT_USERNAME = os.getenv('BOT_USERNAME', 'YourBotUsername')
WEBHOOK_URL = os.getenv('WEBHOOK_URL', None)
PORT = int(os.getenv('PORT', 8443))

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /help command"""
    help_text = """
🤖 *Bot Commands*

/start - Start the bot
/help - Show this help message
/dashboard - View your dashboard (after verification)

*Features:*
• 👥 Referral System - Earn points by inviting friends
• 🎁 Point Redemption - Redeem your earned points
• ✅ Verification System - Join channel to unlock features

Need help? Contact support!
"""
    await update.message.reply_text(help_text, parse_mode="Markdown")

async def dashboard_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /dashboard command - requires verification"""
    from ref import get_user_data
    
    user_data = get_user_data(update.effective_user.id)
    
    # Check if user exists and is verified
    if not user_data or not user_data['is_verified']:
        await update.message.reply_text(
            "⚠️ Please complete verification first by using /start command.",
            parse_mode="Markdown"
        )
        return
    
    from dashboard import show_dashboard
    await show_dashboard(update, context)

async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Log errors caused by Updates."""
    logger.error(f"Exception while handling an update: {context.error}", exc_info=context.error)

    # Try to send error message to user if possible
    if isinstance(update, Update) and update.effective_message:
        try:
            await update.effective_message.reply_text(
                "⚠️ An error occurred. Please try again later or contact support."
            )
        except Exception as e:
            logger.error(f"Failed to send error message to user: {e}")

def setup_handlers(application: Application) -> None:
    """Setup all handlers for the bot"""
    logger.info("Setting up bot handlers...")

    try:
        # IMPORTANT: Setup verification handlers FIRST
        # This includes the /start command handler
        import verification
        verification.setup_verification_handlers(application)
        logger.info("✅ Verification handlers loaded (includes /start)")

        # Add other command handlers
        application.add_handler(CommandHandler("help", help_command))
        application.add_handler(CommandHandler("dashboard", dashboard_command))
        logger.info("✅ Additional command handlers loaded")

        # Import and setup dashboard handlers
        import dashboard
        dashboard.setup_dashboard_handlers(application)
        logger.info("✅ Dashboard handlers loaded")

        # Import and setup referral handlers
        import ref
        ref.setup_referral_handlers(application)
        logger.info("✅ Referral handlers loaded")

        # Import and setup point redemption handlers
        try:
            import rep
            rep.setup_redemption_handlers(application)
            logger.info("✅ Point redemption handlers loaded")
        except (ImportError, AttributeError) as e:
            logger.warning(f"Point redemption handlers not loaded: {e}")

        from rep import setup_redemption_handlers
        setup_redemption_handlers(application)


        # Optional: Setup GOD NITIN handlers (if you want /godnitin command)
        try:
            import nit
            nit.setup_god_nitin_handlers(application)
            logger.info("✅ GOD NITIN handlers loaded")
        except (ImportError, AttributeError):
            logger.warning("GOD NITIN handlers not loaded - module not found or function missing")

    except ImportError as e:
        logger.error(f"Failed to import handler module: {e}")
        raise
    except Exception as e:
        logger.error(f"Error setting up handlers: {e}")
        raise

async def post_init(application: Application) -> None:
    """Post initialization tasks"""
    logger.info("Bot initialization started...")
    
    # Initialize databases
    try:
        # Initialize referral database (includes users table)
        import ref
        ref.init_database()
        logger.info("✅ Referral database initialized")
        
        # Initialize verification database (verification_requests table)
        import verification
        verification.init_verification_db()
        logger.info("✅ Verification database initialized")
        
    except Exception as e:
        logger.error(f"Database initialization failed: {e}")
        raise
    
    logger.info("✅ Bot initialization completed")
    logger.info(f"Bot username: @{BOT_USERNAME}")

def main():
    """Start the bot"""
    logger.info("🚀 Starting Telegram Bot...")

    # Create application
    application = (
        Application.builder()
        .token(BOT_TOKEN)
        .post_init(post_init)
        .build()
    )

    # Setup all handlers
    setup_handlers(application)

    # Add error handler
    application.add_error_handler(error_handler)

    # Start the bot
    if WEBHOOK_URL:
        # Use webhook (for production)
        logger.info(f"Starting webhook on {WEBHOOK_URL}")
        application.run_webhook(
            listen="0.0.0.0",
            port=PORT,
            url_path=BOT_TOKEN,
            webhook_url=f"{WEBHOOK_URL}/{BOT_TOKEN}"
        )
    else:
        # Use polling (for development)
        logger.info("Starting bot with polling...")
        application.run_polling(
            allowed_updates=Update.ALL_TYPES,
            drop_pending_updates=True
        )

if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        logger.info("Bot stopped by user")
    except Exception as e:
        logger.error(f"Fatal error: {e}")
        raise