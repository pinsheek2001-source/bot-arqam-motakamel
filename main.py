
import os
import sqlite3
import logging
from datetime import datetime, timezone

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_ID = int(os.getenv("ADMIN_ID", "0") or "0")
DB_PATH = os.getenv("DB_PATH", "bot.db")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
)
log = logging.getLogger(__name__)


def db():
    return sqlite3.connect(DB_PATH)


def init_db():
    with db() as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                full_name TEXT,
                created_at TEXT NOT NULL
            )
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS requests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                service TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                created_at TEXT NOT NULL
            )
        """)


def home_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📋 عرض الخدمات", callback_data="services")],
        [InlineKeyboardButton("📝 طلب حجز رقم أعمال", callback_data="request")],
        [InlineKeyboardButton("👤 حسابي", callback_data="account")],
        [InlineKeyboardButton("☎️ التواصل مع الإدارة", callback_data="contact")],
    ])


def services_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(
            "📞 رقم أعمال للمكالمات",
            callback_data="choose:business_calls"
        )],
        [InlineKeyboardButton(
            "💬 رقم أعمال للمراسلات المصرح بها",
            callback_data="choose:business_messages"
        )],
        [InlineKeyboardButton("⬅️ الرئيسية", callback_data="home")],
    ])


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    now = datetime.now(timezone.utc).isoformat()

    with db() as con:
        con.execute("""
            INSERT OR IGNORE INTO users
            (user_id, username, full_name, created_at)
            VALUES (?, ?, ?, ?)
        """, (user.id, user.username or "", user.full_name, now))

    await update.message.reply_text(
        "أهلاً بك في بوت ارقام متكامل 📱\n\n"
        "يمكنك استعراض خدمات أرقام الأعمال وإرسال طلب حجز.\n"
        "الخدمات مخصصة للاستخدام التجاري والقانوني.",
        reply_markup=home_keyboard()
    )


async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "/start - القائمة الرئيسية\n"
        "/help - المساعدة\n"
        "/requests - طلبات الإدارة"
    )


async def show_account(query):
    with db() as con:
        row = con.execute(
            "SELECT username, full_name FROM users WHERE user_id=?",
            (query.from_user.id,)
        ).fetchone()

        count = con.execute(
            "SELECT COUNT(*) FROM requests WHERE user_id=?",
            (query.from_user.id,)
        ).fetchone()[0]

    if row:
        username, full_name = row
        text = (
            "👤 حسابك\n\n"
            f"الاسم: {full_name}\n"
            f"المعرف: @{username or 'غير محدد'}\n"
            f"رقم المستخدم: {query.from_user.id}\n"
            f"عدد الطلبات: {count}"
        )
    else:
        text = "أرسل /start أولاً."

    await query.edit_message_text(
        text,
        reply_markup=home_keyboard()
    )


async def handle_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data

    if data == "home":
        await query.edit_message_text(
            "القائمة الرئيسية:",
            reply_markup=home_keyboard()
        )

    elif data == "services":
        await query.edit_message_text(
            "اختر نوع خدمة أرقام الأعمال:",
            reply_markup=services_keyboard()
        )

    elif data == "request":
        await query.edit_message_text(
            "اختر نوع الرقم الذي تريد طلب حجزه:",
            reply_markup=services_keyboard()
        )

    elif data == "account":
        await show_account(query)

    elif data == "contact":
        await query.edit_message_text(
            "اكتب رسالتك هنا وسيتم إرسالها إلى الإدارة.",
            reply_markup=home_keyboard()
        )

    elif data.startswith("choose:"):
        key = data.split(":", 1)[1]

        services = {
            "business_calls": "رقم أعمال للمكالمات",
            "business_messages": "رقم أعمال للمراسلات المصرح بها",
        }

        service = services.get(key)
        if not service:
            await query.edit_message_text("الخيار غير معروف.")
            return

        with db() as con:
            cur = con.execute("""
                INSERT INTO requests
                (user_id, service, status, created_at)
                VALUES (?, ?, 'pending', ?)
            """, (
                query.from_user.id,
                service,
                datetime.now(timezone.utc).isoformat()
            ))
            request_id = cur.lastrowid

        await query.edit_message_text(
            f"✅ تم تسجيل طلبك رقم #{request_id}\n"
            "الحالة: قيد مراجعة الإدارة.",
            reply_markup=home_keyboard()
        )

        if ADMIN_ID:
            await context.bot.send_message(
                ADMIN_ID,
                f"📥 طلب جديد #{request_id}\n"
                f"المستخدم: {query.from_user.id}\n"
                f"الخدمة: {service}\n"
                "استخدم /requests للمراجعة."
            )


async def requests_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not ADMIN_ID or update.effective_user.id != ADMIN_ID:
        await update.message.reply_text("هذا الأمر للإدارة فقط.")
        return

    with db() as con:
        rows = con.execute("""
            SELECT id, user_id, service
            FROM requests
            WHERE status='pending'
            ORDER BY id DESC
            LIMIT 20
        """).fetchall()

    if not rows:
        await update.message.reply_text("لا توجد طلبات معلقة.")
        return

    for request_id, user_id, service in rows:
        keyboard = InlineKeyboardMarkup([[
            InlineKeyboardButton(
                "✅ قبول",
                callback_data=f"admin:approve:{request_id}"
            ),
            InlineKeyboardButton(
                "❌ رفض",
                callback_data=f"admin:reject:{request_id}"
            )
        ]])

        await update.message.reply_text(
            f"طلب #{request_id}\n"
            f"المستخدم: {user_id}\n"
            f"الخدمة: {service}",
            reply_markup=keyboard
        )


async def admin_decision(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    if not ADMIN_ID or query.from_user.id != ADMIN_ID:
        await query.edit_message_text("غير مصرح لك.")
        return

    _, decision, raw_id = query.data.split(":")
    request_id = int(raw_id)
    status = "approved" if decision == "approve" else "rejected"

    with db() as con:
        row = con.execute(
            "SELECT user_id FROM requests WHERE id=? AND status='pending'",
            (request_id,)
        ).fetchone()

        if not row:
            await query.edit_message_text(
                "الطلب غير موجود أو تمت معالجته."
            )
            return

        con.execute(
            "UPDATE requests SET status=? WHERE id=?",
            (status, request_id)
        )

    user_id = row[0]

    await query.edit_message_text(
        f"تم تحديث الطلب #{request_id}: {status}"
    )

    try:
        await context.bot.send_message(
            user_id,
            f"تم تحديث حالة طلبك #{request_id}: {status}"
        )
    except Exception:
        log.exception("تعذر إرسال إشعار للمستخدم")


async def text_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not ADMIN_ID:
        await update.message.reply_text(
            "التواصل مع الإدارة غير مُعدّ بعد."
        )
        return

    try:
        await context.bot.send_message(
            ADMIN_ID,
            f"✉️ رسالة من {update.effective_user.full_name}\n"
            f"ID: {update.effective_user.id}\n\n"
            f"{update.message.text}"
        )
        await update.message.reply_text("تم إرسال رسالتك للإدارة.")
    except Exception:
        log.exception("فشل تحويل الرسالة")
        await update.message.reply_text("تعذر إرسال الرسالة حالياً.")


def main():
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN غير مضبوط في إعدادات البيئة.")

    init_db()

    app = Application.builder().token(BOT_TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(CommandHandler("requests", requests_cmd))

    app.add_handler(
        CallbackQueryHandler(admin_decision, pattern=r"^admin:")
    )
    app.add_handler(CallbackQueryHandler(handle_button))
    app.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND, text_message)
    )

    log.info("Bot started")
    app.run_polling()


if __name__ == "__main__":
    main()
