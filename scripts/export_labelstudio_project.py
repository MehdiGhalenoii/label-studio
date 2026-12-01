#!/usr/bin/env python3
"""Export a Label Studio project to a JSON file another project can import.

The JSON is the same snapshot Label Studio's Export button produces: every
task, including tasks with no annotations, plus annotations and predictions.
Import that file in the target project after pasting in the saved labeling
config.

Files hosted on the Label Studio server (uploads and local-file links) are
downloaded next to the JSON. The JSON itself keeps the original URLs, which
is what the Import dialog expects.

Usage:
    set LABEL_STUDIO_API_KEY=your-token
    python scripts/export_labelstudio_project.py --list
    python scripts/export_labelstudio_project.py --project-id 12
    python scripts/export_labelstudio_project.py --all

Create the token in Label Studio: Account & Settings -> Access Token.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

DEFAULT_URL = "https://labelstudio-sg-da.ml.abramad.com"
POLL_SECONDS = 3
EXPORT_TIMEOUT_SECONDS = 60 * 60


class ApiError(RuntimeError):
    def __init__(self, status: int, url: str, body: str):
        super().__init__(f"HTTP {status} for {url}: {body[:500]}")
        self.status = status
        self.url = url
        self.body = body


def auth_headers(token: str) -> dict[str, str]:
    # JWT access tokens use Bearer. Legacy API keys use Token.
    # X-Api-Key lets a current server pick the right scheme itself.
    scheme = "Bearer" if token.count(".") == 2 else "Token"
    return {
        "Authorization": f"{scheme} {token}",
        "X-Api-Key": token,
        "Accept": "application/json",
    }


def request(
    url: str,
    token: str,
    method: str = "GET",
    payload: dict | None = None,
    timeout: float | None = 120,
    accept: str = "application/json",
) -> tuple[int, str, bytes]:
    headers = auth_headers(token)
    headers["Accept"] = accept
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ssl.create_default_context()) as response:
            body = response.read()
            return response.status, response.headers.get("Content-Type", ""), body
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        raise ApiError(exc.code, url, raw) from exc


def request_json(url: str, token: str, method: str = "GET", payload: dict | None = None, timeout: float | None = 120):
    status, _, body = request(url, token, method=method, payload=payload, timeout=timeout)
    if not body:
        return status, None
    return status, json.loads(body.decode("utf-8"))


def api_url(base: str, path: str) -> str:
    return base.rstrip("/") + "/" + path.lstrip("/")


def list_projects(base: str, token: str) -> list[dict]:
    projects: list[dict] = []
    url = api_url(base, "/api/projects/?page_size=100")
    while url:
        _, page = request_json(url, token)
        if isinstance(page, list):
            return page
        projects.extend(page.get("results", []))
        url = page.get("next")
    return projects


def get_project(base: str, token: str, project_id: int) -> dict:
    _, project = request_json(api_url(base, f"/api/projects/{project_id}"), token)
    return project


def create_snapshot(base: str, token: str, project_id: int) -> dict:
    payload = {
        "title": f"full-export-{project_id}",
        "task_filter_options": {"only_with_annotations": False},
        "annotation_filter_options": {"usual": True, "ground_truth": True, "skipped": True},
        "serialization_options": {
            "drafts": {"only_id": False},
            "predictions": {"only_id": False},
            "annotations__completed_by": {"only_id": False},
        },
    }
    url = api_url(base, f"/api/projects/{project_id}/exports/")
    try:
        _, snapshot = request_json(url, token, method="POST", payload=payload)
        return snapshot
    except ApiError as exc:
        if exc.status not in (400, 404):
            raise
        # Older servers reject the filter body or do not have snapshot export.
        if exc.status == 400:
            _, snapshot = request_json(url, token, method="POST", payload={})
            return snapshot
        raise


def wait_for_snapshot(base: str, token: str, project_id: int, export_id: int) -> dict:
    url = api_url(base, f"/api/projects/{project_id}/exports/{export_id}")
    deadline = time.time() + EXPORT_TIMEOUT_SECONDS
    while True:
        _, snapshot = request_json(url, token)
        status = snapshot.get("status")
        print(f"  export {export_id}: {status}", flush=True)
        if status == "completed":
            return snapshot
        if status == "failed":
            raise RuntimeError(f"Export {export_id} failed: {json.dumps(snapshot)[:500]}")
        if time.time() > deadline:
            raise TimeoutError(f"Export {export_id} did not finish within {EXPORT_TIMEOUT_SECONDS} seconds")
        time.sleep(POLL_SECONDS)


def download_snapshot(base: str, token: str, project_id: int, export_id: int, dest: Path) -> None:
    url = api_url(base, f"/api/projects/{project_id}/exports/{export_id}/download?exportType=JSON")
    _, content_type, body = request(url, token, timeout=None, accept="application/json, application/octet-stream, */*")
    if "json" not in content_type and not body.lstrip().startswith((b"[", b"{")):
        raise RuntimeError(f"Download was not JSON ({content_type}): {body[:200]!r}")
    dest.write_bytes(body)


def download_sync_export(base: str, token: str, project_id: int, dest: Path) -> None:
    query = urllib.parse.urlencode(
        {
            "exportType": "JSON",
            "download_all_tasks": "true",
            "download_resources": "false",
        }
    )
    url = api_url(base, f"/api/projects/{project_id}/export?{query}")
    _, content_type, body = request(url, token, timeout=None, accept="application/json, */*")
    if "json" not in content_type and not body.lstrip().startswith((b"[", b"{")):
        raise RuntimeError(f"Sync export was not JSON ({content_type}): {body[:200]!r}")
    dest.write_bytes(body)


def safe_name(value: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\s]+', "-", value).strip(".-")
    return cleaned[:80] or "project"


def iter_http_urls(value):
    if isinstance(value, str):
        if value.startswith(("http://", "https://")):
            yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from iter_http_urls(item)
    elif isinstance(value, list):
        for item in value:
            yield from iter_http_urls(item)


def file_name_from_url(url: str, index: int) -> str:
    path = urllib.parse.urlparse(url).path
    name = urllib.parse.unquote(Path(path).name) or f"file-{index}"
    name = re.sub(r'[<>:"/\\|?*]+', "_", name)
    return f"{index:05d}-{name}"[:180]


def download_task_files(tasks, token: str, dest_dir: Path, host: str) -> tuple[int, int]:
    """Download task-data URLs that point at this Label Studio host."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    seen: set[str] = set()
    saved = 0
    failed = 0
    index = 0
    for task in tasks:
        data = task.get("data") if isinstance(task, dict) else None
        if not isinstance(data, dict):
            continue
        for url in iter_http_urls(data):
            if url in seen:
                continue
            seen.add(url)
            parsed = urllib.parse.urlparse(url)
            if parsed.hostname != host:
                continue
            index += 1
            target = dest_dir / file_name_from_url(url, index)
            try:
                _, _, body = request(url, token, timeout=None, accept="*/*")
            except (ApiError, urllib.error.URLError, TimeoutError, OSError) as exc:
                failed += 1
                print(f"  skipped {url}: {exc}", flush=True)
                continue
            target.write_bytes(body)
            saved += 1
            print(f"  saved {target.name}", flush=True)
    return saved, failed


def export_project(base: str, token: str, project_id: int, out_dir: Path, download_files: bool) -> Path:
    project = get_project(base, token, project_id)
    title = project.get("title") or f"project-{project_id}"
    stem = f"{safe_name(title)}-{project_id}"
    out_dir.mkdir(parents=True, exist_ok=True)

    config_path = out_dir / f"{stem}.label_config.xml"
    config_path.write_text(project.get("label_config") or "", encoding="utf-8")

    json_path = out_dir / f"{stem}.json"
    print(f"Exporting project {project_id} ({title})", flush=True)
    try:
        snapshot = create_snapshot(base, token, project_id)
        export_id = snapshot["id"]
        wait_for_snapshot(base, token, project_id, export_id)
        download_snapshot(base, token, project_id, export_id, json_path)
    except ApiError as exc:
        if exc.status != 404:
            raise
        print("  snapshot export is unavailable, using the direct export endpoint", flush=True)
        download_sync_export(base, token, project_id, json_path)

    tasks = json.loads(json_path.read_text(encoding="utf-8"))
    task_count = len(tasks) if isinstance(tasks, list) else 0
    print(f"  wrote {json_path} ({task_count} tasks)", flush=True)
    print(f"  wrote {config_path}", flush=True)

    if download_files and isinstance(tasks, list):
        host = urllib.parse.urlparse(base).hostname
        saved, failed = download_task_files(tasks, token, out_dir / f"{stem}-files", host)
        print(f"  downloaded {saved} file(s) from {host}; {failed} failed", flush=True)

    return json_path


def main() -> int:
    parser = argparse.ArgumentParser(description="Export Label Studio projects to importable JSON.")
    parser.add_argument("--url", default=os.environ.get("LABEL_STUDIO_URL", DEFAULT_URL))
    parser.add_argument("--token", default=os.environ.get("LABEL_STUDIO_API_KEY", "d9583781161bdec8771e9956835c2a3edfd0dc97"))
    parser.add_argument("--project-id", type=int, action="append", dest="project_ids")
    parser.add_argument("--all", action="store_true", help="Export every project visible to this token.")
    parser.add_argument("--list", action="store_true", help="Print projects and exit.")
    parser.add_argument("--out", default="labelstudio-export", help="Directory for the export files.")
    parser.add_argument(
        "--skip-files",
        action="store_true",
        help="Do not download media stored on the Label Studio host.",
    )
    args = parser.parse_args()

    if not args.token:
        print("Set LABEL_STUDIO_API_KEY or pass --token.", file=sys.stderr)
        return 2

    if args.list or (not args.all and not args.project_ids):
        for project in list_projects(args.url, args.token):
            print(f"{project.get('id')}\t{project.get('task_number', '?')} tasks\t{project.get('title')}")
        if not args.list:
            print("\nPass --project-id ID or --all to export.", file=sys.stderr)
            return 2
        return 0

    if args.all:
        project_ids = [project["id"] for project in list_projects(args.url, args.token)]
    else:
        project_ids = args.project_ids

    out_dir = Path(args.out)
    for project_id in project_ids:
        export_project(args.url, args.token, project_id, out_dir, download_files=not args.skip_files)

    print()
    print("Import steps on the other Label Studio:")
    print("  1. Create a project and paste the .label_config.xml contents into Labeling Setup.")
    print("  2. Open Import and upload the matching .json file.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except ApiError as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1)
