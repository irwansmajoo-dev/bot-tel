#!/bin/bash
echo "🔄 Memulai pembaruan bot dari GitHub..."

# 1. Amankan perubahan lokal & Tarik kode terbaru dari GitHub
git stash
git pull origin main

# 2. Aktifkan Virtual Environment (atau buat baru jika belum ada)
if [ -d "venv" ]; then
    source venv/bin/activate
else
    echo "📦 Membuat Virtual Environment (venv) baru..."
    python3 -m venv venv
    source venv/bin/activate
    pip install --upgrade pip
fi

# 3. Perbarui pustaka Python
echo "📥 Memperbarui pustaka Python..."
pip install python-telegram-bot playwright requests Pillow flask

# 4. Matikan semua proses bot milik user saat ini (tanpa izin root)
echo "🛑 Menghentikan proses bot lama..."
pkill -u $USER -f python
pkill -u $USER -f run_all.py
sleep 2

# 5. Jalankan kembali master runner di latar belakang (24/7)
echo "🚀 Menjalankan ulang bot di latar belakang..."
nohup python3 run_all.py > master.log 2>&1 &

echo "--------------------------------------------------------"
echo "🎉 Pembaruan Selesai! Bot Anda kini sudah diperbarui & aktif."
echo "📋 Untuk memantau log secara real-time, ketik: tail -f master.log"
echo "--------------------------------------------------------"
