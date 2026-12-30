# Free-First Stack & Cost Guardrails

## Default stack
1. Blender — open-source 3D creation/rendering.
2. FFmpeg — open-source video/audio processing.
3. Python — glue scripts and local automation.
4. n8n self-hosted/community — workflow orchestration where practical.
5. Local storage — project files and renders.
6. Claude and ElevenLabs — use only existing access/available free quota; do not assume unlimited free use.

## Important limits
- "Free to install" is not the same as "free to run". GPU compute, electricity, bandwidth, storage, API calls, and cloud hosting can cost money.
- Blender can render locally for no software fee, but performance depends on hardware.
- ElevenLabs usage is quota/plan dependent. Alam is the default; if credits run out, pause. Do not silently switch voice or start a paid plan.
- Meshy and hosted AI video/image services may have free-tier restrictions, queues, watermarks, commercial-use limitations, or paid API access. Do not make them required dependencies for the base workflow.
- Do not create extra accounts to evade quotas or terms. Separate accounts are for workflow separation and independent credentials, not quota circumvention.
- No paid cloud GPU, API billing, subscriptions, trials, or card entry without explicit user approval.

## Free-first production mode
- Build reusable Blender characters and environments once.
- Prefer procedural animation, reusable rigs, camera paths, materials, and scene templates.
- Use AI selectively for ideation and assets, not for every frame.
- Reuse verified voice segments when appropriate; do not regenerate the full narration for Shorts.
- Use local FFmpeg for all final assembly.
- If no local GPU exists, produce script/storyboard/animatic and pause final rendering until a no-cost render environment is confirmed.

## Cost ledger
Record per project:
- tool/service
- free quota used
- API calls
- render time
- storage
- paid cost (must remain zero unless explicitly approved)
- remaining quota (if visible)
