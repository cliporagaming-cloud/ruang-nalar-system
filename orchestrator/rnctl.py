from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

from qc_checks import (
    MANDATORY_SHORTS_CTA,
    check_legacy_exclusions,
    probe_media,
    validate_scene_plan_semantics,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
SCHEMAS_DIR = REPO_ROOT / "schemas"


def _load_json(path: Path) -> tuple[Any | None, str | None]:
    if not path.exists():
        return None, f"Missing required file: {path.name}"
    try:
        return json.loads(path.read_text(encoding="utf-8")), None
    except Exception as exc:
        return None, f"Invalid JSON in {path.name}: {exc}"


def _validate_schema(data: Any, schema_filename: str, label: str) -> list[str]:
    schema_path = SCHEMAS_DIR / schema_filename
    if not schema_path.exists():
        return [f"Schema file not found: {schema_path}"]
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema)
    errs = []
    for err in sorted(validator.iter_errors(data), key=lambda e: list(e.path)):
        loc = ".".join(str(p) for p in err.path) or "<root>"
        errs.append(f"{label} schema error at {loc}: {err.message}")
    return errs


def validate_project(project_dir: Path) -> tuple[list[str], list[str]]:
    """Validate a RUANG NALAR project directory without crashing on missing inputs."""
    errors: list[str] = []
    warnings: list[str] = []

    project_dir = Path(project_dir)
    if not project_dir.exists() or not project_dir.is_dir():
        return [f"Project directory does not exist: {project_dir}"], warnings

    project_data, err = _load_json(project_dir / "project.json")
    if err or project_data is None:
        errors.append(err or "Missing required file: project.json")
        return errors, warnings

    errors.extend(_validate_schema(project_data, "project.schema.json", "project.json"))
    errors.extend(check_legacy_exclusions(project_data, "project.json"))

    # Voiceover check
    vo_rel = project_data.get("voiceover_path") or "voiceover.mp3"
    vo_path = project_dir / vo_rel
    if not vo_path.exists():
        errors.append(f"Missing voiceover audio file: {vo_rel}")
    else:
        probe = probe_media(vo_path, REPO_ROOT)
        if not probe.ok:
            errors.append(f"Voiceover probe failed for {vo_rel}: {probe.error}")
        elif not probe.has_audio:
            errors.append(f"Voiceover file has no audio stream: {vo_rel}")

    # Scene plan check
    sp_rel = project_data.get("scene_plan_path") or "scene_plan.json"
    sp_data, sp_err = _load_json(project_dir / sp_rel)
    if sp_err or sp_data is None:
        errors.append(sp_err or f"Missing scene plan: {sp_rel}")
    else:
        errors.extend(_validate_schema(sp_data, "scene-plan.schema.json", sp_rel))
        sp_errs, sp_warns = validate_scene_plan_semantics(sp_data)
        errors.extend(sp_errs)
        warnings.extend(sp_warns)
        errors.extend(check_legacy_exclusions(sp_data, sp_rel))

        # Check voiceover duration alignment when probed
        if vo_path.exists():
            probe = probe_media(vo_path, REPO_ROOT)
            if probe.ok and probe.duration_seconds is not None:
                sp_dur = sp_data.get("duration_seconds")
                if isinstance(sp_dur, (int, float)) and abs(probe.duration_seconds - float(sp_dur)) > 1.5:
                    warnings.append(
                        f"Scene plan duration ({sp_dur}s) differs from measured audio ({probe.duration_seconds:.2f}s)"
                    )

    # Metadata check
    meta_rel = project_data.get("metadata_path") or "publishing_metadata.json"
    meta_data, meta_err = _load_json(project_dir / meta_rel)
    if meta_err or meta_data is None:
        errors.append(meta_err or f"Missing metadata file: {meta_rel}")
    else:
        errors.extend(_validate_schema(meta_data, "publishing-metadata.schema.json", meta_rel))
        errors.extend(check_legacy_exclusions(meta_data, meta_rel))
        if project_data.get("format") == "short":
            if meta_data.get("cta") != MANDATORY_SHORTS_CTA:
                errors.append("Short metadata CTA does not match mandatory RUANG NALAR CTA text")
            if not project_data.get("parent_long_id"):
                warnings.append("Short project missing parent_long_id")

    # Optional handoff check
    handoff_rel = project_data.get("handoff_path")
    if handoff_rel:
        h_path = project_dir / handoff_rel
        if h_path.exists():
            h_data, h_err = _load_json(h_path)
            if h_err or h_data is None:
                errors.append(h_err or f"Invalid handoff file: {handoff_rel}")
            else:
                errors.extend(_validate_schema(h_data, "handoff.schema.json", handoff_rel))
        else:
            warnings.append(f"Referenced handoff file not found: {handoff_rel}")

    # Subtitles check
    sub_rel = project_data.get("subtitles_path")
    if sub_rel and not (project_dir / sub_rel).exists():
        warnings.append(f"Referenced subtitles file not found: {sub_rel}")

    # Approval lock safety notice
    if project_data.get("approval_status") == "APPROVED" and errors:
        errors.append("Project cannot remain APPROVED while validation errors exist")

    return errors, warnings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="rnctl", description="RUANG NALAR local validator and QC CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_val = sub.add_parser("validate", help="Validate a project folder")
    p_val.add_argument("project_dir", type=Path)

    p_probe = sub.add_parser("probe", help="Inspect audio/video file via ffprobe/ffmpeg")
    p_probe.add_argument("media_path", type=Path)

    p_schemas = sub.add_parser("schema-check", help="Validate all JSON schemas in schemas/")

    args = parser.parse_args(argv)

    if args.command == "validate":
        errors, warnings = validate_project(args.project_dir)
        print(f"Project: {args.project_dir}")
        for w in warnings:
            print(f"[WARNING] {w}")
        for e in errors:
            print(f"[ERROR] {e}")
        print(f"Result: {'PASS' if not errors else 'FAIL'} ({len(errors)} errors, {len(warnings)} warnings)")
        return 0 if not errors else 1

    if args.command == "probe":
        res = probe_media(args.media_path, REPO_ROOT)
        print(json.dumps(res.__dict__, indent=2))
        return 0 if res.ok else 1

    if args.command == "schema-check":
        for p in sorted(SCHEMAS_DIR.glob("*.json")):
            schema = json.loads(p.read_text(encoding="utf-8"))
            Draft202012Validator.check_schema(schema)
            print(f"Schema valid: {p.name}")
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
