# StrutsForge — Windows User Guide

Migrate a Struts 1.x app to Spring Boot 4 (Java 21, Jakarta EE, WAR) on Windows.
StrutsForge runs a **deterministic** engine first, then optionally hands unresolved
**gaps** to an AI agent (GitHub Copilot or Claude Code). The deterministic path
needs no AI and no network during the transform.

Commands below use **PowerShell**. (Command Prompt works too; only the env-var and
line-continuation syntax differ.)

> **Two ways to migrate — read this first.**
> - **Fresh copy (default):** the original app is left untouched; a new project is
>   written next to it (`<app>-migrated`) or wherever `--output-dir` points.
> - **Update the same code (`--in-place`):** the app's own directory is migrated in
>   place. StrutsForge auto-commits a git baseline first, so `git reset` reverts it.
>
> Separately, the `--fresh` flag (different thing!) discards StrutsForge's cached
> manifest and re-scans from scratch — it works with either mode above.

---

## 1. Prerequisites

| Tool | Version | Install (winget) |
|---|---|---|
| JDK | 21+ | `winget install EclipseAdoptium.Temurin.21.JDK` |
| Maven | 3.9+ | `winget install Apache.Maven` |
| Git | any recent | `winget install Git.Git` |
| Python | 3.12+ | `winget install Python.Python.3.12` |
| uv | latest | `winget install astral-sh.uv` (or `powershell -c "irm https://astral.sh/uv/install.ps1 \| iex"`) |

Confirm JDK 21 is active (open a fresh terminal after installing):

```powershell
java -version          # should report 21.x
```

If a different JDK is picked up, set `JAVA_HOME` for the session:

```powershell
$env:JAVA_HOME = "C:\Program Files\Eclipse Adoptium\jdk-21"
$env:Path = "$env:JAVA_HOME\bin;$env:Path"
```

---

## 2. One-time setup

Run once after cloning the repo. All commands start from the repo root
(`struts\`).

```powershell
cd strutsforge

# Install the CLI's Python environment
uv sync

# Publish the OpenRewrite recipe JAR to the local Maven repo (~/.m2).
# REQUIRED: the migration resolves the recipe by Maven coordinates, not a file
# path — it will fail without this step.
cd strutsforge-recipes
.\gradlew.bat publishToMavenLocal
cd ..

# Confirm it landed in the local Maven repo
dir "$env:USERPROFILE\.m2\repository\com\strutsforge\strutsforge-recipes" -Recurse -Filter *.jar
```

Then verify the toolchain:

```powershell
uv run strutsforge doctor
```

`doctor` exits `0` when JDK 21, Maven, git, and Python are all present. Exit code
`2` means fix something before continuing.

> All `strutsforge` commands below are run from inside `strutsforge\`. Use
> **absolute paths** for your Struts app and output. (From the repo root you can
> also run `uv run --project strutsforge strutsforge ...` without `cd`.)

---

## 3. Migrate

### Option A — Fresh copy (recommended; original untouched)

```powershell
# Sibling output: creates C:\path\to\struts-app-migrated
uv run strutsforge run C:\path\to\struts-app

# Or choose where the migrated project goes
uv run strutsforge run C:\path\to\struts-app --output-dir C:\path\to\output
```

### Option B — Update the same code (in place)

```powershell
uv run strutsforge run C:\path\to\struts-app --in-place
```

This modifies the app directory itself and **auto-commits a git baseline first**,
so every change is reversible (`cd C:\path\to\struts-app; git log` / `git reset
--hard <baseline>`). Cannot be combined with `--output-dir`.

### Useful `run` flags (combine as needed)

| Flag | Effect |
|---|---|
| `--output-dir, -o <dir>` | Output project directory (fresh-copy mode). |
| `--in-place` | Migrate inside the app's own dir. Mutually exclusive with `--output-dir`. |
| `--no-ai` | Deterministic only — skip AI gap-closing. All gaps still tracked in `gaps.json`. |
| `--fresh` | Reset the manifest and re-scan/re-plan from scratch (discard cached state). |
| `--all` | Full agent-driven flow: run the pipeline, scan residue, emit playbooks, print an AGENT HANDOFF block. Use this when an AI agent will finish the migration. |

Examples:

```powershell
# Pure deterministic run, fresh copy, no AI at all
uv run strutsforge run C:\path\to\struts-app --no-ai

# Start over from scratch in place, discarding cached state
uv run strutsforge run C:\path\to\struts-app --in-place --fresh

# Agent-driven full migration into a chosen output dir
uv run strutsforge run --all C:\path\to\struts-app --output-dir C:\path\to\output
```

---

## 4. Inspect, verify, report

`<OUT>` = your output project (`<app>-migrated` by default, or the app dir itself
when `--in-place`).

```powershell
# List Action-clusters and their status
uv run strutsforge analyze <OUT>

# Tiered verification (default = all tiers: T0 compile → T1 boot → T2 JSP → T3 characterization)
uv run strutsforge verify <OUT>
uv run strutsforge verify <OUT> --tier t0          # single tier: t0|t1|t2|t3|all

# Deterministic Struts-residue scan (zero AI) → writes .strutsforge\residue.json
uv run strutsforge review <OUT>

# Coverage report
uv run strutsforge report <OUT>
uv run strutsforge report <OUT> --no-ai            # mark report as produced without AI
```

The output project is a git working copy — each Action-cluster is its own commit:

```powershell
cd <OUT>; git log --oneline
```

---

## 5. Close the remaining gaps with an AI agent (optional)

If gaps remain after the deterministic pass, drive the rest from an AI chat. The
fastest path is the full agent-driven run, which emits the playbooks an agent
follows:

```powershell
uv run strutsforge run --all C:\path\to\struts-app --output-dir <OUT>
```

- **GitHub Copilot** (VS Code): open this repo, open Copilot Chat, and run the
  `/strutsforge-migrate` prompt. See `.github\copilot-instructions.md` and `AGENTS.md`.
- **Claude Code:** run `/strutsforge-migrate` (the `.claude\skills\strutsforge-migrate`
  skill).

Either agent closes each `gap-open` by editing only its `sourceFile`, gates on
`strutsforge verify` / `strutsforge review` exit codes, builds with Maven, and
never self-certifies.

---

## 6. Exit codes

| Code | Meaning |
|---|---|
| `0` | Success — all gaps resolved / no gaps, verification passed |
| `1` | Completed with open gaps, or verification/review failed |
| `2` | Toolchain or environment error (e.g. wrong JDK) |
| `3` | Usage error (bad arguments) |

---

## 7. Troubleshooting

- **"recipe JAR not found" / OpenRewrite dependency error** — you skipped the
  `.\gradlew.bat publishToMavenLocal` step in §2, or it published a different
  version. Re-run it and re-check
  `%USERPROFILE%\.m2\repository\com\strutsforge\`.
- **`.\gradlew.bat` won't run** — run it from `strutsforge\strutsforge-recipes\`,
  and if PowerShell blocks scripts use
  `Set-ExecutionPolicy -Scope Process RemoteSigned` for the session.
- **`doctor` reports the wrong JDK** — set `JAVA_HOME` as shown in §1, then open a
  fresh terminal or re-source the session.
- **Maven downloads on first run** — expected. The recipe logic is deterministic
  and offline, but Maven fetches Spring Boot / plugin dependencies the first time.
- **Long-path errors during Maven build** — enable Windows long paths:
  `git config --global core.longpaths true`, and (admin) set
  `HKLM\SYSTEM\CurrentControlSet\Control\FileSystem\LongPathsEnabled = 1`.
- **Run stopped partway** — re-run the same `strutsforge run` command; the pipeline
  is resumable. Add `--fresh` to discard cached state and restart cleanly.
