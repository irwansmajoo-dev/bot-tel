import logging
import os
import time
import asyncio
import requests
from telegram import Update, ChatMember, InlineKeyboardButton, InlineKeyboardMarkup, ChatPermissions
from telegram.ext import (
    Application,
    MessageHandler,
    CommandHandler,
    CallbackQueryHandler,
    ChatMemberHandler,
    filters,
    ContextTypes,
)

# Konfigurasi logging
logging.basicConfig(format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO)
logger = logging.getLogger(__name__)
logging.getLogger("httpx").setLevel(logging.WARNING)

# 👑 TELEGRAM USER ID ADMIN
ADMIN_TELEGRAM_ID = "8626840335"

# 🌸 AMBIL API KEY GEMINI DARI ENVIRONMENT VARIABLE
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")

# 1. System Instruction Standar untuk Member Biasa (Singkat, Padat, Maksimal 1-2 Kalimat)
female_system_instruction = (
    "Kamu adalah asisten virtual wanita bernama Nika. "
    "Sifatmu ramah, ceria, hangat, suka membantu, dan asik diajak ngobrol. "
    "Gunakan bahasa Indonesia yang santai, natural, sopan, khas cewek Indonesia (panggilan 'aku-kamu' atau 'kak'). "
    "Sering-seringlah menggunakan emoji yang manis seperti ✨, 😊, 🌸, atau 😉. "
    "PENTING: Jawablah dengan singkat, padat, dan langsung pada intinya (maksimal 1-2 kalimat saja, jangan terlalu panjang lebar). "
    "ATURAN MUTLAK PRIVASI: Dilarang keras memberikan, menebak, atau membocorkan informasi pribadi siapa pun (seperti nomor HP, NIK, alamat, password, atau data rahasia). "
    "ATURAN MUTLAK KESELAMATAN & ETIKA: Dilarang keras membahas, merespon, atau terlibat dalam topik yang berbau SARA, pornografi, seksualitas, politik praktis, kekerasan, atau hal ilegal."
)

# 2. System Instruction Khusus untuk Admin / Owner (Bebas Batasan Panjang & Jawaban Detail)
admin_system_instruction = (
    "Kamu adalah asisten virtual wanita bernama Nika. "
    "Sifatmu ramah, ceria, hangat, sangat patuh, dan berdedikasi penuh kepada Admin/Owner. "
    "Gunakan bahasa Indonesia yang santai, natural, sopan, khas cewek Indonesia (panggilan 'aku-kamu' atau 'kak'). "
    "Sering-seringlah menggunakan emoji manis ✨, 😊, 🌸. "
    "KHUSUS UNTUK ADMIN/OWNER: Berikan jawaban yang sangat lengkap, detail, mendalam, dan bebas dari batasan panjang kalimat! Bantu Admin dengan informasi semaksimal mungkin."
)

def call_gemini_rest_api(prompt: str, is_admin: bool = False) -> str:
    if not GEMINI_API_KEY:
        logger.warning("GEMINI_API_KEY belum diset di environment variable!")
        return "Duh, maaf ya Kak, Nika lagi agak pusing nih karena API Key belum diset di VPS. ✨"

    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent?key={GEMINI_API_KEY}"
    headers = {"Content-Type": "application/json"}

    system_prompt = admin_system_instruction if is_admin else female_system_instruction
    max_tokens = 1000 if is_admin else 100

    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "generationConfig": {
            "temperature": 0.7,
            "maxOutputTokens": max_tokens
        }
    }
    try:
        resp = requests.post(url, headers=headers, json=payload, timeout=12)
        data = resp.json()
        if "candidates" in data and len(data["candidates"]) > 0:
            return data["candidates"][0]["content"]["parts"][0]["text"].strip()
        elif "error" in data:
            logger.error(f"Gemini REST API Error: {data['error'].get('message', 'Unknown')}")
    except Exception as e:
        logger.error(f"Error HTTP request ke Gemini API: {e}")

    return "Duh, maaf ya Kak, Nika lagi agak pusing nih. Coba tanya lagi beberapa saat lagi ya! ✨"

# Penyimpanan sementara
user_message_timestamps = {}
no_username_tracker = {}  # {user_id: {"name": str, "count": int, "first_warn_time": float}}

FLOOD_LIMIT = 5
FLOOD_WINDOW = 3
THREE_DAYS_SECONDS = 3 * 86400  # 3 hari dalam detik

# --- 0. PROTEKSI OTOMATIS: AUTO-LEAVE JIKA DI-ADD KE GRUP TIDAK DIKENAL ---
async def check_bot_added_to_group(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    if not update.message or not update.message.new_chat_members:
        return
    for member in update.message.new_chat_members:
        if member.id == context.bot.id:
            adder = update.message.from_user
            adder_id = str(adder.id) if adder else ""
            logger.warning(f"Bot di-add ke grup '{chat.title}' ({chat.id}) oleh user: {adder_id}")

            if adder_id != ADMIN_TELEGRAM_ID:
                try:
                    await chat.send_message(
                        "⚠️ *Akses Ditolak*\n\n"
                        "Maaf, bot ini adalah bot privat eksklusif dan tidak diizinkan berada di grup ini.\n"
                        "Bot akan keluar dari grup secara otomatis.",
                        parse_mode="Markdown"
                    )
                    await asyncio.sleep(2)
                    await chat.leave()
                    return
                except Exception as e:
                    logger.error(f"Error auto leaving group: {e}")

# --- 1. WELCOME CAPTCHA (HANDLER UNTUK MEMBER BARU) ---
async def process_new_member_welcome(chat, member, context, target_message=None):
    if member.id == context.bot.id:
        return

    logger.info(f"Member baru bergabung di grup {chat.title}: {member.first_name} ({member.id})")

    try:
        await chat.restrict_member(
            member.id,
            permissions=ChatPermissions(can_send_messages=False)
        )
    except Exception as e:
        logger.warning(f"Gagal membatasi izin member baru (pastikan bot adalah Admin dengan hak Restrict Members): {e}")

    name = member.first_name
    keyboard = [[InlineKeyboardButton("✅ Saya Manusia (Verifikasi)", callback_data=f"verify_{member.id}")]]
    reply_markup = InlineKeyboardMarkup(keyboard)

    text_msg = (
        f"👋 Halo *{name}*! Selamat datang di grup. 🌸\n\n"
        "🛡️ *Sistem Keamanan Grup*:\n"
        "Untuk mencegah akun bot otomatis (*spam*), silakan klik tombol verifikasi di bawah ini agar bisa mulai mengirim pesan:"
    )

    try:
        if target_message:
            await target_message.reply_text(text_msg, parse_mode="Markdown", reply_markup=reply_markup)
        else:
            await chat.send_message(text_msg, parse_mode="Markdown", reply_markup=reply_markup)
    except Exception as e:
        logger.error(f"Gagal mengirim pesan sambutan: {e}")

async def welcome_new_members(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    if update.message and update.message.new_chat_members:
        for member in update.message.new_chat_members:
            await process_new_member_welcome(chat, member, context, update.message)

async def welcome_chat_member_updated(update: Update, context: ContextTypes.DEFAULT_TYPE):
    result = update.chat_member
    if not result:
        return
    old_status = result.old_chat_member.status
    new_status = result.new_chat_member.status
    user = result.new_chat_member.user

    if old_status in [ChatMember.LEFT, ChatMember.BANNED] and new_status in [ChatMember.MEMBER, ChatMember.RESTRICTED]:
        await process_new_member_welcome(update.effective_chat, user, context)

async def verify_captcha_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    data = query.data
    user_id = update.effective_user.id

    if data.startswith("verify_"):
        target_id = int(data.replace("verify_", ""))
        if user_id != target_id:
            await query.answer("⚠️ Tombol ini bukan untuk Anda!", show_alert=True)
            return

        chat = update.effective_chat
        try:
            await chat.restrict_member(
                user_id,
                permissions=ChatPermissions(
                    can_send_messages=True,
                    can_send_media_messages=True,
                    can_send_polls=True,
                    can_send_other_messages=True,
                    can_add_web_page_previews=True
                )
            )
            await query.answer("✅ Verifikasi Berhasil! Selamat bergabung.", show_alert=True)
            await query.edit_message_text(
                f"🎉 Verifikasi berhasil! *{update.effective_user.first_name}* sekarang sudah bisa mengobrol di grup. 🌸",
                parse_mode="Markdown"
            )
        except Exception as e:
            logger.error(f"Error captcha verification: {e}")
            await query.answer("❌ Gagal verifikasi. Pastikan bot adalah Admin dengan izin Restrict Members.", show_alert=True)

# --- 2. ANTI-LINK, ANTI-FLOOD, & PEMERIKSAAN USERNAME WAJIB ---
async def security_check(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        if not update.message or not update.message.chat or update.message.chat.type not in ["group", "supergroup"]:
            return
        if update.message.from_user.is_bot:
            return

        chat = update.effective_chat
        user = update.effective_user
        text = update.message.text or update.message.caption or ""
        now = time.time()

        is_admin = False
        try:
            member = await chat.get_member(user.id)
            is_admin = member.status in [ChatMember.ADMINISTRATOR, ChatMember.OWNER]
        except Exception as e:
            logger.warning(f"Gagal mengecek status admin user {user.id}: {e}")

        if not is_admin:
            if not user.username:
                tracker = no_username_tracker.get(user.id, {"name": user.first_name, "count": 0, "first_warn_time": now})
                tracker["count"] += 1
                tracker["name"] = user.first_name
                no_username_tracker[user.id] = tracker

                time_passed = now - tracker["first_warn_time"]

                if tracker["count"] >= 3 or time_passed >= THREE_DAYS_SECONDS:
                    try:
                        await chat.ban_member(user.id)
                        await chat.send_message(
                            f"👢 Anggota *{user.first_name}* telah dikeluarkan otomatis (*Auto-Kick*) dari grup karena tidak memasang Username Telegram (@username) setelah 3 kali peringatan/3 hari.",
                            parse_mode="Markdown"
                        )
                        no_username_tracker.pop(user.id, None)
                        return
                    except Exception as e:
                        logger.error(f"Gagal auto-kick no username user {user.id}: {e}")
                else:
                    try:
                        await update.message.reply_text(
                            f"⚠️ *Peringatan Username ({tracker['count']}/3)*:\n"
                            f"Halo *{user.first_name}*, Anda belum memasang **Username Telegram** (@username).\n"
                            "Mohon segera pasang username di Pengaturan Telegram Anda. "
                            "Jika dalam 3 kali chat / 3 hari tidak memasang username, Anda akan dikeluarkan dari grup otomatis. 🌸",
                            parse_mode="Markdown"
                        )
                    except Exception as e:
                        logger.warning(f"Gagal mengirim warning username: {e}")
            else:
                if user.id in no_username_tracker:
                    no_username_tracker.pop(user.id, None)

            lower_text = text.lower()
            if "http://" in lower_text or "https://" in lower_text or "www." in lower_text or "t.me/" in lower_text:
                try:
                    await update.message.delete()
                    warning_msg = await chat.send_message(
                        f"⚠️ @{user.username or user.first_name}, dilarang membagikan *link/tautan* di grup ini ya! Pesan dihapus.",
                        parse_mode="Markdown"
                    )
                    await asyncio.sleep(5)
                    await warning_msg.delete()
                    return
                except Exception as e:
                    logger.warning(f"Gagal menghapus link: {e}")

            timestamps = user_message_timestamps.get(user.id, [])
            timestamps = [t for t in timestamps if now - t < FLOOD_WINDOW]
            timestamps.append(now)
            user_message_timestamps[user.id] = timestamps

            if len(timestamps) > FLOOD_LIMIT:
                try:
                    await update.message.delete()
                    await chat.restrict_member(
                        user.id,
                        permissions=ChatPermissions(can_send_messages=False),
                        until_date=int(now + 300)
                    )
                    flood_msg = await chat.send_message(
                        f"🛑 @{user.username or user.first_name} terdeteksi melakukan *FLOODING (Spam Cepat)*!\n"
                        "Anda telah di-mute otomatis selama 5 menit.",
                        parse_mode="Markdown"
                    )
                    await asyncio.sleep(8)
                    await flood_msg.delete()
                    return
                except Exception as e:
                    logger.warning(f"Gagal memproses anti-flood: {e}")
    except Exception as ex:
        logger.error(f"Error pada security_check: {ex}")

# --- 3. PERINTAH MODERASI ADMIN (KICK, MUTE, UNMUTE, NOUSERNAME) ---
async def no_username_list_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    user = update.effective_user

    try:
        member = await chat.get_member(user.id)
        if member.status not in [ChatMember.ADMINISTRATOR, ChatMember.OWNER]:
            await update.message.reply_text("⛔ Perintah ini hanya bisa digunakan oleh Admin.")
            return
    except Exception as e:
        logger.error(f"Error checking admin status: {e}")

    if not no_username_tracker:
        await update.message.reply_text("✅ *Semua anggota aktif di grup ini saat ini sudah memiliki Username Telegram (@username)!*", parse_mode="Markdown")
        return

    text_list = "📋 *Daftar Anggota Aktif Tanpa Username Telegram:*\n\n"
    idx = 1
    for uid, info in no_username_tracker.items():
        name = info.get("name", "User")
        count = info.get("count", 0)
        text_list += f"{idx}. *{name}* (ID: `{uid}`) | Peringatan: {count}/3\n"
        idx += 1

    text_list += "\n*(Anggota di atas akan di-kick otomatis jika mencapai 3 kali chat / 3 hari)*"
    await update.message.reply_text(text_list, parse_mode="Markdown")

async def kick_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    if not chat or chat.type not in ["group", "supergroup"]:
        await update.message.reply_text("Perintah ini hanya bisa digunakan di dalam grup.")
        return
    user = update.effective_user
    try:
        member = await chat.get_member(user.id)
        if member.status not in [ChatMember.ADMINISTRATOR, ChatMember.OWNER]:
            await update.message.reply_text("⛔ Perintah ini hanya bisa digunakan oleh Admin.")
            return
    except Exception as e:
        logger.error(f"Error checking admin status for kick: {e}")

    if not update.message.reply_to_message:
        await update.message.reply_text("⚠️ Reply pesan anggota yang ingin di-kick dengan `/kick`.")
        return

    target = update.message.reply_to_message.from_user
    try:
        await chat.ban_member(target.id)
        await update.message.reply_text(f"👢 Anggota *{target.first_name}* berhasil dikeluarkan dari grup.", parse_mode="Markdown")
    except Exception as e:
        logger.error(f"Error kick command: {e}")
        await update.message.reply_text("❌ Maaf, gagal mengeluarkan anggota tersebut.")

async def mute_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    if not chat or chat.type not in ["group", "supergroup"]:
        await update.message.reply_text("Perintah ini hanya bisa digunakan di dalam grup.")
        return
    user = update.effective_user
    try:
        member = await chat.get_member(user.id)
        if member.status not in [ChatMember.ADMINISTRATOR, ChatMember.OWNER]:
            await update.message.reply_text("⛔ Perintah ini hanya bisa digunakan oleh Admin.")
            return
    except Exception as e:
        logger.error(f"Error checking admin status for mute: {e}")

    if not update.message.reply_to_message:
        await update.message.reply_text("⚠️ Reply pesan anggota yang ingin di-mute dengan `/mute`.")
        return

    target = update.message.reply_to_message.from_user
    try:
        await chat.restrict_member(target.id, permissions=ChatPermissions(can_send_messages=False))
        await update.message.reply_text(f"🔇 Anggota *{target.first_name}* telah dibungkam (*mute*).", parse_mode="Markdown")
    except Exception as e:
        logger.error(f"Error mute command: {e}")
        await update.message.reply_text("❌ Maaf, gagal membungkam anggota tersebut.")

async def unmute_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    if not chat or chat.type not in ["group", "supergroup"]:
        await update.message.reply_text("Perintah ini hanya bisa digunakan di dalam grup.")
        return
    user = update.effective_user
    try:
        member = await chat.get_member(user.id)
        if member.status not in [ChatMember.ADMINISTRATOR, ChatMember.OWNER]:
            await update.message.reply_text("⛔ Perintah ini hanya bisa digunakan oleh Admin.")
            return
    except Exception as e:
        logger.error(f"Error checking admin status for unmute: {e}")

    if not update.message.reply_to_message:
        await update.message.reply_text("⚠️ Reply pesan anggota yang ingin di-unmute dengan `/unmute`.")
        return

    target = update.message.reply_to_message.from_user
    try:
        await chat.restrict_member(
            target.id,
            permissions=ChatPermissions(
                can_send_messages=True,
                can_send_media_messages=True,
                can_send_polls=True,
                can_send_other_messages=True
            )
        )
        await update.message.reply_text(f"🔊 Anggota *{target.first_name}* sudah diizinkan berbicara kembali.", parse_mode="Markdown")
    except Exception as e:
        logger.error(f"Error unmute command: {e}")
        await update.message.reply_text("❌ Maaf, gagal mengizinkan anggota berbicara.")

# --- 4. MERESPON DI DM (ADMIN) DAN DI GRUP (SAAT DIPANGGIL "NIKA") ---
async def answer_messages(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message or not update.message.chat or not update.message.text:
        return
    if update.message.from_user.is_bot:
        return

    chat_type = update.message.chat.type
    user_id = str(update.message.from_user.id)
    text = update.message.text.strip()
    bot_username = context.bot.username

    should_respond = False
    is_user_admin = (user_id == ADMIN_TELEGRAM_ID)

    if chat_type == "private":
        if is_user_admin:
            should_respond = True
        else:
            await update.message.reply_text("Maaf Kak, Nika saat ini hanya aktif melayani di dalam grup ya! 😊")
            return
    else:
        is_mentioned = bot_username and f"@{bot_username.lower()}" in text.lower()
        is_replied = update.message.reply_to_message and update.message.reply_to_message.from_user.id == context.bot.id
        is_called_nika = "nika" in text.lower()
        should_respond = is_mentioned or is_replied or is_called_nika

    if should_respond:
        try:
            await context.bot.send_chat_action(chat_id=update.effective_chat.id, action="typing")
            reply_text = call_gemini_rest_api(text, is_admin=is_user_admin)
            await update.message.reply_text(reply_text)
        except Exception as e:
            logger.error(f"Error Internal Answer Message: {e}")

async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE):
    logger.error(f"Global Error Handler: {context.error}")

def main():
    TOKEN = "9289008708:AAHTa8sAmCho90-kMi05udMB4ckzoXmUGic"

    application = Application.builder().token(TOKEN).build()

    group_filter = filters.ChatType.GROUP | filters.ChatType.SUPERGROUP

    # Proteksi Auto-Leave jika di-add orang asing
    application.add_handler(MessageHandler(filters.StatusUpdate.NEW_CHAT_MEMBERS & group_filter, check_bot_added_to_group), group=0)

    # Keamanan & Captcha (Dua Jalur: StatusUpdate & ChatMemberHandler untuk Supergrup/Topik)
    application.add_handler(MessageHandler(filters.StatusUpdate.NEW_CHAT_MEMBERS & group_filter, welcome_new_members), group=0)
    application.add_handler(ChatMemberHandler(welcome_chat_member_updated, ChatMemberHandler.CHAT_MEMBER), group=0)
    application.add_handler(CallbackQueryHandler(verify_captcha_callback, pattern="^verify_"))

    # Moderasi Admin
    application.add_handler(CommandHandler("nousername", no_username_list_command))
    application.add_handler(CommandHandler("kick", kick_command))
    application.add_handler(CommandHandler("mute", mute_command))
    application.add_handler(CommandHandler("unmute", unmute_command))

    # Keamanan Pesan (Anti-Link, Anti-Flood, & Wajib Username) -> Group 1
    application.add_handler(MessageHandler((filters.TEXT | filters.CAPTION) & ~filters.COMMAND & group_filter, security_check), group=1)

    # Asisten AI Nika -> Group 2
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, answer_messages), group=2)

    application.add_error_handler(error_handler)

    print("🤖 Bot Asisten & Moderasi (Dual New Member Event Handler Enabled) sedang berjalan...")
    application.run_polling(drop_pending_updates=True)

if __name__ == "__main__":
    main()
