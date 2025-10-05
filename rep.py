import os
import sqlite3
import asyncio
import re
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes, ConversationHandler, MessageHandler, filters, CallbackQueryHandler, CommandHandler
from telegram.error import TelegramError
import logging

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Conversation states
SELECTING_POINTS, WAITING_FOR_CHANNEL = range(2)

# Load configuration from environment
DATABASE_PATH = os.getenv('DATABASE_PATH', 'referral_system.db')
NITIN_MESSAGE = os.getenv('NITIN_MESSAGE', 'NITIN has been sent to the channel')

REDEMPTION_MESSAGE = os.getenv('REDEMPTION_MESSAGE', """
🔥 *NITIN - Point Redemption*

💰 *Your Balance:* {points} UNK Points

Select how many points you want to redeem or enter a custom amount:

📌 *Note:* Each point = 1 NITIN message sent to your channel
""")

# Store user conversation data temporarily
user_redemption_data = {}


def get_user_points(user_id: int) -> int:
    """Get user's current UNK points from database"""
    conn = sqlite3.connect(DATABASE_PATH)
    cursor = conn.cursor()
    
    cursor.execute("SELECT unk_points FROM users WHERE user_id = ?", (user_id,))
    result = cursor.fetchone()
    conn.close()
    
    return result[0] if result else 0


def deduct_points(user_id: int, points: int) -> bool:
    """Deduct points from user's balance"""
    conn = sqlite3.connect(DATABASE_PATH)
    cursor = conn.cursor()
    
    try:
        cursor.execute("""
            UPDATE users 
            SET unk_points = unk_points - ?
            WHERE user_id = ? AND unk_points >= ?
        """, (points, user_id, points))
        
        conn.commit()
        success = cursor.rowcount > 0
        conn.close()
        
        if success:
            logger.info(f"Deducted {points} points from user {user_id}")
        else:
            logger.warning(f"Failed to deduct points from user {user_id} - insufficient balance")
        
        return success
    
    except Exception as e:
        logger.error(f"Error deducting points: {e}")
        conn.rollback()
        conn.close()
        return False


def log_redemption(user_id: int, points_used: int, channel_link: str):
    """Log redemption to database"""
    conn = sqlite3.connect(DATABASE_PATH)
    cursor = conn.cursor()
    
    try:
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS redemptions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                points_used INTEGER,
                channel_link TEXT,
                redemption_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(user_id)
            )
        """)
        
        cursor.execute("""
            INSERT INTO redemptions (user_id, points_used, channel_link)
            VALUES (?, ?, ?)
        """, (user_id, points_used, channel_link))
        
        conn.commit()
        logger.info(f"Logged redemption: user {user_id}, {points_used} points")
    
    except Exception as e:
        logger.error(f"Error logging redemption: {e}")
    
    finally:
        conn.close()


def is_valid_channel_link(link: str) -> bool:
    """Validate if the provided link is a Telegram channel link"""
    patterns = [
        r'^https?://t\.me/[a-zA-Z0-9_]+$',  # Public channel
        r'^https?://t\.me/\+[a-zA-Z0-9_-]+$',  # Private channel invite
        r'^@[a-zA-Z0-9_]+$',  # Username format
        r'^https?://telegram\.me/[a-zA-Z0-9_]+$',  # Alternative domain
    ]
    
    for pattern in patterns:
        if re.match(pattern, link.strip()):
            return True
    
    return False


async def handle_nitin_flow(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Handle NITIN (Point Redemption) flow
    Show redemption options based on user's points
    """
    query = update.callback_query
    user = query.from_user
    
    # Get user's current points
    points = get_user_points(user.id)
    
    if points == 0:
        # User has no points
        message = """
🔥 *NITIN - Point Redemption*

❌ You don't have any UNK Points to redeem!

Earn points by referring friends to use NITIN.
"""
        keyboard = [
            [InlineKeyboardButton("👥 Get More Points (Refer)", callback_data="trigger_refer")],
            [InlineKeyboardButton("🏠 Back to Dashboard", callback_data="back_to_dashboard")]
        ]
        
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        await query.edit_message_text(
            message,
            reply_markup=reply_markup,
            parse_mode="Markdown"
        )
        return ConversationHandler.END
    
    # Format redemption message with user's balance
    message_text = REDEMPTION_MESSAGE.format(points=points)
    
    # Create redemption options based on available points
    keyboard = []
    
    if points >= 5:
        keyboard.append([InlineKeyboardButton("5️⃣ Redeem 5 Points", callback_data="redeem_5")])
    
    if points >= 10:
        keyboard.append([InlineKeyboardButton("🔟 Redeem 10 Points", callback_data="redeem_10")])
    
    if points >= 20:
        keyboard.append([InlineKeyboardButton("2️⃣0️⃣ Redeem 20 Points", callback_data="redeem_20")])
    
    keyboard.append([InlineKeyboardButton("💯 Redeem All Points", callback_data="redeem_all")])
    keyboard.append([InlineKeyboardButton("✍️ Enter Custom Amount", callback_data="redeem_custom")])
    keyboard.append([InlineKeyboardButton("🏠 Back to Dashboard", callback_data="back_to_dashboard")])
    
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await query.edit_message_text(
        message_text,
        reply_markup=reply_markup,
        parse_mode="Markdown"
    )
    
    logger.info(f"NITIN redemption shown to user {user.id} with {points} points")
    return SELECTING_POINTS


async def handle_point_selection(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle point selection from buttons"""
    query = update.callback_query
    await query.answer()
    
    user_id = query.from_user.id
    data = query.data
    
    current_points = get_user_points(user_id)
    
    if data == "redeem_5":
        points_to_redeem = 5
    elif data == "redeem_10":
        points_to_redeem = 10
    elif data == "redeem_20":
        points_to_redeem = 20
    elif data == "redeem_all":
        points_to_redeem = current_points
    elif data == "redeem_custom":
        # Ask user to enter custom amount
        await query.edit_message_text(
            f"✍️ *Enter Custom Amount*\n\nYour Balance: {current_points} UNK Points\n\nPlease enter the number of points you want to redeem:",
            parse_mode="Markdown"
        )
        return SELECTING_POINTS
    else:
        return ConversationHandler.END
    
    # Validate points
    if points_to_redeem > current_points:
        await query.edit_message_text(
            f"❌ Insufficient points!\n\nYou have {current_points} points but tried to redeem {points_to_redeem} points.",
            parse_mode="Markdown"
        )
        return ConversationHandler.END
    
    # Store redemption data
    user_redemption_data[user_id] = {'points': points_to_redeem}
    
    # Ask for channel link
    await query.edit_message_text(
        f"📢 *Channel Link Required*\n\nYou're redeeming: *{points_to_redeem} Points*\n\nPlease send your Telegram channel link:\n\nExamples:\n• `https://t.me/yourchannel`\n• `@yourchannel`\n• `https://t.me/+invitelink`",
        parse_mode="Markdown"
    )
    
    return WAITING_FOR_CHANNEL


async def handle_custom_points(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle custom point amount entered by user"""
    user_id = update.effective_user.id
    
    try:
        points_to_redeem = int(update.message.text.strip())
    except ValueError:
        await update.message.reply_text(
            "❌ Invalid input! Please enter a valid number.",
            parse_mode="Markdown"
        )
        return SELECTING_POINTS
    
    current_points = get_user_points(user_id)
    
    if points_to_redeem <= 0:
        await update.message.reply_text(
            "❌ Please enter a positive number!",
            parse_mode="Markdown"
        )
        return SELECTING_POINTS
    
    if points_to_redeem > current_points:
        await update.message.reply_text(
            f"❌ Insufficient points!\n\nYou have {current_points} points but tried to redeem {points_to_redeem} points.",
            parse_mode="Markdown"
        )
        return ConversationHandler.END
    
    # Store redemption data
    user_redemption_data[user_id] = {'points': points_to_redeem}
    
    # Ask for channel link
    await update.message.reply_text(
        f"📢 *Channel Link Required*\n\nYou're redeeming: *{points_to_redeem} Points*\n\nPlease send your Telegram channel link:\n\nExamples:\n• `https://t.me/yourchannel`\n• `@yourchannel`\n• `https://t.me/+invitelink`",
        parse_mode="Markdown"
    )
    
    return WAITING_FOR_CHANNEL


async def handle_channel_link(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle channel link submission and send NITIN messages"""
    user_id = update.effective_user.id
    channel_link = update.message.text.strip()
    
    # Validate channel link
    if not is_valid_channel_link(channel_link):
        await update.message.reply_text(
            "❌ *Invalid Channel Link!*\n\nPlease send a valid Telegram channel link.\n\nExamples:\n• `https://t.me/yourchannel`\n• `@yourchannel`\n• `https://t.me/+invitelink`",
            parse_mode="Markdown"
        )
        return WAITING_FOR_CHANNEL
    
    # Get redemption data
    if user_id not in user_redemption_data:
        await update.message.reply_text("❌ Session expired. Please start again.")
        return ConversationHandler.END
    
    points = user_redemption_data[user_id]['points']
    
    # Deduct points
    if not deduct_points(user_id, points):
        await update.message.reply_text(
            "❌ Failed to process redemption. Please try again.",
            parse_mode="Markdown"
        )
        del user_redemption_data[user_id]
        return ConversationHandler.END
    
    # Log redemption
    log_redemption(user_id, points, channel_link)
    
    # Send progress message
    progress_msg = await update.message.reply_text(
        f"⏳ Processing redemption...\n\nSending {points} NITIN messages to your channel..."
    )
    
    # Send NITIN messages one by one
    for i in range(1, points + 1):
        message = f"{NITIN_MESSAGE} {i}"
        await update.message.reply_text(message)
        await asyncio.sleep(0.5)  # Small delay between messages
    
    # Delete progress message
    try:
        await progress_msg.delete()
    except:
        pass
    
    # Get remaining points
    remaining_points = get_user_points(user_id)
    
    # Show completion message with options
    completion_message = f"""
✅ *Redemption Complete!*

{points} NITIN messages have been sent!

💰 *Remaining Balance:* {remaining_points} UNK Points
📢 *Channel:* {channel_link}
"""
    
    # Create keyboard based on remaining points
    keyboard = []
    
    if remaining_points > 0:
        keyboard.append([InlineKeyboardButton("🔥 Do More NITIN", callback_data="trigger_nitin")])
        keyboard.append([InlineKeyboardButton("👥 Do More Refer", callback_data="trigger_refer")])
    else:
        keyboard.append([InlineKeyboardButton("👥 Do More Refer (Earn Points)", callback_data="trigger_refer")])
    
    keyboard.append([InlineKeyboardButton("🏠 Back to Dashboard", callback_data="back_to_dashboard")])
    
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await update.message.reply_text(
        completion_message,
        reply_markup=reply_markup,
        parse_mode="Markdown"
    )
    
    # Clean up
    del user_redemption_data[user_id]
    
    logger.info(f"User {user_id} redeemed {points} points for channel {channel_link}")
    
    return ConversationHandler.END


async def cancel_redemption(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Cancel redemption process"""
    user_id = update.effective_user.id
    
    if user_id in user_redemption_data:
        del user_redemption_data[user_id]
    
    await update.message.reply_text(
        "❌ Redemption cancelled.",
        parse_mode="Markdown"
    )
    
    return ConversationHandler.END


def setup_redemption_handlers(application):
    """
    Setup handlers for point redemption system
    Call this function from your main bot file
    """
    from telegram.ext import ConversationHandler, MessageHandler, filters
    
    conv_handler = ConversationHandler(
        entry_points=[
            CallbackQueryHandler(handle_point_selection, pattern="^redeem_(5|10|20|all|custom)$")
        ],
        states={
            SELECTING_POINTS: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, handle_custom_points),
                CallbackQueryHandler(handle_point_selection, pattern="^redeem_(5|10|20|all|custom)$")
            ],
            WAITING_FOR_CHANNEL: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, handle_channel_link)
            ],
        },
        fallbacks=[
            CommandHandler("cancel", cancel_redemption),
            CallbackQueryHandler(lambda u, c: ConversationHandler.END, pattern="^back_to_dashboard$")
        ],
        per_user=True,
        per_chat=True
    )
    
    application.add_handler(conv_handler)
    
    logger.info("✅ Point redemption handlers setup complete")