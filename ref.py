import os
import sqlite3
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
import logging
from datetime import datetime

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Load configuration from environment
BOT_USERNAME = os.getenv('BOT_USERNAME', 'YourBotUsername')
POINTS_PER_REFERRAL = int(os.getenv('POINTS_PER_REFERRAL', '5'))
DATABASE_PATH = os.getenv('DATABASE_PATH', 'referral_system.db')

REFERRAL_MESSAGE = os.getenv('REFERRAL_MESSAGE', """
👥 *Referral Program*

Earn *{points} UNK Points* for each friend you refer!

📊 *Your Stats:*
• Referral Code: `{referral_code}`
• Total Referrals: *{total_referrals}*
• UNK Points Earned: *{total_points}* 🌟

🔗 *Your Referral Link:*
`{referral_link}`

Share this link with your friends to earn points!
""")

# Database initialization
def init_database():
    """Initialize SQLite database for referral system"""
    conn = sqlite3.connect(DATABASE_PATH)
    cursor = conn.cursor()

    # Create users table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            first_name TEXT,
            referral_code TEXT UNIQUE,
            referred_by INTEGER,
            total_referrals INTEGER DEFAULT 0,
            unk_points INTEGER DEFAULT 0,
            is_verified INTEGER DEFAULT 0,
            joined_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            verified_date TIMESTAMP,
            FOREIGN KEY (referred_by) REFERENCES users(user_id)
        )
    """)

    # Create referrals table for tracking
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS referrals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            referrer_id INTEGER,
            referred_id INTEGER,
            points_earned INTEGER,
            is_verified INTEGER DEFAULT 0,
            referral_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            verified_date TIMESTAMP,
            FOREIGN KEY (referrer_id) REFERENCES users(user_id),
            FOREIGN KEY (referred_id) REFERENCES users(user_id),
            UNIQUE(referrer_id, referred_id)
        )
    """)

    # Create index for faster queries
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_referral_code ON users(referral_code)
    """)

    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_referred_by ON users(referred_by)
    """)

    conn.commit()
    conn.close()
    logger.info("✅ Database initialized successfully")

def generate_referral_code(user_id: int) -> str:
    """Generate unique referral code for user"""
    return f"UNK{user_id}"

def get_user_data(user_id: int) -> dict:
    """Get user data from database"""
    conn = sqlite3.connect(DATABASE_PATH)
    cursor = conn.cursor()

    cursor.execute("""
        SELECT user_id, username, first_name, referral_code, referred_by, 
               total_referrals, unk_points, is_verified, joined_date, verified_date
        FROM users WHERE user_id = ?
    """, (user_id,))

    row = cursor.fetchone()
    conn.close()

    if row:
        return {
            'user_id': row[0],
            'username': row[1],
            'first_name': row[2],
            'referral_code': row[3],
            'referred_by': row[4],
            'total_referrals': row[5],
            'unk_points': row[6],
            'is_verified': row[7],
            'joined_date': row[8],
            'verified_date': row[9]
        }
    return None

def create_user(user_id: int, username: str, first_name: str, referred_by: int = None) -> str:
    """Create new user in database"""
    conn = sqlite3.connect(DATABASE_PATH)
    cursor = conn.cursor()

    referral_code = generate_referral_code(user_id)

    try:
        cursor.execute("""
            INSERT INTO users (user_id, username, first_name, referral_code, referred_by)
            VALUES (?, ?, ?, ?, ?)
        """, (user_id, username, first_name, referral_code, referred_by))

        conn.commit()
        logger.info(f"✅ Created new user: {user_id} ({username}) with referrer: {referred_by}")

        # Create referral record (pending verification)
        if referred_by:
            add_pending_referral(referred_by, user_id)

        conn.close()
        return referral_code

    except sqlite3.IntegrityError:
        conn.close()
        logger.warning(f"User {user_id} already exists")
        existing = get_user_data(user_id)
        return existing['referral_code'] if existing else None

def add_pending_referral(referrer_id: int, referred_id: int):
    """Add referral record (pending verification)"""
    conn = sqlite3.connect(DATABASE_PATH)
    cursor = conn.cursor()

    try:
        cursor.execute("""
            INSERT INTO referrals (referrer_id, referred_id, points_earned, is_verified)
            VALUES (?, ?, ?, 0)
        """, (referrer_id, referred_id, POINTS_PER_REFERRAL))

        conn.commit()
        logger.info(f"📝 Pending referral added: {referrer_id} -> {referred_id} (awaiting verification)")

    except sqlite3.IntegrityError:
        logger.warning(f"Referral record already exists: {referrer_id} -> {referred_id}")
        conn.rollback()
    except Exception as e:
        logger.error(f"Error adding pending referral: {e}")
        conn.rollback()
    finally:
        conn.close()

def verify_user_and_process_referral(user_id: int):
    """Verify user and award points to referrer if applicable"""
    conn = sqlite3.connect(DATABASE_PATH)
    cursor = conn.cursor()

    try:
        # Mark user as verified
        cursor.execute("""
            UPDATE users 
            SET is_verified = 1, verified_date = ?
            WHERE user_id = ?
        """, (datetime.now().isoformat(), user_id))

        # Get user's referrer
        cursor.execute("""
            SELECT referred_by FROM users WHERE user_id = ?
        """, (user_id,))
        
        result = cursor.fetchone()
        referrer_id = result[0] if result and result[0] else None

        if referrer_id:
            # Update referral record to verified
            cursor.execute("""
                UPDATE referrals
                SET is_verified = 1, verified_date = ?
                WHERE referrer_id = ? AND referred_id = ? AND is_verified = 0
            """, (datetime.now().isoformat(), referrer_id, user_id))

            # Award points to referrer
            cursor.execute("""
                UPDATE users 
                SET total_referrals = total_referrals + 1,
                    unk_points = unk_points + ?
                WHERE user_id = ?
            """, (POINTS_PER_REFERRAL, referrer_id))

            conn.commit()
            logger.info(f"🎉 Referral verified: {referrer_id} earned {POINTS_PER_REFERRAL} points for referring {user_id}")
            
            conn.close()
            return referrer_id

        conn.commit()
        conn.close()
        logger.info(f"✅ User {user_id} verified (no referrer)")
        return None

    except Exception as e:
        logger.error(f"Error verifying user and processing referral: {e}")
        conn.rollback()
        conn.close()
        return None

def get_user_by_referral_code(referral_code: str) -> dict:
    """Get user by referral code"""
    conn = sqlite3.connect(DATABASE_PATH)
    cursor = conn.cursor()

    cursor.execute("""
        SELECT user_id, username, first_name, is_verified
        FROM users WHERE referral_code = ?
    """, (referral_code,))

    row = cursor.fetchone()
    conn.close()

    if row:
        return {
            'user_id': row[0],
            'username': row[1],
            'first_name': row[2],
            'is_verified': row[3]
        }
    return None

async def handle_refer_flow(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Handle referral flow
    Display user's referral stats and link
    """
    query = update.callback_query
    user = query.from_user

    # Get or create user data
    user_data = get_user_data(user.id)

    if not user_data:
        # Create new user if doesn't exist
        referral_code = create_user(user.id, user.username, user.first_name)
        user_data = get_user_data(user.id)

    # Generate referral link
    referral_link = f"https://t.me/{BOT_USERNAME}?start={user_data['referral_code']}"

    # Format message
    message_text = REFERRAL_MESSAGE.format(
        points=POINTS_PER_REFERRAL,
        referral_code=user_data['referral_code'],
        total_referrals=user_data['total_referrals'],
        total_points=user_data['unk_points'],
        referral_link=referral_link
    )

    # Create inline keyboard
    keyboard = [
        [InlineKeyboardButton("📊 View Referrals", callback_data="view_referrals")],
        [InlineKeyboardButton("🏠 Back to Dashboard", callback_data="back_to_dashboard")]
    ]

    reply_markup = InlineKeyboardMarkup(keyboard)

    await query.edit_message_text(
        message_text,
        reply_markup=reply_markup,
        parse_mode="Markdown"
    )

    logger.info(f"Referral info shown to user {user.id} ({user.username or user.first_name})")

async def view_referrals(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """View detailed referral list"""
    query = update.callback_query
    await query.answer()

    user_id = query.from_user.id

    conn = sqlite3.connect(DATABASE_PATH)
    cursor = conn.cursor()

    # Get referral list with verification status
    cursor.execute("""
        SELECT u.username, u.first_name, r.points_earned, r.is_verified, r.referral_date
        FROM referrals r
        JOIN users u ON r.referred_id = u.user_id
        WHERE r.referrer_id = ?
        ORDER BY r.referral_date DESC
        LIMIT 10
    """, (user_id,))

    referrals = cursor.fetchall()
    conn.close()

    if not referrals:
        message = "📊 *Your Referrals*\n\nYou haven't referred anyone yet. Share your link to start earning!"
    else:
        message = "📊 *Your Recent Referrals*\n\n"
        for idx, (username, first_name, points, verified, date) in enumerate(referrals, 1):
            name = f"@{username}" if username else first_name
            status = "✅" if verified else "⏳"
            message += f"{idx}. {name} {status} - {points} points\n"
        
        message += "\n✅ = Verified | ⏳ = Pending verification"

    keyboard = [
        [InlineKeyboardButton("🔙 Back", callback_data="trigger_refer")],
        [InlineKeyboardButton("🏠 Dashboard", callback_data="back_to_dashboard")]
    ]

    reply_markup = InlineKeyboardMarkup(keyboard)

    await query.edit_message_text(
        message,
        reply_markup=reply_markup,
        parse_mode="Markdown"
    )

def process_referral_from_start(user_id: int, username: str, first_name: str, referral_code: str) -> dict:
    """
    Process referral when user starts bot with referral code
    Returns dict with status and details
    """
    logger.info(f"🔍 Processing referral: user={user_id}, code={referral_code}")

    # Check if user already exists
    existing_user = get_user_data(user_id)
    if existing_user:
        logger.info(f"User {user_id} already exists, skipping referral")
        return {
            'success': False, 
            'reason': 'existing_user',
            'message': 'You are already registered!'
        }

    # Get referrer by code
    referrer = get_user_by_referral_code(referral_code)

    if not referrer:
        logger.warning(f"Invalid referral code: {referral_code}")
        return {
            'success': False,
            'reason': 'invalid_code', 
            'message': 'Invalid referral code!'
        }

    # Can't refer yourself
    if referrer['user_id'] == user_id:
        logger.warning(f"User {user_id} tried to refer themselves")
        return {
            'success': False,
            'reason': 'self_referral',
            'message': 'You cannot refer yourself!'
        }

    # Create new user with referrer
    create_user(user_id, username, first_name, referred_by=referrer['user_id'])

    logger.info(f"🎉 SUCCESS: User {user_id} joined via referral code {referral_code} from user {referrer['user_id']}")

    return {
        'success': True,
        'referrer': referrer,
        'points_earned': POINTS_PER_REFERRAL,
        'message': f"Welcome! You were referred by {referrer['first_name']}. They will earn {POINTS_PER_REFERRAL} points once you complete verification!"
    }

async def send_referral_notification(context: ContextTypes.DEFAULT_TYPE, referrer_id: int, referred_user: dict):
    """Send notification to referrer about successful referral"""
    try:
        referrer_data = get_user_data(referrer_id)
        if referrer_data:
            message = f"🎉 *Referral Success!*\n\n"
            message += f"Your friend {referred_user['first_name']} joined and completed verification!\n\n"
            message += f"💰 You earned *{POINTS_PER_REFERRAL} UNK Points*\n"
            message += f"📊 Total Points: *{referrer_data['unk_points']}*\n"
            message += f"👥 Total Referrals: *{referrer_data['total_referrals']}*"

            await context.bot.send_message(
                chat_id=referrer_id,
                text=message,
                parse_mode="Markdown"
            )
            logger.info(f"📤 Sent referral notification to user {referrer_id}")
    except Exception as e:
        logger.error(f"Failed to send referral notification: {e}")

def setup_referral_handlers(application):
    """
    Setup handlers for referral system
    Call this function from your main bot file
    """
    from telegram.ext import CallbackQueryHandler

    application.add_handler(CallbackQueryHandler(view_referrals, pattern="^view_referrals$"))
    application.add_handler(CallbackQueryHandler(handle_refer_flow, pattern="^trigger_refer$"))

    logger.info("✅ Referral handlers setup complete")

# Initialize database when module is imported
init_database()