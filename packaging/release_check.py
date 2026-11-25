#!/usr/bin/env python3
"""
Pre-flight readiness checker for Resonance superproject & submodules.

Helps verify local ("dirty") repository state, relative .gitmodules URLs,
submodule gitlink alignment, unpushed commits, and target GitHub organization
remotes before pushing or tagging a release.
"""
import argparse
import configparser
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

REPO_ROOT = Path(__file__).resolve().parents[1]
TARGET_ORG = "resonance-agentic-soundboard"
EXPECTED_SUBMODULES = {
    "modules/bot": "../bot.git",
    "modules/soundboard": "../soundboard.git",
    "modules/agent": "../agent.git",
    "modules/videology": "../videology.git",
}


@dataclass
class RepoReport:
    name: str
    path: Path
    exists: bool = True
    is_git: bool = True
    remote_url: str = ""
    branch: str = ""
    head_sha: str = ""
    dirty_files: List[str] = field(default_factory=list)
    unpushed_commits: int = 0
    has_upstream: bool = True
    issues: List[str] = field(default_factory=list)


def _run_git(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        check=False,
    )


def parse_gitmodules(gitmodules_path: Path) -> Dict[str, str]:
    """Return mapping of submodule path -> url from .gitmodules."""
    if not gitmodules_path.is_file():
        return {}
    parser = configparser.ConfigParser()
    parser.read(gitmodules_path, encoding="utf-8")
    result: Dict[str, str] = {}
    for section in parser.sections():
        if section.startswith('submodule "'):
            sub_path = parser.get(section, "path", fallback="").strip()
            sub_url = parser.get(section, "url", fallback="").strip()
            if sub_path:
                result[sub_path] = sub_url
    return result


def allowed_submodule_urls(sub_path: str, relative_url: str) -> tuple[str, ...]:
    repo_name = Path(sub_path).name
    return (
        relative_url,
        f"https://github.com/{TARGET_ORG}/{repo_name}",
        f"https://github.com/{TARGET_ORG}/{repo_name}.git",
    )


def validate_gitmodules(gitmodules_path: Path) -> List[str]:
    """Validate that all expected submodules exist and use relative or canonical org URLs."""
    errors: List[str] = []
    entries = parse_gitmodules(gitmodules_path)
    if not entries:
        return [f"Missing or empty .gitmodules at {gitmodules_path}"]
    for sub_path, expected_url in EXPECTED_SUBMODULES.items():
        actual_url = entries.get(sub_path)
        allowed = allowed_submodule_urls(sub_path, expected_url)
        if actual_url is None:
            errors.append(f".gitmodules is missing submodule '{sub_path}'")
        elif actual_url not in allowed:
            errors.append(
                f".gitmodules '{sub_path}' uses '{actual_url}' (expected '{expected_url}' or canonical org URL)"
            )
    return errors


def inspect_repo(name: str, repo_dir: Path, *, expected_org: str = TARGET_ORG) -> RepoReport:
    report = RepoReport(name=name, path=repo_dir)
    if not repo_dir.exists():
        report.exists = False
        report.is_git = False
        report.issues.append("Directory does not exist")
        return report

    inside = _run_git(repo_dir, "rev-parse", "--is-inside-work-tree")
    if inside.returncode != 0 or inside.stdout.strip() != "true":
        report.is_git = False
        report.issues.append("Not initialized as a git repository")
        return report

    remote = _run_git(repo_dir, "remote", "get-url", "origin")
    report.remote_url = remote.stdout.strip() if remote.returncode == 0 else ""
    if not report.remote_url:
        report.issues.append("No 'origin' remote configured")
    elif expected_org and expected_org not in report.remote_url:
        report.issues.append(f"Origin remote does not point to '{expected_org}': {report.remote_url}")

    branch = _run_git(repo_dir, "symbolic-ref", "--short", "HEAD")
    report.branch = branch.stdout.strip() if branch.returncode == 0 else "(detached)"

    head = _run_git(repo_dir, "rev-parse", "--short", "HEAD")
    report.head_sha = head.stdout.strip() if head.returncode == 0 else ""

    status = _run_git(repo_dir, "status", "--porcelain")
    if status.returncode == 0 and status.stdout.strip():
        report.dirty_files = [line for line in status.stdout.splitlines() if line.strip()]
        report.issues.append(f"{len(report.dirty_files)} uncommitted/untracked path(s)")

    upstream = _run_git(repo_dir, "rev-list", "--count", "@{u}..HEAD")
    if upstream.returncode == 0:
        try:
            report.unpushed_commits = int(upstream.stdout.strip() or "0")
        except ValueError:
            report.unpushed_commits = 0
        if report.unpushed_commits > 0:
            report.issues.append(f"{report.unpushed_commits} unpushed commit(s) ahead of upstream")
    else:
        report.has_upstream = False

    return report


def check_submodule_gitlinks(root_dir: Path) -> List[str]:
    """Ensure the superproject index/HEAD matches each submodule's checked-out commit."""
    res = _run_git(root_dir, "submodule", "status")
    if res.returncode != 0:
        return []
    issues: List[str] = []
    for line in res.stdout.splitlines():
        if not line:
            continue
        marker = line[0]
        parts = line[1:].strip().split()
        sub_path = parts[1] if len(parts) >= 2 else line.strip()
        if marker == "-":
            issues.append(f"Submodule '{sub_path}' is not initialized (run: git submodule update --init --recursive)")
        elif marker == "+":
            issues.append(f"Submodule '{sub_path}' checked-out HEAD differs from committed superproject pointer (stage & commit submodule pointer)")
        elif marker == "U":
            issues.append(f"Submodule '{sub_path}' has merge conflicts")
    return issues


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Check superproject & submodule readiness before pushing/tagging a Resonance release."
    )
    parser.add_argument("--org", default=TARGET_ORG, help=f"Expected GitHub organization (default: {TARGET_ORG})")
    parser.add_argument("--tag", default="", help="Optional release tag (e.g. v1.3.0) to check against resonance.__version__")
    parser.add_argument("--sync", action="store_true", help="Run 'git submodule sync --recursive' before checking")
    parser.add_argument("--allow-old-remote", action="store_true", help="Do not fail if origin remote has not yet switched to --org")
    args = parser.parse_args(argv)

    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))
    from resonance import __version__

    if args.sync:
        print("[sync] Running: git submodule sync --recursive")
        sync_res = _run_git(REPO_ROOT, "submodule", "sync", "--recursive")
        if sync_res.returncode != 0:
            print(f"[sync] Warning: {sync_res.stderr.strip()}")

    blockers: List[str] = []
    warnings: List[str] = []

    gm_errors = validate_gitmodules(REPO_ROOT / ".gitmodules")
    blockers.extend(gm_errors)

    if args.tag:
        clean_tag = args.tag[1:] if args.tag.startswith(("v", "V")) else args.tag
        if clean_tag != __version__:
            warnings.append(
                f"Tag version '{clean_tag}' differs from resonance.__version__ ('{__version__}'); "
                "CI will stamp the tag version dynamically on build artifacts."
            )

    reports = [inspect_repo("resonance (root)", REPO_ROOT, expected_org=args.org)]
    for sub_path in EXPECTED_SUBMODULES:
        reports.append(inspect_repo(sub_path, REPO_ROOT / sub_path, expected_org=args.org))

    for rep in reports:
        print(f"\n== {rep.name} ==")
        print(f"  branch : {rep.branch or '-'} @ {rep.head_sha or '-'}")
        print(f"  origin : {rep.remote_url or '(none)'}")
        if rep.dirty_files:
            print(f"  dirty  : {len(rep.dirty_files)} path(s)")
        if rep.unpushed_commits:
            print(f"  ahead  : {rep.unpushed_commits} commit(s)")
        for issue in rep.issues:
            if args.allow_old_remote and "Origin remote does not point" in issue:
                warnings.append(f"{rep.name}: {issue}")
                print(f"  [WARN] {issue}")
            else:
                blockers.append(f"{rep.name}: {issue}")
                print(f"  [FAIL] {issue}")
        if not rep.issues:
            print("  [OK] Clean and synced")

    for gl_issue in check_submodule_gitlinks(REPO_ROOT):
        blockers.append(gl_issue)
        print(f"\n[FAIL] {gl_issue}")

    if warnings:
        print("\nWarnings:")
        for w in warnings:
            print(f"  - {w}")

    if blockers:
        print(f"\nResult: {len(blockers)} blocker(s) found. Commit/push submodules before pushing tags.")
        return 1

    print("\nResult: Ready to push and tag release!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
