# Long → Shorts Handoff Contract

Akun Long dan Shorts terpisah. Pertukaran dilakukan dengan mengirimkan file hasil produksi; tidak perlu membagikan login, token, atau percakapan antar akun.

## Required files
- `shorts_handoff.json`
- `shorts_handoff.md`
- Optional: `long_master.mp4` atau file sumber/clip jika ukuran dan hak akses memungkinkan.
- `long_metadata.md`

## JSON structure
```json
{
  "schema_version": "1.0",
  "project_id": "NAF-YYYYMMDD-SLUG",
  "long_channel": "Clipor",
  "long_title": "",
  "long_url_or_video_id": null,
  "topic": "",
  "audience": "",
  "key_promise": "",
  "research_notes": [],
  "character_assets": ["NARA"],
  "voice_profile": "Alam",
  "short_candidates": [
    {
      "candidate_id": "S1",
      "source_start": "00:00:00",
      "source_end": "00:01:00",
      "hook": "",
      "context": "",
      "main_point": "",
      "payoff": "",
      "cta": "Tonton video lengkapnya di channel/profil.",
      "visual_notes": "",
      "reason_to_select": ""
    }
  ],
  "rights_notes": [],
  "qc_status": "PASS|FAIL|PENDING"
}
```

## Rules
- Timestamp harus berasal dari timeline video final atau editor decision list yang diverifikasi.
- Jika timestamp belum tersedia, isi null dan tandai `PENDING`; jangan mengarang.
- Long account tidak perlu mengakses akun Shorts.
- Shorts account tidak perlu mengetahui token atau akun Long.
- Link video utama dapat ditambahkan setelah video dipublikasikan.
