from __future__ import annotations
import logging
import asyncio
import time
import json
import os
import requests
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    filters,
    ContextTypes,
)
from playwright.async_api import async_playwright

# Konfigurasi logging (Diatur ke WARNING agar terminal bersih)
logging.basicConfig(format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.WARNING)
logger = logging.getLogger(__name__)

# Konfigurasi Default & Concurrency Limit (Mendukung multi-user massal secara paralel)
DEFAULT_PHONE = "085883614276"
DEFAULT_ICCID = "0598"
MAX_CONCURRENT_CHECKS = 20
check_semaphore = asyncio.Semaphore(MAX_CONCURRENT_CHECKS)

# 🔗 URL WEB APP GOOGLE APPS SCRIPT ANDA
GAS_WEB_APP_URL = "https://script.google.com/macros/s/AKfycbxxSt8_CxPwNXHJAQc-bSLRU9beN0kxwBG99L3BpZOYY84Qx2sv_QCB_xskgLgJpxbN/exec"

# 👑 TELEGRAM USER ID ADMIN
ADMIN_TELEGRAM_ID = "8626840335"

USER_DEVICES_FILE = "user_devices.json"

# 🚀 CACHE VERIFIKASI DEVICE
device_cache = {}
CACHE_TTL = 300  # 5 menit

# ⚡ PERSISTENT BROWSER INSTANCE (Singleton Warm-up)
_playwright_instance = None
_browser_instance = None
_browser_lock = asyncio.Lock()

async def get_browser():
    global _playwright_instance, _browser_instance
    async with _browser_lock:
        if _browser_instance is None:
            try:
                _playwright_instance = await async_playwright().start()
                _browser_instance = await _playwright_instance.chromium.launch(
                    headless=True,
                    args=['--no-sandbox', '--disable-setuid-sandbox', '--disable-dev-shm-usage', '--disable-gpu']
                )
                logger.info("Persistent Chromium browser instance berhasil diinisialisasi (Warm Singleton).")
            except Exception as e:
                logger.error(f"Gagal menginisialisasi persistent browser: {e}")
        return _browser_instance

def load_user_devices():
    if os.path.exists(USER_DEVICES_FILE):
        try:
            with open(USER_DEVICES_FILE, "r") as f:
                content = f.read().strip()
                if not content:
                    return {"telegram_to_device": {}, "device_to_telegram": {}}
                data = json.loads(content)
                if isinstance(data, dict) and "telegram_to_device" not in data:
                    t2d = data
                    d2t = {str(v).lower(): str(k) for k, v in t2d.items()}
                    return {"telegram_to_device": t2d, "device_to_telegram": d2t}
                return data
        except Exception as e:
            logger.error(f"Error loading user devices: {e}")
            return {"telegram_to_device": {}, "device_to_telegram": {}}
    return {"telegram_to_device": {}, "device_to_telegram": {}}

def save_user_devices(t2d, d2t):
    try:
        with open(USER_DEVICES_FILE, "w") as f:
            json.dump({"telegram_to_device": t2d, "device_to_telegram": d2t}, f, indent=4)
    except Exception as e:
        logger.error(f"Error saving user devices: {e}")

db_devices = load_user_devices()
telegram_to_device = db_devices.get("telegram_to_device", {})
device_to_telegram = db_devices.get("device_to_telegram", {})

def validate_nik(nik: str) -> bool:
    """Validasi format NIK sesuai ketentuan Kependudukan Indonesia"""
    if not nik.isdigit():
        return False
    if len(nik) != 16:
        return False
    if nik[0] == '0' or nik[1] == '0':
        return False
    if nik[6] in ['8', '9']:
        return False
    if nik[8] not in ['0', '1']:
        return False
    if nik[12:] == "0000":
        return False
    return True

def verify_device_id(device_id: str, force_check: bool = False) -> tuple[bool, str]:
    """Mengecek status Device ID ke Google Apps Script Web App dengan sistem Cache"""
    dev_lower = device_id.strip().lower()
    now = time.time()

    if not force_check and dev_lower in device_cache:
        cached = device_cache[dev_lower]
        if now - cached["timestamp"] < CACHE_TTL:
            return cached["valid"], cached["msg"]

    if not GAS_WEB_APP_URL or GAS_WEB_APP_URL == "YOUR_GAS_WEB_APP_URL_HERE":
        return False, "Sistem lisensi belum dikonfigurasi."

    try:
        url = f"{GAS_WEB_APP_URL}?id={device_id.strip()}"
        resp = requests.get(url, timeout=7)
        text = resp.text.strip()

        valid = False
        msg = ""
        if text.startswith("VAL-"):
            parts = text.split("|")
            expired_str = parts[1] if len(parts) > 1 else "Aktif"
            valid, msg = True, expired_str
        elif text == "BLOCKED":
            valid, msg = False, "Device ID ini berstatus CLOSE (Diblokir)."
        elif text == "EXPIRED":
            valid, msg = False, "Masa aktif Device ID ini sudah EXPIRED (Kedaluwarsa)."
        else:
            valid, msg = False, "Device ID tidak terdaftar di sistem."

        device_cache[dev_lower] = {"timestamp": now, "valid": valid, "msg": msg}
        return valid, msg

    except Exception as e:
        logger.error(f"Error verifying device ID: {e}")
        if dev_lower in device_cache:
            return device_cache[dev_lower]["valid"], device_cache[dev_lower]["msg"]
        return False, "Gagal terhubung ke server lisensi. Silakan coba beberapa saat lagi."

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.effective_user.id)
    if user_id in telegram_to_device:
        dev_id = telegram_to_device[user_id]
        valid, msg = verify_device_id(dev_id)
        if valid:
            await update.message.reply_text(
                "🤖 *Selamat datang kembali di NikQBot* 🚀\n\n"
                f"✅ Device ID Anda terdaftar (`{dev_id}`).\n"
                f"⏳ Masa Aktif Lisensi: `{msg}`\n\n"
                "📌 *Panduan Penggunaan:*\n"
                "• Kirimkan **NIK (16 digit)** langsung ke chat, atau gunakan perintah `/cek <nik>`.\n\n"
                "📋 *Daftar Perintah:*\n"
                "• `/cek <nik>` - Mengecek status NIK\n"
                "• `/myid` - Melihat ID Telegram Anda\n\n"
                "⚡ *Bot siap digunakan!*",
                parse_mode="Markdown"
            )
            return
        else:
            dev_lower = dev_id.lower()
            if dev_lower in device_to_telegram:
                del device_to_telegram[dev_lower]
            del telegram_to_device[user_id]
            save_user_devices(telegram_to_device, device_to_telegram)

    await update.message.reply_text(
        "🤖 *Selamat datang di NikQBot* 🚀\n\n"
        "Bot eksklusif untuk mengecek status registrasi NIK di IOH.\n\n"
        "📌 *Panduan Penggunaan:*\n"
        "1️⃣ *Verifikasi Akses*: Kirimkan **Device ID** Anda untuk mengaktifkan akses (1-Device-1-Telegram).\n"
        "2️⃣ *Pengecekan NIK*: Setelah terverifikasi, kirimkan **NIK (16 digit)** langsung ke chat.\n\n"
        "📋 *Daftar Perintah:*\n"
        "• `/start` - Menampilkan menu utama / intro\n"
        "• `/cek <nik>` - Mengecek status NIK\n"
        "• `/myid` - Melihat ID Telegram Anda\n\n"
        "⚡ *Fitur*: Cek cepat, aman, dan anti-sharing.\n\n"
        "👇 *Silakan kirimkan Device ID Anda untuk mulai:*",
        parse_mode="Markdown"
    )

async def check_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.effective_user.id)
    if user_id not in telegram_to_device:
        await update.message.reply_text("⚠️ Anda belum mendaftarkan Device ID. Silakan kirimkan Device ID Anda terlebih dahulu.")
        return

    dev_id = telegram_to_device[user_id]
    valid, msg = verify_device_id(dev_id)
    if not valid:
        dev_lower = dev_id.lower()
        if dev_lower in device_to_telegram:
            del device_to_telegram[dev_lower]
        del telegram_to_device[user_id]
        save_user_devices(telegram_to_device, device_to_telegram)
        await update.message.reply_text(f"❌ Akses ditolak: {msg}")
        return

    args = context.args
    if not args:
        await update.message.reply_text("⚠️ Harap sertakan NIK yang ingin dicek.", parse_mode="Markdown")
        return

    nik = args[0].strip()
    if not validate_nik(nik):
        await update.message.reply_text("❌ Kombinasi NIK tidak valid.", parse_mode="Markdown")
        return

    await process_nik_check(update, nik)

async def myid_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Command bagi user untuk mengecek ID Telegram mereka sendiri"""
    user = update.effective_user
    await update.message.reply_text(
        f"👤 *Informasi Akun Telegram Anda*\n\n"
        f"• Nama: {user.full_name}\n"
        f"• Username: @{user.username if user.username else '-'}\n"
        f"• Telegram User ID: `{user.id}`",
        parse_mode="Markdown"
    )

async def reset_device_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Admin command untuk mereset binding Device ID yang salah akun"""
    user_id = str(update.effective_user.id)
    if ADMIN_TELEGRAM_ID == "YOUR_ADMIN_TELEGRAM_ID_HERE" or user_id != ADMIN_TELEGRAM_ID:
        await update.message.reply_text("⛔ Anda tidak memiliki akses untuk perintah ini.")
        return

    args = context.args
    if not args:
        await update.message.reply_text("⚠️ Format salah.\nGunakan: `/resetdevice <device_id>`", parse_mode="Markdown")
        return

    target_device = args[0].strip().lower()

    global telegram_to_device, device_to_telegram
    if target_device in device_to_telegram:
        old_user_id = device_to_telegram[target_device]
        if old_user_id in telegram_to_device:
            del telegram_to_device[old_user_id]
        del device_to_telegram[target_device]
        save_user_devices(telegram_to_device, device_to_telegram)
        if target_device in device_cache:
            del device_cache[target_device]

        await update.message.reply_text(
            f"✅ *Reset Device Berhasil*\n\n"
            f"Device ID: `{target_device}`\n"
            f"Berhasil dilepas dari akun Telegram: `{old_user_id}`.\n"
            "Sekarang device tersebut dapat didaftarkan ke akun Telegram yang baru.",
            parse_mode="Markdown"
        )
    else:
        await update.message.reply_text(f"⚠️ Device ID `{target_device}` tidak ditemukan dalam daftar terikat.", parse_mode="Markdown")

async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.effective_user.id)
    text = update.message.text.strip()

    # Jika user belum verifikasi Device ID
    if user_id not in telegram_to_device:
        dev_id_input = text.strip()
        dev_lower = dev_id_input.lower()

        if dev_lower in device_to_telegram and device_to_telegram[dev_lower] != user_id:
            await update.message.reply_text(
                "❌ *Akses Ditolak*\n\n"
                "Device ID ini sudah terdaftar di akun Telegram lain!\n"
                "1 Device ID hanya dapat digunakan oleh 1 akun Telegram.\n\n"
                "*(Jika Kamu salah akun, silakan minta Admin untuk mereset.)*",
                parse_mode="Markdown"
            )
            return

        valid, info = verify_device_id(dev_id_input, force_check=True)
        if valid:
            telegram_to_device[user_id] = dev_id_input
            device_to_telegram[dev_lower] = user_id
            save_user_devices(telegram_to_device, device_to_telegram)

            await update.message.reply_text(
                f"✅ *Verifikasi Berhasil!*\n\n"
                f"Device ID: `{dev_id_input}`\n"
                f"Masa Aktif: `{info}`\n\n"
                "Silakan kirimkan NIK untuk mengecek.",
                parse_mode="Markdown"
            )
        else:
            await update.message.reply_text(
                f"❌ *Verifikasi Gagal*\n\n{info}",
                parse_mode="Markdown"
            )
        return

    dev_id = telegram_to_device[user_id]
    cached_valid = True
    if dev_id.lower() in device_cache:
        cached_valid = device_cache[dev_id.lower()]["valid"]

    if not cached_valid:
        await update.message.reply_text("❌ Akses Anda telah dicabut atau kedaluwarsa. Silakan hubungi admin.")
        return

    # Jika pesan adalah NIK
    if any(char.isdigit() for char in text):
        nik = "".join(filter(str.isdigit, text))
        if not validate_nik(nik):
            await update.message.reply_text("❌ Kombinasi NIK tidak valid.", parse_mode="Markdown")
            return

        await process_nik_check(update, nik)
    else:
        await update.message.reply_text("Silakan kirimkan NIK yang ingin dicek.")

async def process_nik_check(update: Update, nik: str):
    msg = await update.message.reply_text(
        f"⏳ Memproses pengecekan NIK `{nik}`...\nMohon tunggu...",
        parse_mode="Markdown"
    )

    async with check_semaphore:
        result_message = await check_ioh_registration_with_retry(DEFAULT_PHONE, DEFAULT_ICCID, nik)

    await msg.edit_text(result_message, parse_mode="Markdown")

async def check_ioh_registration_with_retry(phone: str, iccid: str, nik: str, retries: int = 3) -> str:
    for attempt in range(1, retries + 1):
        try:
            return await check_ioh_registration(phone, iccid, nik)
        except Exception as e:
            logger.warning(f"Percobaan ke-{attempt} gagal untuk NIK {nik}: {e}")
            if attempt == retries:
                return f"⚠️ Gagal memproses pengecekan setelah {retries} kali percobaan karena gangguan jaringan / server IOH sibuk."
            await asyncio.sleep(2 * attempt)

async def check_ioh_registration(phone: str, iccid: str, nik: str) -> str:
    browser = await get_browser()
    if not browser:
        raise Exception("Browser instance tidak tersedia.")

    context = await browser.new_context()
    page = await context.new_page()
    try:
        await page.route("**/*", lambda route: route.abort() if route.request.resource_type in ["image", "media", "font"] else route.continue_())

        await page.goto("https://registrasi.ioh.co.id/daftar", timeout=30000, wait_until="domcontentloaded")

        await page.click("#msisdn-input")
        await page.type("#msisdn-input", phone, delay=20)
        await asyncio.sleep(0.3)

        await page.click("button:has-text('4 Digit Akhir ICCID')")
        await asyncio.sleep(0.5)

        await page.click("input[type='tel']")
        await page.type("input[type='tel']", iccid, delay=20)
        await asyncio.sleep(0.3)

        await page.click("button:has-text('Lanjut')")
        await asyncio.sleep(1.5)

        nik_input = page.locator("input[placeholder*='NIK'], input[type='tel']").last
        await nik_input.click()
        await nik_input.type(nik, delay=20)

        await nik_input.evaluate("el => { el.dispatchEvent(new Event('input', { bubbles: true })); el.dispatchEvent(new Event('change', { bubbles: true })); el.blur(); }")
        await asyncio.sleep(0.5)

        next_btn = page.locator("button:has-text('Lanjut')").last
        await next_btn.wait_for(state="visible", timeout=10000)
        await next_btn.click()
        await asyncio.sleep(3)

        url = page.url
        text_snippet = await page.inner_text("body")

        if "telah mencapai batas" in text_snippet.lower() or "batas registrasi" in text_snippet.lower() or "membatalkan registrasi" in text_snippet.lower() or "maksimal" in text_snippet.lower() or "3 kali" in text_snippet.lower():
            return f"❌ *NIK Sudah Terpakai 3 Kali*\n\nNIK: `{nik}`\nStatus: NIK sudah mencapai batas maksimal registrasi."
        elif "wajah" in text_snippet.lower() or "biometrik" in text_snippet.lower() or "liveness" in text_snippet.lower() or "vida" in url.lower() or "langkah 4" in text_snippet.lower() or "langkah 5" in text_snippet.lower():
            return f"✅ *NIK Bisa Dipakai Registrasi!*\n\nNIK: `{nik}`\nStatus: Valid dan belum mencapai batas maksimal registrasi."
        elif "tidak valid" in text_snippet.lower() or "salah" in text_snippet.lower() or "format" in text_snippet.lower():
            return f"❌ *NIK Tidak Valid*\n\nNIK: `{nik}`\nStatus: NIK tidak valid / format salah."
        else:
            clean_snippet = text_snippet[:200].replace("_", " ").replace("*", " ").replace("`", " ")
            return f"ℹ️ *Hasil Pengecekan NIK*\n\nNIK: `{nik}`\nInformasi Web: {clean_snippet}..."

    except Exception as e:
        logger.error(f"Error during automation: {e}")
        raise e
    finally:
        await context.close()

async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE):
    logger.error(f"Update {update} khusus error_handler: {context.error}")
    if isinstance(update, Update) and update.effective_message:
        await update.effective_message.reply_text(
            "⚠️ Terjadi gangguan internal pada bot. Silakan coba beberapa saat lagi.")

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

def main():
    TOKEN = "9105646262:AAFuc9L_R0HDQsMAoi3bs-um9_tqO_YYm0I"

    application = Application.builder().token(TOKEN).build()

    group_filter = filters.ChatType.GROUP | filters.ChatType.SUPERGROUP
    application.add_handler(MessageHandler(filters.StatusUpdate.NEW_CHAT_MEMBERS & group_filter, check_bot_added_to_group), group=-1)

    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("cek", check_command))
    application.add_handler(CommandHandler("myid", myid_command))
    application.add_handler(CommandHandler("resetdevice", reset_device_command))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))
    application.add_error_handler(error_handler)

    print("🤖 Bot Telegram (Clean & Stable) sedang berjalan...")
    application.run_polling(allowed_updates=Update.ALL_TYPES, drop_pending_updates=True)

if __name__ == "__main__":
    main()
