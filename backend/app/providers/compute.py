from __future__ import annotations

from typing import Any

import httpx

from ..config import Settings


class GitHubActionsDispatcher:
    """Optional Rp0 GitHub Actions workflow_dispatch trigger for cloud Remotion rendering."""

    def __init__(self, settings: Settings, client: httpx.Client | None = None) -> None:
        self.settings = settings
        self._client = client

    def is_configured(self) -> bool:
        return bool(
            self.settings.github_actions_repo.strip()
            and self.settings.github_actions_workflow.strip()
            and self.settings.github_actions_token.strip()
        )

    def dispatch_render(self, job_id: int, backend_public_url: str = "") -> dict[str, Any]:
        if not self.is_configured():
            return {
                "dispatched": False,
                "status": "NOT_CONFIGURED",
                "message": "GitHub Actions dispatch belum dikonfigurasi; gunakan worker polling atau isi RN_GITHUB_ACTIONS_*.",
            }
        owner_repo = self.settings.github_actions_repo.strip()
        wf = self.settings.github_actions_workflow.strip()
        url = f"https://api.github.com/repos/{owner_repo}/actions/workflows/{wf}/dispatches"
        headers = {
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {self.settings.github_actions_token.strip()}",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        payload = {
            "ref": self.settings.github_actions_ref or "main",
            "inputs": {
                "render_job_id": str(job_id),
                "backend_url": backend_public_url.strip(),
            },
        }
        if self._client is not None:
            resp = self._client.post(url, headers=headers, json=payload, timeout=15.0)
        else:
            with httpx.Client(timeout=15.0) as cl:
                resp = cl.post(url, headers=headers, json=payload)
        if resp.status_code in {201, 204}:
            return {
                "dispatched": True,
                "status": "DISPATCHED",
                "workflow": wf,
                "repo": owner_repo,
                "render_job_id": job_id,
            }
        return {
            "dispatched": False,
            "status": f"HTTP_{resp.status_code}",
            "message": resp.text[:240],
        }
