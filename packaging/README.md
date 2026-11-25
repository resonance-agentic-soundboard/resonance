# Resonance Packaging, CI/CD & Release Guide

Everything maintainers need to know about building Resonance locally, preparing a dirty repo + submodules for the `resonance-agentic-soundboard` organization move, and publishing automated cross-platform GitHub Releases.

---

## 1. Automated Build Matrix (`.github/workflows/build.yml`)

Every push to `main` / `master`, pull request, `v*` tag, or manual `workflow_dispatch` runs:

1. **Docker Source Check (`ubuntu-latest`)**
   - Runs `docker compose --profile test run --rm --build test-runner` across `resonance`, `bot`, `agent`, and `videology`.
2. **4-Target Native Package Matrix**
   - **Linux `x64`** (`ubuntu-latest`):
     - `Resonance-<ver>-linux-x64-portable.tar.gz`
     - `resonance_<ver>_amd64.deb`
     - `resonance-server-<ver>-linux-x64.tar.gz`
     - `resonance-server_<ver>_amd64.deb`
   - **Windows `x64`** (`windows-latest`):
     - `Resonance-<ver>-windows-x64-portable.zip`
     - `Resonance-<ver>-windows-x64-setup.exe` (Inno Setup)
     - `resonance-server-<ver>-windows-x64.zip`
   - **macOS `arm64` Apple Silicon** (`macos-latest`):
     - `Resonance-<ver>-macos-arm64.dmg`
     - `resonance-server-<ver>-macos-arm64.tar.gz`
   - **macOS `x64` Intel** (`macos-15-intel`):
     - `Resonance-<ver>-macos-x64.dmg`
     - `resonance-server-<ver>-macos-x64.tar.gz`
3. **GitHub Release Publishing** (runs on `v*` tags or manual dispatch with `create_release=true`)
   - Collects all 4 OS artifact bundles, generates `SHA256SUMS.txt`, auto-generates release notes, and attaches everything to the GitHub Release.
   - Any tag containing a hyphen (for example `v1.4.0-rc1` or `v1.4.0-beta.1`) is automatically marked as a **Pre-release**.

> **macOS Intel Runner Deprecation Note**: GitHub retired `macos-13` in late 2025 and provides `macos-15-intel` as the transitional Intel (`x86_64`) runner until Fall 2027. No changes are needed now, though Intel macOS builds will eventually need to be retired or run on self-hosted hardware when GitHub retires `macos-15-intel`.

---

## 2. Submodules & Moving to `resonance-agentic-soundboard`

### Why `.gitmodules` Uses Relative URLs

`.gitmodules` defines the four module repos using relative sibling paths:

- `modules/bot` → `../bot.git`
- `modules/soundboard` → `../soundboard.git`
- `modules/agent` → `../agent.git`
- `modules/videology` → `../videology.git`

Because they are relative to the superproject's `origin`, the exact same `.gitmodules` works:
- Across forks, mirrors, or organization moves targeting `https://github.com/resonance-agentic-soundboard/resonance`
- Over **HTTPS** (used by GitHub Actions) and over **SSH** (used by local developer clones)

### Private Repos Before Going Public (`SUBMODULE_TOKEN`)

While the superproject and module repos are still private, GitHub Actions' default `GITHUB_TOKEN` only has access to the repository running the workflow—it cannot clone sibling private submodule repos.

`.github/workflows/build.yml` checks out submodules using:

```yaml
token: ${{ secrets.SUBMODULE_TOKEN || github.token }}
```

**Before making the repositories public:**
1. Create a GitHub Fine-Grained Personal Access Token (scoped to the `resonance-agentic-soundboard` organization, or all five repositories: `resonance`, `bot`, `soundboard`, `agent`, `videology`) with **Repository permissions → Contents: Read-only** (and **Metadata: Read-only**).
2. Add it as an **Organization Secret** (or Repository Secret on `resonance`) named `SUBMODULE_TOKEN`.
3. If a workflow fails at `Verify submodule checkouts`, it means `SUBMODULE_TOKEN` is missing, expired, or lacks read access to one of the four module repos.

**Once all five repositories are public:**
- `SUBMODULE_TOKEN` is no longer required—you can delete the secret (or leave it unset) and the workflow automatically falls back to `github.token`.

---

## 3. Preparing a Dirty Repo & Submodules for CI / Release

GitHub Actions only builds **committed** files and **committed submodule pointers** (`gitlink` entries). Uncommitted local edits ("dirty" files) in either `resonance` or `modules/*` are never seen by CI.

Use the included pre-flight checker before pushing or tagging:

```bash
# 1. Sync local .git/config with relative .gitmodules URLs and inspect state
#    (add --allow-old-remote if testing before switching origin to resonance-agentic-soundboard)
python packaging/release_check.py --sync --allow-old-remote

# 2. Strict check once remotes point to https://github.com/resonance-agentic-soundboard
python packaging/release_check.py --sync --tag v1.3.0
```

### Recommended Order When Moving & Releasing From a Dirty Local Tree

1. **Commit and push each submodule first** (`modules/bot`, `modules/soundboard`, `modules/agent`, `modules/videology`):
   - Update each submodule's `origin` remote to `resonance-agentic-soundboard/<module>.git` (HTTPS or SSH), commit dirty changes, and push to `main`.
2. **Update the superproject (`resonance`)**:
   - Point `origin` to `resonance-agentic-soundboard/resonance.git`.
   - Run `git submodule sync --recursive` so `.git/config` picks up the relative `../<module>.git` URLs.
   - Stage updated submodule pointers (`git add modules/bot modules/soundboard modules/agent modules/videology`) along with any root changes, commit, and push.
3. **Verify clean state**:
   - Run `python packaging/release_check.py --tag v1.3.0` and confirm `Result: Ready to push and tag release!`.
4. **Cut a release**:
   - Bump `resonance/__init__.py` (`__version__`) if desired, commit/push, then push a matching tag:
     ```bash
     git tag v1.3.0
     git push origin v1.3.0
     ```
   - Alternatively, trigger **Actions → Multi-Target Build & Release → Run workflow** with `create_release: true` and an explicit `version` (e.g. `1.3.0-rc1`) to test a release before pushing a real tag.

---

## 4. Version Propagation & Local Builds

`packaging/build.py` resolves the package version in this order:
1. `--version` CLI flag (leading `v` is stripped automatically, e.g. `v1.4.0` → `1.4.0`)
2. `RESONANCE_VERSION` environment variable
3. `resonance.__version__` in `resonance/__init__.py`

During packaging, the resolved version is stamped dynamically onto:
- Archive and installer filenames (`Resonance-<ver>-...`, `resonance-server-<ver>-...`)
- Linux `.deb` `DEBIAN/control` version (`packaging/linux/build_deb.sh`)
- Windows Inno Setup `/DMyAppVersion=<ver>` (`packaging/windows/installer.iss`)
- Staged macOS `packaging/.staging/Info.plist` (`CFBundleShortVersionString` and `CFBundleVersion`, passed via `RESONANCE_INFO_PLIST`) so `packaging/macos/Info.plist` stays clean in git.

### Building Locally

```bash
pip install -r requirements-desktop.txt pyinstaller

# Build both Desktop App and Server CLI for the current OS
python packaging/build.py --target all --package

# Build only Server CLI with an explicit version
python packaging/build.py --target server --package --version 1.4.0
```

On Windows, run `python packaging/build.py --stage-only --fetch-native` after installing Python dependencies to ensure `ffmpeg.exe`, `ffprobe.exe`, and `libopus-0.dll` (discovered from system PATH or `discord.py[voice]`) are staged into `packaging/.staging/bin/`.

---

## 5. Code Signing & OS Trust Caveats (Open Source Distribution)

- **Unsigned Binaries Today**: The current workflow builds unsigned Windows (`.exe` / `.zip`) and macOS (`.dmg` / `.tar.gz`) binaries.
  - On **Windows**, SmartScreen may warn on first launch until an Authenticode certificate is configured.
  - On **macOS**, Gatekeeper may block unsigned `.app` / `.dmg` downloads from browsers until Apple Developer ID signing + notarization secrets are added (`xcrun notarytool`), or users clear quarantine (`xattr -dr com.apple.quarantine /Applications/Resonance.app`).
- **Integrity Verification**: Every GitHub Release includes `SHA256SUMS.txt` generated across all uploaded artifacts so users can verify downloads immediately.
