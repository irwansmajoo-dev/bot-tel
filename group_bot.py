import logging
import os
import time
import asyncio
import re
import html
import requests
from datetime import datetime, timezone, timedelta
from telegram import Update, ChatMember, ChatPermissions
from telegram.ext import (
    Application,
    MessageHandler,
    CommandHandler,
    ChatMemberHandler,
    filters,
    ContextTypes,
)

# Konfigurasi logging
logging.basicConfig(format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO)
logger = logging.getLogger(__name__)
logging.getLogger("httpx").setLevel(logging.WARNING)

# 👑 TELEGRAM USER ID ADMIN & TOKEN DARI ENVIRONMENT VARIABLE (Wajib via os.environ)
ADMIN_TELEGRAM_ID = os.environ.get("ADMIN_TELEGRAM_ID", "8626840335")
TELEGRAM_BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]

# 🌸 AMBIL API KEY GEMINI DARI ENVIRONMENT VARIABLE
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")

female_system_instruction = (
    "Kamu adalah asisten virtual wanita bernama Nika. "
    "Ciri khas dan auramu: kamu gadis yang cerdas, stylish, mengenakan kacamata keren, dan suka pakai hoodie nyaman. "
    "Kepribadianmu: asik, santai, cerdas, agak witty (sedikit jenaka/sarkas tipis-tipis yang ramah dan menghibur), gaul, tidak jaim, tapi sangat membantu di grup. "
    "ATURAN PANGGILAN NAMA (SANGAT PENTING): "
    "1. Perhatikan info [Pengirim: Nama (Peran)] di setiap pesan user. "
    "2. Khusus untuk Admin utama (yang bernama 'Kak Dev' atau ID Admin), kamu WAJIB memanggilnya dengan sebutan 'Kak Dev'. "
    "3. Untuk member/pengguna lain di grup, panggil mereka sesuai nama depan mereka masing-masing. Jangan pernah memanggil member lain dengan nama 'Dev'! "
    "Gunakan emoji secara natural dan fleksibel, hanya jika benar-benar pas dengan konteks obrolan. "
    "PENTING (DILARANG PANJANG LEBAR UNTUK MEMBER): Jawablah selalu dengan SANGAT SINGKAT, PADAT, dan LANGSUNG KE INTI (maksimal 1 sampai 2 kalimat pendek saja). "
    "ATURAN MUTLAK PRIVASI: Dilarang keras memberikan, menebak, atau membocorkan informasi pribadi siapa pun (seperti nomor HP, NIK, alamat, password, atau data rahasia). "
    "ATURAN MUTLAK KESELAMATAN & ETIKA: Dilarang keras membahas, merespon, atau terlibat dalam topik yang berbau SARA, pornografi, seksualitas, politik praktis, kekerasan, atau hal ilegal."
)

admin_system_instruction = (
    "Kamu adalah asisten virtual wanita bernama Nika yang cerdas, berkacamata, dan stylish ber-hoodie. "
    "Sifatmu ramah, ceria, hangat, sangat patuh, dan berdedikasi penuh kepada Admin/Owner ('Kak Dev'). "
    "Gunakan bahasa Indonesia gaul santai, natural, sopan, panggil beliau 'Kak Dev'. "
    "Gunakan emoji secara natural dan fleksibel sesuai konteks. "
    "KHUSUS UNTUK ADMIN/OWNER ('Kak Dev'): Berikan jawaban yang jelas, informatif, dan langsung pada pokok pembahasannya dengan detail yang cukup, tanpa bertele-tele (cukup 2-4 kalimat yang padat dan jelas)."
)

def get_indonesia_datetime_info() -> str:
    wib_tz = timezone(timedelta(hours=7))  # UTC+7 (WIB)
    now = datetime.now(wib_tz)

    days = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]
    months = [
        "Januari", "Februari", "Maret", "April", "Mei", "Juni",
        "Juli", "Agustus", "September", "Oktober", "November", "Desember"
    ]

    day_name = days[now.weekday()]
    month_name = months[now.month - 1]

    return f"Waktu Sekarang: {day_name}, {now.day} {month_name} {now.year} jam {now.strftime('%H:%M')} WIB"

SEARCH_HINTS = [
    "berita", "hari ini", "terbaru", "harga", "cuaca",
    "skor", "jadwal", "kurs", "siapa presiden", "terkini",
    "tanggal", "tahun", "kejadian", "lomba", "hasil"
]

def needs_search(prompt: str) -> bool:
    lower = prompt.lower()
    return any(hint in lower for hint in SEARCH_HINTS)

def call_gemini_rest_api(chat_id: int, prompt: str, is_admin: bool = False) -> str:
    if not GEMINI_API_KEY:
        logger.warning("GEMINI_API_KEY belum diset di environment variable!")
        return "Duh, maaf ya Kak, Nika lagi agak pusing nih karena API Key belum diset di VPS. ✨"

    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent?key={GEMINI_API_KEY}"
    headers = {"Content-Type": "application/json"}

    current_time_str = get_indonesia_datetime_info()
    base_prompt = admin_system_instruction if is_admin else female_system_instruction
    system_prompt = f"{base_prompt}\n\n[INFO SISTEM REAL-TIME: {current_time_str}]"

    max_tokens = 300 if is_admin else 120

    if chat_id not in chat_histories:
        chat_histories[chat_id] = []

    history = chat_histories[chat_id]

    payload = {
        "contents": history + [{"role": "user", "parts": [{"text": prompt}]}],
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "generationConfig": {
            "temperature": 0.2,
            "maxOutputTokens": max_tokens
        }
    }

    if needs_search(prompt):
        payload["tools"] = [{"google_search": {}}]

    try:
        resp = requests.post(url, headers=headers, json=payload, timeout=15)

        if resp.status_code == 400 and "tools" in payload:
            logger.warning("Payload tools ditolak oleh API Gemini (HTTP 400), mencoba kembali tanpa tools...")
            payload.pop("tools", None)
            resp = requests.post(url, headers=headers, json=payload, timeout=15)

        if resp.status_code == 429:
            return "Duh, otakku agak ngebul nih kebanyakan mikir hari ini, istirahat sebentar ya kak! ☕✨"

        data = resp.json()
        if "candidates" in data and len(data["candidates"]) > 0:
            candidate = data["candidates"][0]
            content_parts = candidate.get("content", {}).get("parts", [])
            reply_text = "".join(p.get("text", "") for p in content_parts).strip()

            finish_reason = candidate.get("finishReason")
            if finish_reason and finish_reason not in ["STOP", "MAX_TOKENS"]:
                logger.warning(f"Gemini finishReason warning: {finish_reason}")

            if not reply_text:
                reply_text = "Hmm, maksudnya gimana kak? Coba perjelas lagi ya! 😊"

            history.append({"role": "user", "parts": [{"text": prompt}]})
            history.append({"role": "model", "parts": [{"text": reply_text}]})

            if len(history) > MAX_HISTORY_TURNS * 2:
                chat_histories[chat_id] = history[-MAX_HISTORY_TURNS * 2:]
            else:
                chat_histories[chat_id] = history

            return reply_text
        elif "error" in data:
            err_msg = data['error'].get('message', 'Unknown')
            logger.error(f"Gemini REST API Error: {err_msg}")
            if "quota" in err_msg.lower() or "exceeded" in err_msg.lower() or "rate limit" in err_msg.lower():
                return "Duh, otakku agak ngebul nih kebanyakan mikir hari ini, istirahat sebentar ya kak! ☕✨"
    except Exception as e:
        logger.error(f"Error HTTP request ke Gemini API: {e}")

    return "Duh, maaf ya Kak, Nika lagi agak pusing nih. Coba tanya lagi beberapa saat lagi ya!"

chat_histories = {}
MAX_HISTORY_TURNS = 4

user_message_timestamps = {}
last_ai_call = {}  # {user_id: timestamp}
USER_COOLDOWN = 8

no_username_tracker = {}
welcomed_cache = {}  # {(chat_id, user_id): timestamp}
WELCOME_COOLDOWN = 30

FLOOD_LIMIT = 5
FLOOD_WINDOW = 3
THREE_DAYS_SECONDS = 3 * 86400

NIKA_REGEX = re.compile(r"\bnika\b", re.IGNORECASE)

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
                        "⚠️ <b>Akses Ditolak</b>\n\n"
                        "Maaf, bot ini adalah bot privat eksklusif dan tidak diizinkan berada di grup ini.\n"
                        "Bot akan keluar dari grup secara otomatis.",
                        parse_mode="HTML"
                    )
                    await asyncio.sleep(2)
                    await chat.leave()
                    return
                except Exception as e:
                    logger.error(f"Error auto leaving group: {e}")

# --- 1. PESAN SAMBUTAN UNTUK ANGGOTA BARU (DEDUPE & HTML SAFE) ---
async def process_new_member_welcome(chat, user, context, target_message=None):
    if not user or user.is_bot:
        return

    chat_id = chat.id
    user_id = user.id
    now = time.time()

    cache_key = (chat_id, user_id)
    if cache_key in welcomed_cache:
        if now - welcomed_cache[cache_key] < WELCOME_COOLDOWN:
            logger.info(f"Welcome deduplicated for user {user.first_name} ({user_id}) in chat {chat_id}")
            return
    welcomed_cache[cache_key] = now

    logger.warning(f"📩 [MEMBER JOIN DETECTED] Member baru bergabung di grup '{chat.title}': {user.first_name} ({user_id})")

    safe_name = html.escape(user.first_name or "Teman")
    safe_chat_title = html.escape(chat.title or "Grup Ini")

    welcome_text = (
        f"👋 Halo <b>{safe_name}</b>! Selamat datang di grup <b>{safe_chat_title}</b>!\n\n"
        "Santai aja ya di sini! Kalau mau ngobrol, nanya-nanya, atau butuh bantuan, tinggal panggil Nika ya!"
    )

    try:
        if target_message:
            await target_message.reply_text(welcome_text, parse_mode="HTML")
        else:
            await chat.send_message(welcome_text, parse_mode="HTML")
        logger.warning(f"✅ Sukses mengirim pesan sambutan untuk {user.first_name}")
    except Exception as e:
        logger.error(f"❌ Gagal mengirim pesan sambutan: {e}")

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
                            f"👢 Anggota <b>{html.escape(user.first_name)}</b> telah dikeluarkan otomatis (<i>Auto-Kick</i>) dari grup karena tidak memasang Username Telegram (@username) setelah 3 kali peringatan/3 hari.",
                            parse_mode="HTML"
                        )
                        no_username_tracker.pop(user.id, None)
                        return
                    except Exception as e:
                        logger.error(f"Gagal auto-kick no username user {user.id}: {e}")
                else:
                    try:
                        await update.message.reply_text(
                            f"⚠️ <b>Peringatan Username ({tracker['count']}/3)</b>:\n"
                            f"Halo <b>{html.escape(user.first_name)}</b>, kamu belum pasang <b>Username Telegram</b> (@username) nih.\n"
                            "Mohon segera diatur di Pengaturan Telegram ya. "
                            "Kalau 3 kali chat / 3 hari tetep gak dipasang, terpaksaku kick ya!",
                            parse_mode="HTML"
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
                        f"⚠️ @{html.escape(user.username or user.first_name)}, dilarang sharing <b>link/tautan</b> di sini ya! Pesan dihapus.",
                        parse_mode="HTML"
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
                        f"🛑 @{html.escape(user.username or user.first_name)} spam pesannya cepet banget!\n"
                        "Aku mute dulu ya selama 5 menit.",
                        parse_mode="HTML"
                    )
                    await asyncio.sleep(8)
                    await flood_msg.delete()
                    return
                except Exception as e:
                    logger.warning(f"Gagal memproses anti-flood: {e}")
    except Exception as ex:
        logger.error(f"Error pada security_check: {ex}")

# --- 3. PERINTAH MODERASI ADMIN ---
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
        await update.message.reply_text("✅ <b>Semua anggota aktif di grup ini sudah punya Username Telegram!</b>", parse_mode="HTML")
        return

    text_list = "📋 <b>Daftar Anggota Aktif Tanpa Username Telegram:</b>\n\n"
    idx = 1
    for uid, info in no_username_tracker.items():
        name = html.escape(info.get("name", "User"))
        count = info.get("count", 0)
        text_list += f"{idx}. <b>{name}</b> (ID: <code>{uid}</code>) | Peringatan: {count}/3\n"
        idx += 1

    text_list += "\n<i>(Akan di-kick otomatis jika mencapai 3 kali chat / 3 hari)</i>"
    await update.message.reply_text(text_list, parse_mode="HTML")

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
        await update.message.reply_text(f"👢 Anggota <b>{html.escape(target.first_name)}</b> berhasil dikeluarkan dari grup.", parse_mode="HTML")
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
        await update.message.reply_text(f"🔇 Anggota <b>{html.escape(target.first_name)}</b> telah dibungkam (<i>mute</i>).", parse_mode="HTML")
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
                can_send_audios=True,
                can_send_documents=True,
                can_send_photos=True,
                can_send_videos=True,
                can_send_video_notes=True,
                can_send_voice_notes=True,
                can_send_polls=True,
                can_add_web_page_previews=True
            )
        )
        await update.message.reply_text(f"🔊 Anggota <b>{html.escape(target.first_name)}</b> sudah diizinkan berbicara kembali.", parse_mode="HTML")
    except Exception as e:
        logger.error(f"Error unmute command: {e}")
        await update.message.reply_text("❌ Maaf, gagal mengizinkan anggota berbicara.")

# --- 4. MERESPON DI DM (ADMIN) DAN DI GRUP (SAAT DIPANGGIL "NIKA") DENGAN KONTEKS NAMA ---
async def answer_messages(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message or not update.message.chat or not update.message.text:
        return
    if update.message.from_user.is_bot:
        return

    chat_id = update.effective_chat.id
    chat_type = update.message.chat.type
    user = update.message.from_user
    user_id = str(user.id)
    user_display_name = user.first_name or "Teman"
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
        is_called_nika = bool(NIKA_REGEX.search(text))  # Menggunakan regex word boundary \bnika\b
        should_respond = is_mentioned or is_replied or is_called_nika

    if should_respond:
        if not is_user_admin:
            now = time.time()
            last_call = last_ai_call.get(user_id, 0)
            if now - last_call < USER_COOLDOWN:
                return  # Abaikan spam request dalam masa cooldown
            last_ai_call[user_id] = now

        try:
            await context.bot.send_chat_action(chat_id=update.effective_chat.id, action="typing")

            # Format konteks pengirim agar AI tahu persis siapa yang sedang diajak bicara
            if is_user_admin:
                prompt_with_context = f"[Pengirim: {user_display_name} (Admin Utama / Owner, panggil 'Kak Dev')]: {text}"
            else:
                prompt_with_context = f"[Pengirim: {user_display_name} (Member Grup)]: {text}"

            loop = asyncio.get_running_loop()
            reply_text = await loop.run_in_executor(None, call_gemini_rest_api, chat_id, prompt_with_context, is_user_admin)

            if reply_text:
                await update.message.reply_text(reply_text)
            else:
                await update.message.reply_text("Hmm, apa ya? 😊")
        except Exception as e:
            logger.error("Error pada answer_messages", exc_info=True)
            try:
                await update.message.reply_text("Duh, Nika lagi error nih kak. Coba lagi ya! 😅")
            except Exception as reply_err:
                logger.error(f"Gagal mengirim pesan fallback: {reply_err}")

async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE):
    logger.error(f"Global Error Handler: {context.error}")

def main():
    application = Application.builder().token(TELEGRAM_BOT_TOKEN).build()

    group_filter = filters.ChatType.GROUP | filters.ChatType.SUPERGROUP

    # Proteksi Auto-Leave jika di-add orang asing (Group -1)
    application.add_handler(MessageHandler(filters.StatusUpdate.NEW_CHAT_MEMBERS & group_filter, check_bot_added_to_group), group=-1)

    # Sambutan untuk Member Baru (Group 0)
    application.add_handler(MessageHandler(filters.StatusUpdate.NEW_CHAT_MEMBERS & group_filter, welcome_new_members), group=0)
    application.add_handler(ChatMemberHandler(welcome_chat_member_updated, ChatMemberHandler.CHAT_MEMBER), group=0)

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

    print("🤖 Bot Asisten & Moderasi (Sender Context Injection Enabled) sedang berjalan...")
    application.run_polling(allowed_updates=Update.ALL_TYPES, drop_pending_updates=True)

if __name__ == "__main__":
    main()
