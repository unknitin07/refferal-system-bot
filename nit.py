import os
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
import logging

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Load support contact from environment
SUPPORT_USERNAME = os.getenv('GOD_NITIN_SUPPORT', '@teamunkleader')
SUPPORT_MESSAGE = os.getenv('GOD_NITIN_MESSAGE', """
⚡ *GOD NITIN Support*

For assistance with GOD NITIN, please contact our support team:

👤 Contact: {support_username}

Our team will assist you with:
✅ Account setup
✅ Technical issues
✅ General queries
✅ Feature requests

Click the button below to contact support directly.
""")


async def handle_god_nitin_flow(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Handle GOD NITIN flow
    Display support contact information
    """
    query = update.callback_query
    user = query.from_user
    
    # Format the support message with username
    message_text = SUPPORT_MESSAGE.format(support_username=SUPPORT_USERNAME)
    
    # Create inline keyboard with support contact button and back to dashboard
    keyboard = [
        [InlineKeyboardButton(
            f"💬 Contact {SUPPORT_USERNAME}", 
            url=f"https://t.me/{SUPPORT_USERNAME.replace('@', '')}"
        )],
        [InlineKeyboardButton("🏠 Back to Dashboard", callback_data="back_to_dashboard")]
    ]
    
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await query.edit_message_text(
        message_text,
        reply_markup=reply_markup,
        parse_mode="Markdown"
    )
    
    logger.info(f"GOD NITIN support shown to user {user.id} ({user.username or user.first_name})")


# Optional: Direct command to access GOD NITIN support
async def god_nitin_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Handle /godnitin command - direct access to GOD NITIN support
    """
    user = update.effective_user
    
    # Format the support message with username
    message_text = SUPPORT_MESSAGE.format(support_username=SUPPORT_USERNAME)
    
    # Create inline keyboard with support contact button and back to dashboard
    keyboard = [
        [InlineKeyboardButton(
            f"💬 Contact {SUPPORT_USERNAME}", 
            url=f"https://t.me/{SUPPORT_USERNAME.replace('@', '')}"
        )],
        [InlineKeyboardButton("🏠 Back to Dashboard", callback_data="back_to_dashboard")]
    ]
    
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await update.message.reply_text(
        message_text,
        reply_markup=reply_markup,
        parse_mode="Markdown"
    )
    
    logger.info(f"GOD NITIN support accessed via command by user {user.id} ({user.username or user.first_name})")


def setup_god_nitin_handlers(application):
    """
    Setup handlers for GOD NITIN module
    Call this function from your main bot file if you want direct command access
    """
    from telegram.ext import CommandHandler
    
    application.add_handler(CommandHandler("godnitin", god_nitin_command))
    
    logger.info("✅ GOD NITIN handlers setup complete")