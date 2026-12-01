"""Restore the latest trusted checkpoint, including reruns. Never replace lost history silently."""

import argparse
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlencode

WORKFLOW = "phase-1b.yml"
ARTIFACT = "phase-1b-state"


def api(path):
    return json.loads(subprocess.check_output(["gh", "api", path], text=True))


def pages(path, field):
    for page in range(1, 101):
        rows = api(f"{path}&page={page}&per_page=100")[field]
        yield from rows
        if len(rows) < 100:
            return
    raise ValueError("History listing limit reached")


def verify(path):
    with sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True) as db:
        if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise ValueError("Invalid SQLite checkpoint")
        if not db.execute("SELECT 1 FROM measurements LIMIT 1").fetchone():
            raise ValueError("Checkpoint contains no measurements")
        db.execute("SELECT guid FROM feed_members LIMIT 1")
        return {
            str(json.loads(r[0]).get("automation_run"))
            for r in db.execute("SELECT summary FROM measurements")
        }


def restore(repo, branch, folder):
    base = f"repos/{repo}/actions"
    workflow_id = api(f"{base}/workflows/{WORKFLOW}")["id"]

    def trusted(run):
        return (
            run["workflow_id"] == workflow_id
            and run["event"] in ("schedule", "workflow_dispatch")
            and run["head_branch"] == branch
            and (run.get("head_repository") or {}).get("full_name") == repo
        )

    successful = set()
    for event in ("schedule", "workflow_dispatch"):
        query = urlencode({"branch": branch, "event": event, "status": "success"})
        path = f"{base}/workflows/{workflow_id}/runs?{query}"
        successful.update(str(r["id"]) for r in pages(path, "workflow_runs") if trusted(r))
    # GitHub returns newly created artifacts first. An old run can create a newer checkpoint on retry.
    for artifact in pages(f"{base}/artifacts?", "artifacts"):
        origin = artifact.get("workflow_run") or {}
        name = artifact["name"]
        if (
            not re.fullmatch(rf"{ARTIFACT}-{origin.get('id')}-[0-9]+", name)
            or origin.get("head_branch") != branch
            or origin.get("repository_id") != origin.get("head_repository_id")
        ):
            continue
        run = api(f"{base}/runs/{origin['id']}")
        if not trusted(run):
            continue
        if artifact["expired"]:
            raise ValueError("Latest checkpoint expired. Restore the archived measurement history.")
        subprocess.run(
            [
                "gh",
                "run",
                "download",
                str(run["id"]),
                "--repo",
                repo,
                "--name",
                name,
                "--dir",
                str(folder),
            ],
            check=True,
        )
        stored = verify(folder / "monitor.sqlite")
        if successful - stored:
            raise ValueError("Checkpoint omits successful runs. Restore the complete history.")
        digest = None
        if (folder / "monitor.sqlite").is_file():
            with open(folder / "monitor.sqlite", "rb") as f:
                digest = hashlib.file_digest(f, "sha256").hexdigest()
        # Provenance of the trusted checkpoint, e.g. for a production baseline.
        return {
            "artifact": name,
            "artifact_id": artifact.get("id"),
            "artifact_created_at": artifact.get("created_at"),
            "workflow": WORKFLOW,
            "run_id": run["id"],
            "run_attempt": int(name.rsplit("-", 1)[1]),
            "run_event": run["event"],
            "head_branch": run["head_branch"],
            "head_sha": run.get("head_sha"),
            "sha256": digest,
            "measurement_runs": len(stored),
        }
    if successful:
        raise ValueError("Successful measurement exists but its checkpoint is missing")
    print("First measurement on the default branch")
    return None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--provenance", type=Path, help="Write the checkpoint's provenance as JSON")
    args = parser.parse_args(argv)
    found = restore(os.environ["GITHUB_REPOSITORY"], os.environ["DEFAULT_BRANCH"], args.folder)
    if args.provenance:
        if not found:
            raise SystemExit("No trusted checkpoint exists on the default branch")
        args.provenance.write_text(json.dumps(found, indent=2) + "\n")


if __name__ == "__main__":
    main()
