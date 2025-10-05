import os
import time
import sqlite3
import logging

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    ContextTypes,
    CallbackQueryHandler,
    CommandHandler,
    ChatJoinRequestHandler,
)
from telegram.error import TelegramError, BadRequest
import dashboard

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Database path (shared with referral system)
DB_PATH = os.getenv("DATABASE_PATH", "referral_system.db")

def init_verification_db():
    """Initialize the SQLite table for join requests."""
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS verification_requests (
            user_id    INTEGER,
            channel_id INTEGER,
            timestamp  INTEGER,
            PRIMARY KEY(user_id, channel_id)
        )
    """)
    conn.commit()
    conn.close()
    logger.info("✅ verification_requests table initialized")

# Load channel configuration from environment variables
def load_channels_from_env():
    """
    Load channel configuration from environment variables
    Expected format:
    CHANNELS=channel_id:channel_name:invite_link,channel_id:channel_name:invite_link
    Example: CHANNELS=-1001234567890:Main Channel:https://t.me/+ABC123,-1001234567891:News:https://t.me/+XYZ789
    """
    channels_str = os.getenv('CHANNELS', '')
    if not channels_str:
        logger.warning("No CHANNELS found in environment variables")
        return []

    channels = []
    for channel_data in channels_str.split(','):
        try:
            parts = channel_data.strip().split(':', 2)  # Split max 2 times to preserve colons in URL
            if len(parts) >= 3:
                channel_id = int(parts[0].strip())
                name = parts[1].strip()
                invite_link = parts[2].strip()
                channels.append({
                    "id": channel_id,
                    "name": name,
                    "invite_link": invite_link
                })
                logger.info(f"✅ Channel loaded: {name} (ID: {channel_id})")
        except (ValueError, IndexError) as e:
            logger.error(f"Error parsing channel data '{channel_data}': {e}")
            continue

    return channels

# Load channels from environment
CHANNELS = load_channels_from_env()

# Welcome message
WELCOME_MESSAGE = os.getenv('WELCOME_MESSAGE', """
🎉 Welcome to our bot!

To access all features, please join our private channels:
""")

async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /start command - Show channels and verify button, process referrals"""
    user = update.effective_user

    if not CHANNELS:
        await update.message.reply_text(
            "⚠️ Bot configuration error. Please contact the administrator."
        )
        logger.error("No channels configured. Check CHANNELS environment variable.")
        return

    # Import referral functions
    from ref import process_referral_from_start, get_user_data, create_user

    # Check if user came via referral link
    referral_code = None
    referral_result = None
    
    if context.args and len(context.args) > 0:
        referral_code = context.args[0]
        logger.info(f"🔗 User {user.id} started with referral code: {referral_code}")
        
        # Process the referral
        referral_result = process_referral_from_start(
            user.id,
            user.username,
            user.first_name,
            referral_code
        )
        
        if referral_result['success']:
            logger.info(f"✅ Referral processed successfully for user {user.id}")
        else:
            logger.warning(f"⚠️ Referral processing failed: {referral_result['reason']}")
    else:
        # No referral code, but check if user exists, if not create them
        user_data = get_user_data(user.id)
        if not user_data:
            logger.info(f"Creating new user without referral: {user.id}")
            create_user(user.id, user.username, user.first_name, referred_by=None)

    # Create inline keyboard with channel buttons
    keyboard = []

    # Add private channel buttons with invite links
    for channel in CHANNELS:
        keyboard.append([
            InlineKeyboardButton(
                f"🔒 Join {channel['name']}",
                url=channel['invite_link']
            )
        ])

    # Add verify button at the end
    keyboard.append([
        InlineKeyboardButton("✅ Verify Membership", callback_data="verify_membership")
    ])

    reply_markup = InlineKeyboardMarkup(keyboard)

    # Prepare welcome message with referral info if applicable
    welcome_text = WELCOME_MESSAGE
    
    if referral_result and referral_result['success']:
        welcome_text = f"🎉 {referral_result['message']}\n\n" + WELCOME_MESSAGE

    await update.message.reply_text(
        welcome_text,
        reply_markup=reply_markup
    )

    logger.info(f"User {user.id} ({user.username or user.first_name}) started the bot")

async def verify_membership(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Verify user membership in all required private channels"""
    query = update.callback_query
    await query.answer()

    user_id = query.from_user.id
    username = query.from_user.username or query.from_user.first_name

    if not CHANNELS:
        try:
            await query.edit_message_text(
                "⚠️ Bot configuration error. Please contact the administrator."
            )
        except BadRequest as e:
            if "message is not modified" not in str(e).lower():
                raise
        return

    # Check membership status
    verification_status = []
    all_verified = True

    logger.info(f"🔍 Starting verification for user {user_id}")

    for channel in CHANNELS:
        is_verified = await check_channel_access(
            context,
            user_id,
            channel['id'],
            channel['name']
        )

        verification_status.append({
            "channel": channel,
            "verified": is_verified
        })

        if not is_verified:
            all_verified = False

    # Generate response message with timestamp to ensure uniqueness
    current_time = int(time.time())

    if all_verified:
        response = f"✅ *Verification Successful!*\n\n"
        response += "You have access to all required private channels.\n"
        response += "You now have access to all bot features! 🎉\n\n"
        response += f"_Verified at: {current_time}_"

        try:
            await query.edit_message_text(
                response,
                parse_mode="Markdown"
            )
        except BadRequest as e:
            if "message is not modified" in str(e).lower():
                await query.message.reply_text(
                    response,
                    parse_mode="Markdown"
                )
            else:
                raise

        logger.info(f"✅ User {user_id} ({username}) verification SUCCESSFUL")

        # Clear database entries for this user after successful verification
        clear_user_requests_db(user_id)

        # ===== PROCESS REFERRAL WHEN USER IS VERIFIED =====
        from ref import verify_user_and_process_referral, send_referral_notification, get_user_data
        
        # Check if user is already verified
        user_data = get_user_data(user_id)
        
        if user_data and not user_data['is_verified']:
            logger.info(f"🎯 Processing verification for user {user_id}")
            
            # Verify user and award points to referrer
            referrer_id = verify_user_and_process_referral(user_id)
            
            if referrer_id:
                # Send notification to referrer
                referred_user = {
                    'user_id': user_id,
                    'username': username,
                    'first_name': query.from_user.first_name
                }
                await send_referral_notification(context, referrer_id, referred_user)
                logger.info(f"🎉 Referral completed: Referrer {referrer_id} was notified")
        else:
            logger.info(f"User {user_id} already verified or doesn't exist in referral system")
        # ===== END REFERRAL PROCESSING =====

        # After successful verification, show dashboard
        from dashboard import show_dashboard  # type: ignore
        await show_dashboard(update, context)

    else:
        # Create the failure message with channel buttons
        response = f"❌ *Verification Incomplete*\n\n"
        response += "Please complete access to the following channels:\n\n"

        # Create keyboard with all channel links AND verification status
        keyboard = []

        for status in verification_status:
            channel = status['channel']
            if not status['verified']:
                response += f"❌ {channel['name']} - Need Access\n"
                # Add button for channels that need access
                keyboard.append([
                    InlineKeyboardButton(
                        f"🔒 Join {channel['name']}", 
                        url=channel['invite_link']
                    )
                ])
            else:
                response += f"✅ {channel['name']} - Access Confirmed\n"

        response += "\n💡 *Steps to complete verification:*\n"
        response += "1. Click the channel buttons above to join\n"
        response += "2. Send join request to each private channel\n"  
        response += "3. Wait for approval (if required)\n"
        response += "4. Click 'Verify Again' button below\n"
        response += f"\n_Check time: {current_time}_"

        # Add verify button at the end
        keyboard.append([
            InlineKeyboardButton("🔄 Verify Again", callback_data="verify_membership")
        ])

        reply_markup = InlineKeyboardMarkup(keyboard)

        try:
            await query.edit_message_text(
                response,
                parse_mode="Markdown",
                reply_markup=reply_markup
            )
        except BadRequest as e:
            if "message is not modified" in str(e).lower():
                await query.message.reply_text(
                    response,
                    parse_mode="Markdown",
                    reply_markup=reply_markup
                )
            else:
                raise

        logger.info(f"❌ User {user_id} ({username}) verification incomplete.")

async def check_channel_access(context: ContextTypes.DEFAULT_TYPE, user_id: int, channel_id: int, channel_name: str) -> bool:
    """
    Check if user has access to a private channel
    IGNORES "left" status - only checks for active membership or stored join requests
    """
    # Method 1: Check if user is an active member
    try:
        member = await context.bot.get_chat_member(channel_id, user_id)

        # Only accept ACTIVE membership statuses (ignore "left" and "kicked")
        if member.status in ['member', 'administrator', 'creator']:
            logger.info(f"✅ User {user_id} is an ACTIVE MEMBER of {channel_name}")
            return True

        # Note: We ignore "left" and "kicked" statuses - don't reject based on them

    except TelegramError as e:
        # This is expected for private channels when checking membership
        logger.debug(f"⚠️ Could not check membership for user {user_id} in {channel_name}: {e}")

    # Method 2: Check database for stored join requests
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute(
        "SELECT 1 FROM verification_requests WHERE user_id=? AND channel_id=?",
        (user_id, channel_id)
    )
    has_request = bool(c.fetchone())
    conn.close()

    if has_request:
        logger.info(f"📝 User {user_id} has STORED join request for {channel_name}")
        return True

    logger.info(f"❌ User {user_id} has no access to {channel_name} (no active membership or stored request)")
    return False

async def handle_chat_join_request(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Monitor NEW join requests to private channels and store them in database
    This handler is called ONLY for requests that come AFTER bot is admin
    Store them for backup verification but DO NOT approve
    """
    chat_join_request = update.chat_join_request
    user_id = chat_join_request.from_user.id
    chat_id = chat_join_request.chat.id
    username = chat_join_request.from_user.username or chat_join_request.from_user.first_name
    chat_title = chat_join_request.chat.title or "Unknown"

    # Store the join request in database
    timestamp = int(time.time())
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute(
        "INSERT OR IGNORE INTO verification_requests(user_id, channel_id, timestamp) VALUES(?,?,?)",
        (user_id, chat_id, timestamp)
    )
    conn.commit()
    conn.close()

    logger.info(f"📝 Stored join request in DB: User {user_id} ({username}) -> Channel '{chat_title}' ({chat_id})")

    # Check if this channel is in our monitored list
    monitored_channel = next((ch for ch in CHANNELS if ch['id'] == chat_id), None)
    if monitored_channel:
        logger.info(f"✅ Join request is for monitored channel: {monitored_channel['name']}")
    else:
        logger.warning(f"⚠️ Join request for UNMONITORED channel: {chat_title} (ID: {chat_id})")

def setup_verification_handlers(application):
    """
    Setup all handlers for verification system
    Call this function from your main bot file
    """
    # Initialize database
    init_verification_db()

    # Command handlers
    application.add_handler(CommandHandler("start", start_command))

    # Callback query handler for verify button
    application.add_handler(CallbackQueryHandler(verify_membership, pattern="^verify_membership$"))

    # Chat join request handler
    application.add_handler(ChatJoinRequestHandler(handle_chat_join_request))

    logger.info("✅ Verification handlers setup complete")
    logger.info(f"📢 Monitoring {len(CHANNELS)} channel(s):")
    for ch in CHANNELS:
        logger.info(f"   - {ch['name']} (ID: {ch['id']})")

# Helper function to check if user is verified
def is_user_verified_in_db(user_id: int) -> bool:
    """
    Check if user has stored requests for all channels
    """
    required_channel_ids = {channel['id'] for channel in CHANNELS}

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute(
        "SELECT DISTINCT channel_id FROM verification_requests WHERE user_id=?",
        (user_id,)
    )
    user_requests = {row[0] for row in c.fetchall()}
    conn.close()

    # User is verified if they have join requests for all required channels
    return required_channel_ids.issubset(user_requests)

# Clear a user's requests after they're fully approved
def clear_user_requests_db(user_id: int):
    """Clear stored requests for a specific user"""
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("DELETE FROM verification_requests WHERE user_id=?", (user_id,))
    affected_rows = c.rowcount
    conn.commit()
    conn.close()

    if affected_rows > 0:
        logger.info(f"🗑️ Cleared {affected_rows} stored requests for user {user_id}")

# Get statistics
def get_verification_stats():
    """Get current verification statistics from database"""
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    # Count total users with requests
    c.execute("SELECT COUNT(DISTINCT user_id) FROM verification_requests")
    total_users = c.fetchone()[0]

    # Get all pending requests
    c.execute("SELECT user_id, channel_id FROM verification_requests ORDER BY user_id")
    all_requests = c.fetchall()

    conn.close()

    # Organize by user
    pending_requests = {}
    for user_id, channel_id in all_requests:
        if user_id not in pending_requests:
            pending_requests[user_id] = []
        pending_requests[user_id].append(channel_id)

    return {
        "total_users_with_requests": total_users,
        "total_channels_monitored": len(CHANNELS),
        "monitored_channels": [{"name": ch['name'], "id": ch['id']} for ch in CHANNELS],
        "pending_requests": pending_requests
    }

# Debug function to check configuration
def debug_configuration():
    """Print current configuration for debugging"""
    logger.info("🔧 VERIFICATION CONFIGURATION:")
    logger.info(f"Database path: {DB_PATH}")
    logger.info(f"Total channels configured: {len(CHANNELS)}")

    for i, ch in enumerate(CHANNELS, 1):
        logger.info(f"Channel {i}: {ch['name']} (ID: {ch['id']}) -> {ch['invite_link']}")

    # Check database stats
    try:
        stats = get_verification_stats()
        logger.info(f"Users with stored requests: {stats['total_users_with_requests']}")
        if stats['pending_requests']:
            logger.info("Current stored requests:")
            for uid, channels in stats['pending_requests'].items():
                logger.info(f"  User {uid}: channels {channels}")
    except Exception as e:
        logger.error(f"Error getting stats: {e}")

# Call debug on module load
debug_configuration()