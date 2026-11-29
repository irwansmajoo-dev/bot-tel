import subprocess
import sys
import time
import threading

def run_script(script_name):
    while True:
        print(f"🚀 Memulai {script_name}...")
        try:
            process = subprocess.Popen([sys.executable, script_name])
            process.wait()
        except Exception as e:
            print(f"❌ Error pada {script_name}: {e}")

        print(f"⚠️ {script_name} berhenti. Memulai ulang dalam 5 detik...")
        time.sleep(5)

if __name__ == "__main__":
    print("🤖 Menjalankan Master Runner untuk Bot Cek NIK dan Bot Grup secara bersamaan...")

    # Jalankan bot.py (Cek NIK) di thread terpisah
    t1 = threading.Thread(target=run_script, args=("bot.py",), daemon=True)
    # Jalankan group_bot.py (Moderasi Grup & Nika) di thread terpisah
    t2 = threading.Thread(target=run_script, args=("group_bot.py",), daemon=True)

    t1.start()
    t2.start()

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\n🛑 Menghentikan semua bot...")
        sys.exit(0)
