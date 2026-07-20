# Trace — agent runbook

Instructions for AI agents (Claude Code and friends) installing or operating Trace on a
user's behalf. Humans: the [README](README.md) covers the same ground in prose.

## What this is

Trace turns the user's **local** Claude Code transcripts (`~/.claude/projects/*/*.jsonl`)
into a single self-contained HTML replay of their working days. Deterministic — no LLM
calls, no network, no accounts; nothing leaves the machine.

## Install & first build

```bash
git clone https://github.com/itailulu/trace.git
cd trace
python3 build.py       # Python 3.9+, stdlib only — no pip install
```

Success prints one summary line and the output path:

```
✓ 42 days · 12 projects · 913 focus-segments (...) → .../trace.html
```

Open `trace.html` in a browser to verify: a Grid of day strips; clicking a day zooms into
its replay.

Failure modes:

- `No typed messages found` — `~/.claude/projects` is empty on this machine (run where the
  user actually uses Claude Code), or the window is too narrow: retry with `--days 120`.
- `bad JSON in .../aliases.json` — the user's alias map has a syntax error; fix it, don't
  delete it.

## Timezone

Trace renders in the **system local timezone** by default. If the user wants a specific
zone (or their transcripts cross a DST boundary), pass `--tz America/New_York` (any IANA
zone). No source edit needed.

## Privacy rules (hard constraints)

- `aliases.json` contains the user's **real project names**. It is gitignored — never
  commit it, never upload it, never paste its contents anywhere.
- A plain build (`trace.html`, `dashboard.html`) contains real project and git-branch names.
  Treat both as private files: don't publish, attach, or screenshot them outside the user's
  machine. The Dashboard additionally exposes token volumes per project.
- The **only** artifacts safe to share are `--share` builds:
  `python3 build.py --share --out trace-share.html --dashboard-out dashboard-share.html` —
  aliases are baked in, dropped projects are excluded from the data entirely. `--share`
  scrubs the Dashboard's per-project rollup the same way it scrubs the Replay's lanes.
- The in-viewer **🔒 Private** toggle — in the Replay's HUD and the Dashboard's header alike —
  is a visual preview only; the underlying file still contains real names. Never rely on it
  for sharing.
- The two pages cross-link by output filename, so a `--share` pair points at each other rather
  than back at the private builds. Set both `--out` and `--dashboard-out` for a shareable pair.

## Flags

| Flag | Default | What it does |
|---|---|---|
| `--days N` | 60 | rolling window shown in the grid |
| `--gap N` | 10 | idle minutes that split a project's activity into blocks |
| `--min-dwell N` | 0 | absorb focus blips shorter than N minutes (0 = keep all) |
| `--tz ZONE` | system local | IANA timezone for rendering (e.g. `America/New_York`) |
| `--sources a,b` | `typed,queued` | which `promptSource` values count as the user (`sdk` = headless runs) |
| `--share` | off | bake `aliases.json` into the output — the only publish-safe build |
| `--aliases FILE` | `aliases.json` | alternate alias map |
| `--template FILE` | `template.html` | visual variant template |
| `--out FILE` | `trace.html` | output path |
| `--offtime N` | 15 | Dashboard: a gap wider than this between typed messages counts as away, not working |
| `--no-dashboard` | off | skip the Dashboard page (build only the Replay) |
| `--dashboard-template FILE` | `dashboard.template.html` | Dashboard template |
| `--dashboard-out FILE` | `dashboard.html` | Dashboard output path |

## Repo map

- `build.py` — parser + generator (the whole pipeline)
- `template.html` — the visualization; `build.py` injects data into it
- `dashboard.template.html` — the Dashboard page (tracked time + tokens per project)
- `CONTEXT.md` — the project's language (Point, Lane, Thread, …); use these terms
- `docs/adr/` — architecture decisions
- `site/` — homepage + anonymized demo (`site/demo.html` is a `--share` build)
