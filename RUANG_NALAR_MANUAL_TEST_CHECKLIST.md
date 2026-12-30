# Manual User Acceptance Test Checklist — RUANG NALAR SYSTEM V3.0

Panduan 12 langkah untuk menguji seluruh alur **RUANG NALAR SYSTEM V3.0** secara mandiri (dapat dioperasikan langsung dari **Android Chrome** maupun desktop browser pada `http://<IP_HOST>:8000`).

> **Prasyarat Keamanan:** Pastikan `RN_PUBLISHING_DRY_RUN=true` dan `RN_ENABLE_LIVE_PUBLISHING=false` di `.env` agar seluruh pengujian tetap aman dan **tidak mengunggah ke akun media sosial publik**.

---

## Persiapan Sesi
- Pastikan `uvicorn backend.app.main:app --host 0.0.0.0 --port 8000` dan `python -m backend.app.worker` berjalan di host.
- Pastikan Anda memiliki 2 file uji di perangkat/HP Android:
  - 1 file MP3 berdurasi 45–60 detik (dibuat manual di Google AI Studio atau MP3 uji).
  - *(Opsional)* 1 file gambar PNG/JPG diagram untuk diuji di Asset Library.

---

## Checklist 12 Langkah User Acceptance Test (UAT)

- [ ] **1. Membuka Dashboard & Login:**
  - Buka `http://<IP_HOST>:8000` di Android Chrome.
  - Verifikasi tampilan login responsif muncul (HTTP 200, bukan 404/503).
  - Login menggunakan akun `owner` dari `.env`.
  - Verifikasi tab **Beranda** menampilkan status FFmpeg (`Siap`), FFprobe (`Siap`), Remotion 2D (`Siap`), Dry-Run Mode (`ON`), dan 7 slot jadwal WIB (`06:00`–`21:00`).

- [ ] **2. Membuat Ide Konten (Content Director):**
  - Buka tab **Director**.
  - Pada kotak **Asisten Ide Topik Offline (Rp0)**, ketik tema (misal: `Mengapa Kita Merasa Bersalah Saat Istirahat`) dan pilih pilar (`Emosi`), lalu ketik/tekan **Generate Blueprint Editorial (Rp0)**.
  - Verifikasi judul, premis, konsep psikologi, cover brief, outline, dan deteksi kemiripan terisi tanpa klaim studi palsu.
  - Tekan **Simpan & Hitung Skor Kebaruan / Duplikasi**.
  - Tambahkan 1 referensi lewat **+ Referensi Riset** lalu klik **Tandai Terverifikasi**.

- [ ] **3. Menghasilkan Script Long:**
  - Pada topik yang baru dibuat, tekan **Buat Proyek Video Panjang (Long)**. Sistem otomatis membuka tab **Produksi**.
  - Tekan **Generate Draft Long (Rp0)** -> verifikasi naskah bahasa Indonesia terstruktur (Hook -> Konteks -> Mekanisme -> Contoh -> Langkah Praktis -> Ajakan Komentar) tersimpan sebagai revisi `v1`.
  - Edit bila perlu, lalu tekan **Simpan Revisi Naskah** dan **Generate Scene Plan 2D**.

- [ ] **4. Menghasilkan Kandidat Shorts (3–5 Kandidat):**
  - Masih di proyek Long pada tab **Produksi**, gulir ke bagian **4. Ekstraktor Shorts dari Video Long** (atau setelah impor audio Long).
  - Tekan **Ekstrak Kandidat Shorts** -> verifikasi muncul 4 kandidat Shorts dengan CTA wajib: *"Pembahasan lengkapnya ada di link pin komentar. Klik link yang sudah kami sematkan di komentar."*
  - Tekan **Jadikan Proyek Short** pada salah satu kandidat (`S1`) dan catat Content ID Short (`..._SHORT`).

- [ ] **5. Mengimpor Voiceover MP3:**
  - Pada proyek Long dan/atau Short, buka bagian **2. Voiceover (Google AI Studio Manual MP3/WAV)**.
  - Pilih file `.mp3` dari galeri/penyimpanan HP Android.
  - Verifikasi detail durasi, sample rate, codec, audio player, waveform peaks, dan status konsistensi naskah muncul. *(Opsional: klik **Normalisasi Audio (FFmpeg)**).*

- [ ] **6. Membuat Subtitle Sesuai Audio Aktual:**
  - Klik **Sinkronisasi Subtitle dari Audio Aktual**.
  - Verifikasi status alignment menjadi `ENERGY_ALIGNED` dan pratinjau format `.srt` muncul sesuai timestamp audio aktual.

- [ ] **7. Menghasilkan MP4 Landscape (16:9 • 1920x1080 @ 30fps):**
  - Pilih proyek **Long** di tab **Produksi**.
  - Pastikan Scene Plan 2D sudah dibuat sesudah upload audio (klik ulang **Generate Scene Plan 2D** jika ingin scene mengikuti durasi MP3 baru).
  - *(Opsional)* Tautkan 1 aset visual dari Asset Library lewat **Tautkan Aset ke Scene**.
  - Klik **Render Video MP4 Sekarang** (atau **Antrekan Worker**).
  - Verifikasi status render mencapai `SUCCEEDED (100%)` dan video 16:9 dapat diputar di browser. *(Catatan: untuk video 10+ menit di PC CPU rendah, gunakan worker latar belakang dan pantau progres secara berkala.)*

- [ ] **8. Menghasilkan MP4 Portrait (9:16 • 1080x1920 @ 30fps):**
  - Pilih proyek **Short** (`..._SHORT`) di tab **Produksi**.
  - Unggah MP3 Short (45–60 detik) -> Sinkronisasi Subtitle -> **Generate Scene Plan 2D** -> **Render Video MP4 Sekarang**.
  - Verifikasi video vertikal 9:16 muncul dengan CTA dan subtitle di area aman mobile.

- [ ] **9. Menjalankan QC Otomatis:**
  - Klik **Generate Metadata & Cover PNG** untuk menghasilkan metadata 4 platform (YouTube, Instagram, Facebook, TikTok) + cover PNG.
  - Klik **Jalankan QC Gate**.
  - Verifikasi daftar cek Content, Audio, Video (resolusi, aspect ratio, FPS, codec H.264/AAC, integritas decode, black frames), Metadata, dan Publishing Eligibility muncul.
  - Jika status `WARNING` (misal referensi tambahan belum lengkap), verifikasi Approval tertahan lalu klik **Konfirmasi Warning**.

- [ ] **10. Melakukan Human Approval & Menguji Approval Lock:**
  - Tekan **Ke Approval** (tab **Approval**).
  - Tinjau video player, hasil QC, dan metadata 4 platform.
  - Isi catatan reviewer dan tekan **APPROVE VERSI INI** -> verifikasi status berubah menjadi `APPROVED` dengan `approved_version_hash` tercatat.
  - *(Uji keamanan opsional)* Kembali ke **Produksi**, ubah judul metadata YouTube lalu simpan -> verifikasi di **Approval** status otomatis di-invalidasi kembali menjadi `AWAITING_APPROVAL`. Lakukan QC & Approve ulang.

- [ ] **11. Melakukan Publishing DRY-RUN:**
  - Buka tab **Jadwal & Publish**.
  - Pastikan checkbox **Mode DRY-RUN (Tidak mengirim permintaan publikasi eksternal)** **TERCENTANG**.
  - Pilih konten `APPROVED` -> klik **Jadwalkan ke 4 Platform**.
  - Pada **Antrean Publikasi**, klik **Jalankan Sekarang** pada satu/semua job.
  - Verifikasi status job menjadi `DRY_RUN_OK (DRY-RUN)` dan muncul **Tugas Manual** (`PIN_COMMENT`, `SET_RELATED_VIDEO`, `POST_STORY_POLL`, `VERIFY_PRIVACY_VISIBILITY`).

- [ ] **12. Melihat Status, Analitik & Laporan:**
  - Buka tab **Analitik**.
  - Verifikasi distribusi pipeline, pemisahan tegas `Views Asli` vs `Data Simulasi / DRY-RUN`, tabel perbandingan 4 platform, laporan harian/mingguan, dan log notifikasi internal tampil lengkap.
  - Tambahkan 1 snapshot observasi percobaan (`SIMULATED_DRY_RUN`) dan pastikan metrik tersebut **tidak tercampur** ke kolom `Views Asli`.
  - Buka tab **Admin** -> klik **Buat Backup Sekarang** -> klik **Verifikasi** -> pastikan backup lolos SHA-256 checksum.
