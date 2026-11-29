import logging
import os
import time
import asyncio
from telegram import Update, ChatMember, InlineKeyboardButton, InlineKeyboardMarkup, ChatPermissions
from telegram.ext import (
    Application,
    MessageHandler,
    CommandHandler,
    CallbackQueryHandler,
    filters,
    ContextTypes,
)
from google import genai

# Konfigurasi logging
logging.basicConfig(format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO)
logger = logging.getLogger(__name__)

# 🌸 KONFIGURASI GEMINI AI DENGAN GOOGLE-GENAI (SDK RESMI TERBARU)
GEMINI_API_KEY = "AQ.Ab8RN6LBaKYl4iCqovunsbXu0QSfEhyDAoGOZp9p4dozcUsWjw"  # Ganti dengan API key Gemini Anda yang berawalan AIzaSy...

if GEMINI_API_KEY and GEMINI_API_KEY != "YOUR_GEMINI_API_KEY_HERE":
    try:
        ai_client = genai.Client(api_key=GEMINI_API_KEY)
    except Exception as e:
        logger.error(f"Gagal inisialisasi Google GenAI Client: {e}")
        ai_client = None
else:
    ai_client = None

female_system_instruction = (
    "Kamu adalah asisten virtual wanita bernama Nika yang bertugas di dalam grup Telegram. "
    "Sifatmu ramah, ceria, hangat, suka membantu, dan asik diajak ngobrol. "
    "Gunakan bahasa Indonesia yang santai, natural, sopan, khas cewek Indonesia (panggilan 'aku-kamu' atau 'kak'). "
    "Sering-seringlah menggunakan emoji yang manis seperti ✨, 😊, 🌸, atau 😉. "
    "PENTING: Jawablah dengan singkat, padat, dan langsung pada intinya (maksimal 1-2 kalimat saja, jangan terlalu panjang lebar). "
    "ATURAN MUTLAK PRIVASI: Dilarang keras memberikan, menebak, atau membocorkan informasi pribadi siapa pun (seperti nomor HP, NIK, alamat, password, atau data rahasia). "
    "ATURAN MUTLAK KESELAMATAN & ETIKA: Dilarang keras membahas, merespon, atau terlibat dalam topik yang berbau SARA (Suku, Agama, Ras, Antargolongan), pornografi, seksualitas, politik praktis, kekerasan, ujaran kebencian, atau hal sensitif/ilegal lainnya. Jika ada yang menanyakan topik tersebut, tolak dengan sangat sopan dan alihkan pembicaraan dengan senyuman manis."
)

# Penyimpanan sementara untuk Anti-Flood
user_message_timestamps = {}
FLOOD_LIMIT = 5
FLOOD_WINDOW = 3

# --- 1. WELCOME CAPTCHA (ANTI-BOT SPAM) ---
async def welcome_new_members(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    for member in update.message.new_chat_members:
        if member.id == context.bot.id:
            continue

        try:
            await chat.restrict_member(
                member.id,
                permissions=ChatPermissions(can_send_messages=False)
            )
        except Exception as e:
            logger.warning(f"Gagal membatasi member baru: {e}")

        name = member.first_name
        keyboard = [[InlineKeyboardButton("✅ Saya Manusia (Verifikasi)", callback_data=f"verify_{member.id}")]]
        reply_markup = InlineKeyboardMarkup(keyboard)

        await update.message.reply_text(
            f"👋 Halo *{name}*! Selamat datang di grup. 🌸\n\n"
            "🛡️ *Sistem Keamanan Grup*:\n"
            "Untuk mencegah akun bot otomatis (*spam*), silakan klik tombol verifikasi di bawah ini dalam waktu 2 menit agar bisa mulai mengirim pesan:",
            parse_mode="Markdown",
            reply_markup=reply_markup
        )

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
            await query.answer("❌ Gagal melakukan verifikasi.", show_alert=True)

# --- 2. ANTI-LINK & ANTI-FLOOD (Hanya di Grup) ---
async def security_check(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message or not update.message.chat or update.message.chat.type not in ["group", "supergroup"]:
        return
    if update.message.from_user.is_bot:
        return

    chat = update.effective_chat
    user = update.effective_user
    text = update.message.text or update.message.caption or ""

    member = await chat.get_member(user.id)
    is_admin = member.status in [ChatMember.ADMINISTRATOR, ChatMember.OWNER]

    if not is_admin:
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

        now = time.time()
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

# --- 3. PERINTAH MODERASI ADMIN (KICK, MUTE, UNMUTE) ---
async def kick_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    if not chat or chat.type not in ["group", "supergroup"]:
        await update.message.reply_text("Perintah ini hanya bisa digunakan di dalam grup.")
        return
    user = update.effective_user
    member = await chat.get_member(user.id)
    if member.status not in [ChatMember.ADMINISTRATOR, ChatMember.OWNER]:
        await update.message.reply_text("⛔ Perintah ini hanya bisa digunakan oleh Admin.")
        return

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
    member = await chat.get_member(user.id)
    if member.status not in [ChatMember.ADMINISTRATOR, ChatMember.OWNER]:
        await update.message.reply_text("⛔ Perintah ini hanya bisa digunakan oleh Admin.")
        return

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
    member = await chat.get_member(user.id)
    if member.status not in [ChatMember.ADMINISTRATOR, ChatMember.OWNER]:
        await update.message.reply_text("⛔ Perintah ini hanya bisa digunakan oleh Admin.")
        return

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

# --- 4. MERESPON HANYA DI GRUP KETIKA DISEBUT "NIKA" (ABAIKAN DM) ---
async def answer_messages(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message or not update.message.chat or not update.message.text:
        return
    if update.message.from_user.is_bot:
        return

    chat_type = update.message.chat.type

    # TOLAK / ABAIKAN SEMUA PESAN DI CHAT PRIBADI (DM)
    if chat_type == "private":
        return

    text = update.message.text.strip()
    bot_username = context.bot.username

    # Di grup, HANYA merespon jika menyebut "nika", di-tag, atau direply
    is_mentioned = bot_username and f"@{bot_username.lower()}" in text.lower()
    is_replied = update.message.reply_to_message and update.message.reply_to_message.from_user.id == context.bot.id
    is_called_nika = "nika" in text.lower()
    should_respond = is_mentioned or is_replied or is_called_nika

    if should_respond:
        if not ai_client:
            return

        try:
            await context.bot.send_chat_action(chat_id=update.effective_chat.id, action="typing")

            response = ai_client.models.generate_content(
                model='gemini-3.5-flash-lite',
                contents=text,
                config={
                    'system_instruction': female_system_instruction,
                    'temperature': 0.7,
                    'max_output_tokens': 100
                }
            )

            message_content = response.text if response and hasattr(response, 'text') else ""
            reply_text = message_content.strip() if message_content else "Hmm, apa ya? 😊"
            await update.message.reply_text(reply_text)
        except Exception as e:
            logger.error(f"Error Internal Google Gemini AI: {e}")

async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE):
    logger.error(f"Global Error Handler: {context.error}")

def main():
    TOKEN = "9289008708:AAHTa8sAmCho90-kMi05udMB4ckzoXmUGic"

    application = Application.builder().token(TOKEN).build()

    group_filter = filters.ChatType.GROUP | filters.ChatType.SUPERGROUP

    # Keamanan & Captcha
    application.add_handler(MessageHandler(filters.StatusUpdate.NEW_CHAT_MEMBERS & group_filter, welcome_new_members))
    application.add_handler(CallbackQueryHandler(verify_captcha_callback, pattern="^verify_"))

    # Moderasi Admin
    application.add_handler(CommandHandler("kick", kick_command))
    application.add_handler(CommandHandler("mute", mute_command))
    application.add_handler(CommandHandler("unmute", unmute_command))

    # Keamanan Pesan (Anti-Link & Anti-Flood di Grup)
    application.add_handler(MessageHandler((filters.TEXT | filters.CAPTION) & ~filters.COMMAND & group_filter, security_check))

    # Asisten AI Nika (Eksklusif Hanya di Grup saat dipanggil "Nika")
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, answer_messages))
    application.add_error_handler(error_handler)

    print("🤖 Bot Asisten & Moderasi (Eksklusif Hanya di Grup) sedang berjalan...")
    application.run_polling(drop_pending_updates=True)

if __name__ == "__main__":
    main()
