import os
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes, CallbackQueryHandler, CommandHandler
import logging

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Load dashboard configuration from environment
DASHBOARD_TITLE = os.getenv('DASHBOARD_TITLE', '🎯 Main Dashboard')
DASHBOARD_MESSAGE = os.getenv('DASHBOARD_MESSAGE', """
Welcome to the dashboard!
Choose an option below to continue:
""")

# Button configurations
GOD_NITIN_TEXT = os.getenv('GOD_NITIN_BUTTON', '⚡ GOD NITIN')
NITIN_TEXT = os.getenv('NITIN_BUTTON', '🔥 NITIN')
REFER_TEXT = os.getenv('REFER_BUTTON', '👥 Refer')

async def show_dashboard(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Display the main dashboard after successful verification
    Shows three options: GOD NITIN, NITIN, and Refer
    """
    # Check if it's a callback query or command
    if update.callback_query:
        query = update.callback_query
        await query.answer()
        user = query.from_user
        edit_message = True
    else:
        user = update.effective_user
        edit_message = False

    # Create main dashboard keyboard
    keyboard = [
        [
            InlineKeyboardButton(GOD_NITIN_TEXT, callback_data="god_nitin_flow"),
            InlineKeyboardButton(NITIN_TEXT, callback_data="nitin_flow")
        ],
        [
            InlineKeyboardButton(REFER_TEXT, callback_data="trigger_refer")
        ]
    ]

    reply_markup = InlineKeyboardMarkup(keyboard)

    # Format message
    message_text = f"{DASHBOARD_TITLE}\n\n{DASHBOARD_MESSAGE}"

    if edit_message and update.callback_query:
        try:
            await update.callback_query.edit_message_text(
                message_text,
                reply_markup=reply_markup,
                parse_mode="Markdown"
            )
        except Exception as e:
            logger.error(f"Error editing dashboard message: {e}")
            # Fallback to sending new message
            await update.callback_query.message.reply_text(
                message_text,
                reply_markup=reply_markup,
                parse_mode="Markdown"
            )
    else:
        await update.effective_message.reply_text(
            message_text,
            reply_markup=reply_markup,
            parse_mode="Markdown"
        )

    logger.info(f"Dashboard shown to user {user.id} ({user.username or user.first_name})")

async def handle_back_to_dashboard(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle back to dashboard button"""
    await show_dashboard(update, context)

async def handle_god_nitin_flow(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle GOD NITIN button click - import and call the handler from nit.py"""
    try:
        from nit import handle_god_nitin_flow as god_nitin_handler
        await god_nitin_handler(update, context)
    except ImportError as e:
        logger.error(f"Failed to import god_nitin handler: {e}")
        await update.callback_query.answer("❌ GOD NITIN feature temporarily unavailable")
    except Exception as e:
        logger.error(f"Error in god_nitin flow: {e}")
        await update.callback_query.answer("❌ An error occurred")

async def handle_nitin_flow(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle NITIN button click - import and call the handler from rep.py"""
    try:
        from rep import handle_nitin_flow as nitin_handler
        await nitin_handler(update, context)
    except ImportError as e:
        logger.error(f"Failed to import nitin handler from rep.py: {e}")
        await update.callback_query.answer("❌ NITIN feature temporarily unavailable")
    except Exception as e:
        logger.error(f"Error in nitin flow: {e}")
        await update.callback_query.answer("❌ An error occurred")

def setup_dashboard_handlers(application):
    """Setup dashboard handlers"""
    # Command handlers
    application.add_handler(CommandHandler("dashboard", show_dashboard))

    # Callback query handlers
    application.add_handler(CallbackQueryHandler(handle_back_to_dashboard, pattern="^back_to_dashboard$"))
    application.add_handler(CallbackQueryHandler(handle_god_nitin_flow, pattern="^god_nitin_flow$"))
    application.add_handler(CallbackQueryHandler(handle_nitin_flow, pattern="^nitin_flow$"))

    logger.info("✅ Dashboard handlers setup complete")