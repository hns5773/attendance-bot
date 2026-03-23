#!/usr/bin/env python3
"""
Telegram Attendance Bot - Stable Version with Webhook Support
- Check-in/Check-out with 上班/下班/in/out commands
- WC break (15 min limit, 2x/day)
- CY break (7 min limit, 5x/day)
- Timer stop with "1" or "၁"
- Query and report commands
- Myanmar Standard Time (UTC+6:30)
- Webhook mode for stability (no polling)
"""

import os
import sys
import logging
import sqlite3
import asyncio
import signal
from datetime import datetime, timedelta, timezone
from threading import Lock
import json

from telegram import Update, Bot
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    filters,
    ContextTypes,
)
from telegram.constants import ParseMode
from telegram.error import TelegramError

# ─── Configuration ───────────────────────────────────────────────────────────
BOT_TOKEN = os.environ.get("BOT_TOKEN", "8671511594:AAECiDFmP43mxAeuShXduTL-2V_gHiabj38")
ADMIN_ID = int(os.environ.get("ADMIN_ID", "8528093814"))
DB_PATH = os.environ.get("DB_PATH", "attendance.db")
PORT = int(os.environ.get("PORT", "8000"))
WEBHOOK_URL = os.environ.get("WEBHOOK_URL", "")
WEBHOOK_PATH = "/telegram"

# Myanmar Standard Time  UTC+6:30
MMT = timezone(timedelta(hours=6, minutes=30))

WC_LIMIT_PER_DAY = 2
CY_LIMIT_PER_DAY = 5
WC_TIME_LIMIT_MINUTES = 15
CY_TIME_LIMIT_MINUTES = 7

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
    handlers=[
        logging.FileHandler("bot.log"),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# ─── Database ────────────────────────────────────────────────────────────────
db_lock = Lock()


def get_db():
    """Get a new database connection (thread-safe)."""
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def init_db():
    """Initialize database tables."""
    conn = get_db()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS attendance (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            chat_id INTEGER NOT NULL,
            user_name TEXT NOT NULL,
            check_in TEXT,
            check_out TEXT,
            wc_count INTEGER DEFAULT 0,
            cy_count INTEGER DEFAULT 0,
            penalty_count INTEGER DEFAULT 0,
            date TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS active_timers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            chat_id INTEGER NOT NULL,
            timer_type TEXT NOT NULL,
            start_time TEXT NOT NULL,
            UNIQUE(user_id, chat_id)
        );
    """)
    conn.commit()
    conn.close()
    logger.info("Database initialized successfully")


def now_mmt():
    """Current datetime in Myanmar Standard Time."""
    return datetime.now(MMT)


def today_str():
    """Today's date string in MMT."""
    return now_mmt().strftime("%Y-%m-%d")


def fmt_dt(dt_str):
    """Format a stored datetime string to display format."""
    if not dt_str:
        return "N/A"
    dt = datetime.fromisoformat(dt_str)
    return dt.strftime("%d/%m/%Y %H:%M:%S")


def get_user_display(user) -> str:
    """Get user display name."""
    parts = []
    if user.first_name:
        parts.append(user.first_name)
    if user.last_name:
        parts.append(user.last_name)
    return " ".join(parts) if parts else f"User {user.id}"


def make_user_link(user) -> str:
    """Create a clickable user link."""
    name = get_user_display(user)
    return f"[{name}](tg://user?id={user.id})"


# ─── Handlers ────────────────────────────────────────────────────────────────

async def handle_checkin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle check-in (上班 / in / IN)."""
    try:
        user = update.effective_user
        chat_id = update.effective_chat.id
        user_id = user.id
        user_name = get_user_display(user)
        date = today_str()
        current_time = now_mmt().isoformat()

        with db_lock:
            conn = get_db()
            row = conn.execute(
                "SELECT * FROM attendance WHERE user_id=? AND chat_id=? AND date=? AND check_out IS NULL",
                (user_id, chat_id, date)
            ).fetchone()

            if row:
                conn.close()
                await update.message.reply_text(
                    "⚠️ 你今天已经上班打卡了，无需重复打卡！",
                    parse_mode=ParseMode.MARKDOWN,
                )
                return

            conn.execute(
                "INSERT INTO attendance (user_id, chat_id, user_name, check_in, date) VALUES (?, ?, ?, ?, ?)",
                (user_id, chat_id, user_name, current_time, date)
            )
            conn.commit()
            conn.close()

        user_link = make_user_link(user)
        msg = (
            f"✅ 上班登记成功\n\n"
            f"👤 操作人员: {user_link}\n"
            f"📅 上班时间: {fmt_dt(current_time)}\n"
            f"💪 今天也要加油哦！"
        )
        await update.message.reply_text(msg, parse_mode=ParseMode.MARKDOWN)
        logger.info(f"Check-in: {user_name} (ID: {user_id})")
    except Exception as e:
        logger.error(f"Error in handle_checkin: {e}", exc_info=True)
        await update.message.reply_text("❌ 发生错误，请稍后重试")


async def handle_checkout(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle check-out (下班 / out / OUT)."""
    try:
        user = update.effective_user
        chat_id = update.effective_chat.id
        user_id = user.id
        date = today_str()
        current_time = now_mmt()
        current_time_str = current_time.isoformat()

        with db_lock:
            conn = get_db()
            row = conn.execute(
                "SELECT * FROM attendance WHERE user_id=? AND chat_id=? AND date=? AND check_out IS NULL ORDER BY id DESC LIMIT 1",
                (user_id, chat_id, date)
            ).fetchone()

            if not row:
                conn.close()
                await update.message.reply_text(
                    "⚠️ 你今天还没有上班打卡，请先打卡上班！",
                    parse_mode=ParseMode.MARKDOWN,
                )
                return

            active_timer = conn.execute(
                "SELECT * FROM active_timers WHERE user_id=? AND chat_id=?",
                (user_id, chat_id)
            ).fetchone()

            penalty_add = 0
            extra_msg = ""
            wc_count = row["wc_count"]
            cy_count = row["cy_count"]
            penalty_count = row["penalty_count"]

            if active_timer:
                timer_type = active_timer["timer_type"]
                start = datetime.fromisoformat(active_timer["start_time"])
                elapsed = current_time - start
                elapsed_minutes = elapsed.total_seconds() / 60

                if timer_type == "WC" and elapsed_minutes > WC_TIME_LIMIT_MINUTES:
                    penalty_add += 1
                    extra_msg = f"\n⚠️ WC 超时 ({int(elapsed_minutes)} 分钟)，罚款 +1"
                elif timer_type == "CY" and elapsed_minutes > CY_TIME_LIMIT_MINUTES:
                    penalty_add += 1
                    extra_msg = f"\n⚠️ CY 超时 ({int(elapsed_minutes)} 分钟)，罚款 +1"

                conn.execute(
                    "DELETE FROM active_timers WHERE user_id=? AND chat_id=?",
                    (user_id, chat_id)
                )

            penalty_count += penalty_add

            conn.execute(
                "UPDATE attendance SET check_out=?, penalty_count=? WHERE id=?",
                (current_time_str, penalty_count, row["id"])
            )
            conn.commit()

            row = conn.execute("SELECT * FROM attendance WHERE id=?", (row["id"],)).fetchone()
            conn.close()

        check_in_dt = datetime.fromisoformat(row["check_in"])
        check_out_dt = datetime.fromisoformat(row["check_out"])
        duration = check_out_dt - check_in_dt
        total_seconds = int(duration.total_seconds())
        hours = total_seconds // 3600
        minutes = (total_seconds % 3600) // 60
        seconds = total_seconds % 60

        user_link = make_user_link(user)
        msg = (
            f"✅ 下班登记成功\n\n"
            f"👤 操作人员: {user_link}\n"
            f"📅 上班时间: {fmt_dt(row['check_in'])}\n"
            f"📅 下班时间: {fmt_dt(row['check_out'])}\n"
            f"⏱ 总工作时长: {hours} 小时 {minutes} 分钟 {seconds} 秒\n"
            f"🚻 WC 次数: {row['wc_count']}/{WC_LIMIT_PER_DAY}\n"
            f"🌿 CY 次数: {row['cy_count']}/{CY_LIMIT_PER_DAY}\n"
            f"❌ 罚款次数 (Overtime): {row['penalty_count']}"
            f"{extra_msg}\n"
            f"✨ 辛苦了，早点休息！"
        )
        await update.message.reply_text(msg, parse_mode=ParseMode.MARKDOWN)
        logger.info(f"Check-out: {get_user_display(user)} (ID: {user_id})")
    except Exception as e:
        logger.error(f"Error in handle_checkout: {e}", exc_info=True)
        await update.message.reply_text("❌ 发生错误，请稍后重试")


async def handle_wc(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle WC break start."""
    try:
        user = update.effective_user
        chat_id = update.effective_chat.id
        user_id = user.id
        date = today_str()
        current_time = now_mmt()

        with db_lock:
            conn = get_db()
            row = conn.execute(
                "SELECT * FROM attendance WHERE user_id=? AND chat_id=? AND date=? AND check_out IS NULL ORDER BY id DESC LIMIT 1",
                (user_id, chat_id, date)
            ).fetchone()

            if not row:
                conn.close()
                await update.message.reply_text(
                    "⚠️ 你还没有上班打卡，请先打卡上班！",
                    parse_mode=ParseMode.MARKDOWN,
                )
                return

            active = conn.execute(
                "SELECT * FROM active_timers WHERE user_id=? AND chat_id=?",
                (user_id, chat_id)
            ).fetchone()

            if active:
                conn.close()
                await update.message.reply_text(
                    f"⚠️ 你已经有一个 {active['timer_type']} 计时器在运行中！请先发送 1 结束当前计时。",
                    parse_mode=ParseMode.MARKDOWN,
                )
                return

            if row["wc_count"] >= WC_LIMIT_PER_DAY:
                conn.close()
                await update.message.reply_text(
                    f"⚠️ 今天的 WC 次数已达上限 ({WC_LIMIT_PER_DAY} 次)！",
                    parse_mode=ParseMode.MARKDOWN,
                )
                return

            conn.execute(
                "INSERT OR REPLACE INTO active_timers (user_id, chat_id, timer_type, start_time) VALUES (?, ?, ?, ?)",
                (user_id, chat_id, "WC", current_time.isoformat())
            )
            conn.execute(
                "UPDATE attendance SET wc_count = wc_count + 1 WHERE id=?",
                (row["id"],)
            )
            conn.commit()
            conn.close()

        user_link = make_user_link(user)
        msg = (
            f"🚻 WC 计时开始\n\n"
            f"👤 操作人员: {user_link}\n"
            f"⏰ 开始时间: {current_time.strftime('%d/%m/%Y %H:%M:%S')}\n"
            f"⏱ 限时: {WC_TIME_LIMIT_MINUTES} 分钟\n"
            f"📌 完成后请发送 1 结束计时"
        )
        await update.message.reply_text(msg, parse_mode=ParseMode.MARKDOWN)
        logger.info(f"WC timer started: {get_user_display(user)} (ID: {user_id})")
    except Exception as e:
        logger.error(f"Error in handle_wc: {e}", exc_info=True)
        await update.message.reply_text("❌ 发生错误，请稍后重试")


async def handle_cy(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle CY break start."""
    try:
        user = update.effective_user
        chat_id = update.effective_chat.id
        user_id = user.id
        date = today_str()
        current_time = now_mmt()

        with db_lock:
            conn = get_db()
            row = conn.execute(
                "SELECT * FROM attendance WHERE user_id=? AND chat_id=? AND date=? AND check_out IS NULL ORDER BY id DESC LIMIT 1",
                (user_id, chat_id, date)
            ).fetchone()

            if not row:
                conn.close()
                await update.message.reply_text(
                    "⚠️ 你还没有上班打卡，请先打卡上班！",
                    parse_mode=ParseMode.MARKDOWN,
                )
                return

            active = conn.execute(
                "SELECT * FROM active_timers WHERE user_id=? AND chat_id=?",
                (user_id, chat_id)
            ).fetchone()

            if active:
                conn.close()
                await update.message.reply_text(
                    f"⚠️ 你已经有一个 {active['timer_type']} 计时器在运行中！请先发送 1 结束当前计时。",
                    parse_mode=ParseMode.MARKDOWN,
                )
                return

            if row["cy_count"] >= CY_LIMIT_PER_DAY:
                conn.close()
                await update.message.reply_text(
                    f"⚠️ 今天的 CY 次数已达上限 ({CY_LIMIT_PER_DAY} 次)！",
                    parse_mode=ParseMode.MARKDOWN,
                )
                return

            conn.execute(
                "INSERT OR REPLACE INTO active_timers (user_id, chat_id, timer_type, start_time) VALUES (?, ?, ?, ?)",
                (user_id, chat_id, "CY", current_time.isoformat())
            )
            conn.execute(
                "UPDATE attendance SET cy_count = cy_count + 1 WHERE id=?",
                (row["id"],)
            )
            conn.commit()
            conn.close()

        user_link = make_user_link(user)
        msg = (
            f"🌿 CY 计时开始\n\n"
            f"👤 操作人员: {user_link}\n"
            f"⏰ 开始时间: {current_time.strftime('%d/%m/%Y %H:%M:%S')}\n"
            f"⏱ 限时: {CY_TIME_LIMIT_MINUTES} 分钟\n"
            f"📌 完成后请发送 1 结束计时"
        )
        await update.message.reply_text(msg, parse_mode=ParseMode.MARKDOWN)
        logger.info(f"CY timer started: {get_user_display(user)} (ID: {user_id})")
    except Exception as e:
        logger.error(f"Error in handle_cy: {e}", exc_info=True)
        await update.message.reply_text("❌ 发生错误，请稍后重试")


async def handle_timer_stop(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle timer stop (1 or ၁)."""
    try:
        user = update.effective_user
        chat_id = update.effective_chat.id
        user_id = user.id
        current_time = now_mmt()
        date = today_str()

        with db_lock:
            conn = get_db()
            active = conn.execute(
                "SELECT * FROM active_timers WHERE user_id=? AND chat_id=?",
                (user_id, chat_id)
            ).fetchone()

            if not active:
                conn.close()
                return

            timer_type = active["timer_type"]
            start_time = datetime.fromisoformat(active["start_time"])
            elapsed = current_time - start_time
            elapsed_seconds = int(elapsed.total_seconds())
            elapsed_minutes = elapsed_seconds / 60
            mins = elapsed_seconds // 60
            secs = elapsed_seconds % 60

            penalty_add = 0
            overtime_msg = ""
            if timer_type == "WC" and elapsed_minutes > WC_TIME_LIMIT_MINUTES:
                penalty_add = 1
                overtime_msg = f"\n⚠️ 超时！超过 {WC_TIME_LIMIT_MINUTES} 分钟限制，罚款 +1"
            elif timer_type == "CY" and elapsed_minutes > CY_TIME_LIMIT_MINUTES:
                penalty_add = 1
                overtime_msg = f"\n⚠️ 超时！超过 {CY_TIME_LIMIT_MINUTES} 分钟限制，罚款 +1"

            if penalty_add > 0:
                conn.execute(
                    "UPDATE attendance SET penalty_count = penalty_count + ? WHERE user_id=? AND chat_id=? AND date=? AND check_out IS NULL",
                    (penalty_add, user_id, chat_id, date)
                )

            conn.execute(
                "DELETE FROM active_timers WHERE user_id=? AND chat_id=?",
                (user_id, chat_id)
            )
            conn.commit()
            conn.close()

        emoji = "🚻" if timer_type == "WC" else "🌿"
        user_link = make_user_link(user)
        msg = (
            f"{emoji} {timer_type} 计时结束\n\n"
            f"👤 操作人员: {user_link}\n"
            f"⏰ 开始时间: {start_time.strftime('%d/%m/%Y %H:%M:%S')}\n"
            f"⏰ 结束时间: {current_time.strftime('%d/%m/%Y %H:%M:%S')}\n"
            f"⏱ 用时: {mins} 分钟 {secs} 秒"
            f"{overtime_msg}"
        )
        await update.message.reply_text(msg, parse_mode=ParseMode.MARKDOWN)
        logger.info(f"Timer stopped: {timer_type} for {get_user_display(user)} (ID: {user_id})")
    except Exception as e:
        logger.error(f"Error in handle_timer_stop: {e}", exc_info=True)


async def handle_query(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /query or 查询 - show today's attendance for the user."""
    try:
        user = update.effective_user
        chat_id = update.effective_chat.id
        user_id = user.id
        date = today_str()

        with db_lock:
            conn = get_db()
            rows = conn.execute(
                "SELECT * FROM attendance WHERE user_id=? AND chat_id=? AND date=? ORDER BY id DESC",
                (user_id, chat_id, date)
            ).fetchall()
            conn.close()

        if not rows:
            await update.message.reply_text(
                "📋 今天没有考勤记录。",
                parse_mode=ParseMode.MARKDOWN,
            )
            return

        user_link = make_user_link(user)
        msg = f"📋 今日考勤记录\n👤 {user_link}\n📅 日期: {now_mmt().strftime('%d/%m/%Y')}\n\n"

        for i, row in enumerate(rows, 1):
            check_in_str = fmt_dt(row["check_in"])
            check_out_str = fmt_dt(row["check_out"]) if row["check_out"] else "尚未下班"

            if row["check_in"] and row["check_out"]:
                ci = datetime.fromisoformat(row["check_in"])
                co = datetime.fromisoformat(row["check_out"])
                dur = co - ci
                total_s = int(dur.total_seconds())
                h = total_s // 3600
                m = (total_s % 3600) // 60
                s = total_s % 60
                duration_str = f"{h} 小时 {m} 分钟 {s} 秒"
            else:
                ci = datetime.fromisoformat(row["check_in"])
                dur = now_mmt() - ci
                total_s = int(dur.total_seconds())
                h = total_s // 3600
                m = (total_s % 3600) // 60
                s = total_s % 60
                duration_str = f"{h} 小时 {m} 分钟 {s} 秒 (进行中)"

            msg += (
                f"━━━ 记录 {i} ━━━\n"
                f"📅 上班: {check_in_str}\n"
                f"📅 下班: {check_out_str}\n"
                f"⏱ 时长: {duration_str}\n"
                f"🚻 WC: {row['wc_count']}/{WC_LIMIT_PER_DAY}\n"
                f"🌿 CY: {row['cy_count']}/{CY_LIMIT_PER_DAY}\n"
                f"❌ 罚款: {row['penalty_count']}\n\n"
            )

        await update.message.reply_text(msg, parse_mode=ParseMode.MARKDOWN)
        logger.info(f"Query: {get_user_display(user)} (ID: {user_id})")
    except Exception as e:
        logger.error(f"Error in handle_query: {e}", exc_info=True)
        await update.message.reply_text("❌ 发生错误，请稍后重试")


async def handle_report(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /report - group summary for today."""
    try:
        chat_id = update.effective_chat.id
        date = today_str()

        with db_lock:
            conn = get_db()
            rows = conn.execute(
                "SELECT * FROM attendance WHERE chat_id=? AND date=? ORDER BY check_in ASC",
                (chat_id, date)
            ).fetchall()
            conn.close()

        if not rows:
            await update.message.reply_text(
                "📊 今天没有考勤记录。",
                parse_mode=ParseMode.MARKDOWN,
            )
            return

        msg = f"📊 今日考勤汇总\n📅 日期: {now_mmt().strftime('%d/%m/%Y')}\n\n"

        for row in rows:
            status = "✅ 已下班" if row["check_out"] else "🔵 工作中"
            check_in_str = fmt_dt(row["check_in"])

            if row["check_out"]:
                ci = datetime.fromisoformat(row["check_in"])
                co = datetime.fromisoformat(row["check_out"])
                dur = co - ci
                total_s = int(dur.total_seconds())
                h = total_s // 3600
                m = (total_s % 3600) // 60
                duration_str = f"{h}h {m}m"
            else:
                ci = datetime.fromisoformat(row["check_in"])
                dur = now_mmt() - ci
                total_s = int(dur.total_seconds())
                h = total_s // 3600
                m = (total_s % 3600) // 60
                duration_str = f"{h}h {m}m (进行中)"

            user_link = f"[{row['user_name']}](tg://user?id={row['user_id']})"
            msg += (
                f"{status} {user_link}\n"
                f"   上班: {check_in_str} | 时长: {duration_str}\n"
                f"   WC: {row['wc_count']}/{WC_LIMIT_PER_DAY} | "
                f"CY: {row['cy_count']}/{CY_LIMIT_PER_DAY} | "
                f"罚款: {row['penalty_count']}\n\n"
            )

        await update.message.reply_text(msg, parse_mode=ParseMode.MARKDOWN)
        logger.info(f"Report requested for chat {chat_id}")
    except Exception as e:
        logger.error(f"Error in handle_report: {e}", exc_info=True)
        await update.message.reply_text("❌ 发生错误，请稍后重试")


async def handle_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /start command."""
    msg = (
        "👋 欢迎使用考勤机器人！\n\n"
        "📌 可用命令:\n"
        "• `上班` / `in` / `IN` → 上班打卡\n"
        "• `下班` / `out` / `OUT` → 下班打卡\n"
        "• `WC` / `wc` → WC 计时 (15分钟)\n"
        "• `CY` / `cy` → CY 计时 (7分钟)\n"
        "• `1` 或 `၁` → 结束计时\n"
        "• `/query` 或 `查询` → 查看今日记录\n"
        "• `/report` → 今日汇总\n\n"
        "⏰ 时区: 缅甸标准时间 (UTC+6:30)\n"
        "✅ Bot 已启动并正常运行"
    )
    await update.message.reply_text(msg, parse_mode=ParseMode.MARKDOWN)
    logger.info(f"Start command from {get_user_display(update.effective_user)}")


async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Route text messages to appropriate handlers."""
    if not update.message or not update.message.text:
        return

    text = update.message.text.strip()

    if text in ("上班", "in", "IN"):
        await handle_checkin(update, context)
    elif text in ("下班", "out", "OUT"):
        await handle_checkout(update, context)
    elif text in ("WC", "wc"):
        await handle_wc(update, context)
    elif text in ("CY", "cy"):
        await handle_cy(update, context)
    elif text in ("1", "၁"):
        await handle_timer_stop(update, context)
    elif text == "查询":
        await handle_query(update, context)


async def error_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle errors in the application."""
    logger.error(f"Exception while handling an update: {context.error}", exc_info=context.error)


# ─── Main ────────────────────────────────────────────────────────────────────

def main():
    """Start the bot."""
    init_db()
    logger.info("=" * 60)
    logger.info("Telegram Attendance Bot Starting")
    logger.info("=" * 60)

    # Build application
    app = Application.builder().token(BOT_TOKEN).build()

    # Command handlers
    app.add_handler(CommandHandler("start", handle_start))
    app.add_handler(CommandHandler("query", handle_query))
    app.add_handler(CommandHandler("report", handle_report))

    # Text message handler
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))

    # Error handler
    app.add_error_handler(error_handler)

    logger.info("Bot starting with polling mode...")
    logger.info(f"BOT_TOKEN: {BOT_TOKEN[:20]}...")
    logger.info(f"ADMIN_ID: {ADMIN_ID}")
    logger.info(f"Database: {DB_PATH}")

    try:
        app.run_polling(
            drop_pending_updates=True,
            allowed_updates=Update.ALL_TYPES,
        )
    except KeyboardInterrupt:
        logger.info("Bot stopped by user")
    except Exception as e:
        logger.error(f"Fatal error: {e}", exc_info=True)
        raise


if __name__ == "__main__":
    main()
