# RUANG NALAR SYSTEM V3.1 — PANDUAN PENGGUNA ANDROID

Panduan praktis pengoperasian harian **RUANG NALAR SYSTEM V3.1** dari browser **Chrome Android** (`ruangnalar.id` — **2D faceless motion graphics**, palet Navy `#10182B`, Teal `#174C50`, Ivory `#F3EBDD`, Amber `#F2B65D`).

---

## 1. Peta Navigasi Layar HP Android

Di layar ponsel, seluruh menu tertata pada **Bottom Navigation (5 tombol utama)** di bagian bawah layar:
1. **Beranda (`/`):** Ringkasan status harian (Antrean aktif, Menunggu Approval, Terjadwal hari ini, Pemakaian Kuota Bulanan, dan Peringatan Sistem).
2. **Director (`/director`):** Ideasi konten psikologi, riset referensi, scoring novelty/relevansi, deteksi topik duplikat, dan persetujuan topik ke tahap produksi.
3. **Produksi (`/studio`):** Filter daftar **All / Long / Shorts**, penulisan/revisi naskah, Scene Plan 2D JSON, upload MP3 Google AI Studio, subtitle alignment otomatis, Audio Mixing 2-track, dan antre render.
4. **Render (`/renders`):** Pusat pantau **Render Center** (progres persen, mode worker `local` / `cloud_pull` / `github_actions`, tombol **Batal / Cancel**, **Retry**, **Download MP4**, status worker online, serta status **PAUSED_QUOTA**).
5. **Menu (`⋮ Drawer`):** Membuka seluruh halaman lanjutan:
   - **Approval (`/approval`):** Tinjau video, cek hasil QC, dan putuskan **Approve / Reject / Request Revision**.
   - **Jadwal & Publish (`/publish`):** Slot harian `Asia/Jakarta` (`06:00`, `07:00`, `10:00`, `13:00`, `16:00`, `17:00`, `21:00`), mode **DRY-RUN**, serta daftar **Tugas Manual** (komentar pin & ide IG Story Poll).
   - **Aset (`/assets`):** Pustaka gambar vektor/PNG, MP3, musik latar, scan missing file, dan unduh file.
   - **Analitik (`/analytics`):** Pemisahan metrik `REAL_OBSERVED` vs `SIMULATED_DRY_RUN` & laporan harian/mingguan.
   - **Admin & Kuota (`/admin`):** Manajemen user RBAC (`owner`/`admin`/`editor`/`viewer`), pengaturan batas kuota, Katalog Cloud Rp0, integrasi, serta Backup & Restore.

---

## 2. Alur Kerja Harian Produksi (Long + Shorts dari Android)

### Tahap 1 — Content Director (Memilih Ide Evidence-Informed)
1. Buka tab **Director**.
2. Gunakan **Saran Ide Topik Rp0** atau isi topik manual -> lengkapi premis, konsep psikologi, serta referensi riset (tandai status verifikasi referensi secara jujur; jangan mengarang DOI/studi).
3. Ketuk **Promosikan ke Produksi** untuk menciptakan proyek Long (`16:9`) beserta `content_id` terpusat.

### Tahap 2 — Naskah & Scene Plan Long Video
1. Masuk tab **Produksi** -> pilih proyek Long -> buka editor naskah atau ketuk **Generate Draft Naskah**.
2. Pastikan akhir naskah Long mengajak audiens berdiskusi di kolom komentar.
3. Ketuk **Generate Scene Plan** untuk menghasilkan rencana adegan 2D JSON (diagram, teks animasi, metafora visual, tanpa karakter Nara 3D).

### Tahap 3 — Voiceover MP3 (Google AI Studio Manual) & Audio Mixing
1. Buat file voiceover `.mp3` di Google AI Studio dari tab browser terpisah dan simpan ke HP.
2. Di panel **Audio & Subtitle** pada tab **Produksi**, unggah file `.mp3` dari HP (maksimal `50 MB`). Sistem memeriksa durasi `ffprobe` & integritas file.
3. Ketuk **Align Subtitle** untuk menyinkronkan waktu subtitle dengan pola jeda suara aktual (`ENERGY_ALIGNED` via FFmpeg `silencedetect`).
4. *(Opsional)* Unggah musik latar di tab **Aset**, pilih pada **Audio Mixing** (`BG Music Asset`), atur **Voice Gain** (`0.0–2.0`, default `1.0`) dan **BG Music Gain** (`0.0–1.0`, default `0.18`), lalu tekan **Simpan Audio Mix**.

### Tahap 4 — Ekstraksi Shorts (3–5 Kandidat)
1. Setelah audio Long terunggah dan scene terukur, buka sub-panel **Ekstraksi Shorts** pada item Long tersebut.
2. Sistem menyusun 3–5 kandidat segmen (`Hook 0–3s -> Context 3–12s -> Core 12–48s -> CTA`, total `45–60s`) dengan stempel waktu dari audio/scene nyata.
3. Pilih kandidat dan ketuk **Promosikan Jadi Shorts (`9:16`)**. Pastikan CTA akhir Shorts berisi teks wajib persis:
   > *“Pembahasan lengkapnya ada di link pin komentar. Klik link yang sudah kami sematkan di komentar.”*

### Tahap 5 — Cloud/Worker Render Center (`Render`)
1. Pada tab **Produksi** atau tab **Render**, pilih mode worker:
   - `local` — dikerjakan background worker pada mesin host/PC Anda.
   - `cloud_pull` — ditarik oleh worker remote (PC rumah atau VM gratis via `cloud_worker.py`).
   - `github_actions` — memicu workflow `.github/workflows/cloud-render-worker.yml` (butuh konfigurasi GitHub Secrets).
2. Ketuk **Antrekan Render**. Pantau progres persen di tab **Render**.
3. Gunakan tombol **Cancel** untuk menghentikan render yang sedang berjalan/antre, **Retry** jika gagal (maksimal sesuai `render_max_attempts`, default `2`), atau **Download MP4** untuk menguji hasil video langsung di pemutar Android.

### Tahap 6 — QC Otomatis & Human Approval Lock
1. Di halaman **Approval** (via tombol **Menu**), jalankan **Jalankan QC**.
2. Jika ada **FAIL** (misal subtitle keluar batas aman, MP4 tidak valid, aset hilang, atau CTA Shorts salah), tombol **Approve** dikunci oleh backend. Perbaiki dulu isu tersebut hingga bebas `FAIL`.
3. Putar/tinjau MP4 dan metadata per platform (`YouTube`, `Instagram`, `Facebook`, `TikTok`), lalu ketuk **Approve Versi Ini**.
4. **Penting:** Jika Anda mengubah naskah, aset, audio mix, atau metadata *setelah* Approve, sistem membatalkan status `APPROVED` secara otomatis (`version hash mismatch`) dan mewajibkan Approval ulang.

### Tahap 7 — Penjadwalan & Publishing (`DRY-RUN`)
1. Buka **Jadwal & Publish** melalui **Menu**.
2. Tetapkan slot waktu `Asia/Jakarta` dan jalankan dalam mode **DRY-RUN** untuk menguji payload tanpa mengunggah apa pun ke media sosial nyata.
3. Periksa panel **Tugas Manual** di bagian bawah halaman untuk menyalin teks **Pinned Comment**, catatan **Related Video**, dan ide **Instagram Story Poll** saat publikasi sesungguhnya dilakukan nanti.

---

## 3. Penanganan Cepat Saat Kuota Penuh (`PAUSED_QUOTA`)

Jika panel atas di **Render Center** atau **Admin** menampilkan peringatan kuota habis / status **`PAUSED_QUOTA`**:
1. Sistem menghentikan job render baru agar biaya tetap **Rp0**.
2. Buka **Aset** -> hapus file hasil render lama yang sudah diarsipkan ke Google Drive, atau buka **Admin -> Kuota** untuk meninjau pemakaian menit render bulan ini.
3. Setelah ruang/kuota aman atau periode bulan berganti, tekan **Pulihkan Kuota (Resume)** di **Admin** dan tekan **Retry** pada job di **Render Center**.
