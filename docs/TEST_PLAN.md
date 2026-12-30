# Acceptance test plan

## Local tests
- Python unit tests: `python -m unittest discover -s tests -v`
- Example validation: `python orchestrator/rnctl.py validate examples/project`
- Remotion preview: `cd engine/remotion && npm install && npm run studio`
- Render sample: `npm run render:short`

## Media tests
- Inspect MP3 with ffprobe: duration, sample rate, channels, file readability.
- Verify subtitle text against actual voiceover transcript.
- Render sample and inspect first frame, last frame, scene transitions, safe areas, text clipping, audio sync.
- Do not infer exact subtitle timings from script text; use actual audio alignment/transcription.

## Publishing tests (after API setup)
- Upload private/unlisted test item first.
- Confirm title, description, tags, thumbnail/cover, schedule.
- Confirm approval gate blocks unapproved content.
- Simulate timeout and retry; verify no duplicate post.
- Verify platform-specific comment and pin capability separately.
- Confirm mobile notification delivery.
- Confirm analytics import.

## Go-live
Only after all applicable tests pass and user approves. Start with one Long + two Shorts pilot, then ramp up.
