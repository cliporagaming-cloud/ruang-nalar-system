# Technical Render & Quality Control

## Format
Default:
- 9:16: 1080×1920;
- 16:9: 1920×1080;
- 1:1: 1080×1080;
- 30 fps CFR;
- MP4, H.264 + AAC bila didukung.

Sesuaikan bila tool membatasi output atau pengguna menentukan spesifikasi lain.

## Durasi
Durasi ditentukan oleh brief/platform dan audio aktual. Tidak ada batas universal 60 detik pada V3.0. Jika platform/tool memiliki limit, patuhi limit itu dan beri tahu pengguna sebelum render. Jangan memotong atau mempercepat voiceover tanpa persetujuan.

## Deterministic rendering
Jika memakai frame-based render:
- render setiap frame dari fungsi waktu `t`, tanpa state tersembunyi;
- gunakan seed tetap untuk elemen acak;
- jumlah frame harus konsisten dengan durasi dan fps;
- frame terakhir harus berisi ending yang disengaja;
- gunakan easing dan timeline data.

## FFmpeg verification (jika tersedia)
Periksa:
- container duration;
- codec video/audio;
- width/height;
- frame rate;
- jumlah frame bila tersedia;
- file dapat dibuka/diputar;
- audio tidak kosong/terpotong.

Contoh:
```bash
ffprobe -v error -show_entries format=duration:stream=codec_type,codec_name,width,height,r_frame_rate,avg_frame_rate,nb_frames -of default=nw=1 output.mp4
ffprobe -v error -count_frames -select_streams v:0 -show_entries stream=nb_read_frames -of csv=p=0 output.mp4
```

## Visual QC
Periksa frame awal, akhir, dan titik pergantian scene:
- ejaan dan keterbacaan;
- safe area;
- elemen tidak bertabrakan/terpotong;
- konsistensi warna/font;
- relevansi visual;
- tidak ada frame hitam atau freeze yang tidak disengaja;
- transisi tidak menutupi isi.

## Audio QC
Jika tool tersedia:
- dengarkan/analisis voiceover dan mix;
- cek clipping, noise, silence yang tidak disengaja;
- voiceover dominan;
- musik/SFX tidak mengganggu;
- audio berakhir dengan rapi.

Jangan klaim telah mendengarkan jika hanya menjalankan analisis waveform/metadata.

## Perbaikan
Jika satu scene salah, perbaiki scene tersebut dan render ulang bagian yang diperlukan bila pipeline memungkinkan. Jangan regenerasi keseluruhan video tanpa alasan.
