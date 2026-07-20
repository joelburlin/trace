# Trace

A "focus point moving through your days" view, built from Claude Code session transcripts.
Home is the **Grid**: every day as an aligned barcode strip (time-of-day stacks vertically,
so the rhythm shows). Click a day to zoom into its **replay**: the glowing point is *you*,
lanes are projects, dead hours park the point, and lanes **braid into per-session threads**
where parallel sessions interleave. Language lives in `CONTEXT.md`; decisions in `docs/adr/`.

## Install

Requires **Python 3.9+** — standard library only, nothing to `pip install`. Run it on the
machine where you use Claude Code (it reads `~/.claude/projects/*/*.jsonl`).

```bash
git clone https://github.com/itailulu/trace.git
cd trace
python3 build.py       # → trace.html (last 60 days)
open trace.html        # macOS — elsewhere, open the file in any browser
```

Times render in your **system local timezone** by default; pass `--tz America/New_York`
(any IANA zone) to override — worth doing if your transcripts cross a DST boundary.

> **AI agents:** follow [AGENTS.md](AGENTS.md) — step-by-step install, verification, and
> the privacy rules (what may never be committed or published).

## Run

```bash
python3 build.py                 # last 60 days
python3 build.py --days 30       # narrower window
python3 build.py --gap 15        # idle gap that splits a project's activity into blocks (min)
python3 build.py --min-dwell 3   # smoothing: absorb switches shorter than N min (default 0 = keep all)
python3 build.py --sources typed,queued,sdk   # include headless runs (default excludes them)
python3 build.py --tz America/New_York        # render in a specific timezone (default: system local)
python3 build.py --share --out trace-share.html   # Share Mode: bake aliases.json in (see below)
python3 build.py --offtime 20    # Dashboard: idle cut-off for tracked time (min, default 15)
python3 build.py --no-dashboard  # Replay only, skip the Dashboard page
open trace.html
open dashboard.html
```

## Dashboard (`dashboard.html`)

Every build also writes a Dashboard: the same days rolled up per project, filterable by
Today / Yesterday / Last 7 / Last 30 / All / a custom range. It reports **two clocks**, because
"how long was I on this?" and "how long did the model run?" are different questions.

**Tracked time** charges the span between your typed messages to whatever you were on — the
next thing you type, *on any project*, is what ends the previous block:

```
13:00  type on A ─┐
                  ├── 12m charged to A
13:12  type on B ─┘
```

Thinking, reading and waiting on the agent all count, because all of it is time on that
project. That only breaks when you walk away, so a gap wider than `--offtime` (default 15m) is
read as leaving: the block ends at the model's last turn — real evidence work was still
happening — capped at the off-time, so an unattended overnight run can't bank hours you weren't
there for.

```
13:12  type on B, model's last turn 13:20, next typing 14:15   (63m gap > 15m off-time)
       → B gets 13:12–13:20 = 8m;  13:20–14:15 is charged to nobody
```

**Claude time** is how long the model actually ran, from each message to its last response. It
is never capped, so it can exceed tracked time on unattended runs and sit well below it on days
of reading and thinking. It's also invariant to `--offtime`, which makes it a useful control.

The Dashboard draws this rule to scale under *"How the two clocks are counted"*.

**Tokens are not a bill.** Fresh input + output are totalled as "Tokens"; cache reads and writes
are shown apart because they bill at different rates — on a typical Claude Code week cache reads
are ~95% of raw token volume, so folding them in would inflate the headline roughly 100×. No
prices are hardcoded, so nothing here goes stale when rates change.

Unlike the Replay, tokens and Claude time count **agent and subagent turns**, not just what you
typed. A plain `dashboard.html` contains real project names; `--share` scrubs it exactly like
the Replay.

The two pages link to each other — **Dashboard →** in the Replay's HUD, **← Replay** in the
Dashboard's header — by filename, so a `--share` pair cross-links to each other rather than
back to your private builds. The Dashboard carries the same **🔒 Private** toggle as the
Replay, with the same caveat: it swaps names for their aliases on screen only, and the file
still contains the real ones. Send a `--share` build, never a toggled one.

## Share Mode (`aliases.json` + `--share`)

**Setup:** copy `aliases.example.json` → `aliases.json` (it's gitignored — your real project
names never leave your machine), then map each project. `aliases.json` maps every project to a
public label — per project: `true` = show real name,
`"Some Name"` = rename, `false` = hide/drop entirely, `"auto"` = anonymous `Project A/B/…`
(by activity rank). The **🔒 Private** toggle in the viewer previews the mapping locally —
but it only hides names visually; the file still contains them. The only artifact safe to
send is a `--share` build: real project names and branch labels never enter the output, and
dropped projects' data is excluded entirely.

## How it works (deterministic, no LLM)

1. **Read** `~/.claude/projects/*/*.jsonl` (unions the daily backup at
   `~/claude-sessions-archive/projects/`).
2. **Only your typed messages count.** An event = a `type:user` record whose `promptSource` is
   `typed` or `queued`. Excluded: tool results (`toolUseResult`), assistant turns,
   headless `claude -p`/agent runs (`promptSource:sdk`), hook-injected prompts (`system`), and
   subagent sidechains. This is why the frantic switching shown is *yours* (you round-robin parallel
   sessions), not the agents' churn — raw all-message data can be ~900 switches/day, most under 2 min.
3. **Project** = derived from each message's `cwd` (e.g. `~/dev/clients/acme/...` → `Acme`).
4. **Focus segments** — within a day, a new segment starts on a project switch or an idle gap over
   `--gap` minutes. `--min-dwell` optionally absorbs sub-N-min blips (off by default).
5. **Threads** — for projects with ≥2 sessions in a day, per-session segments + the
   session-switch timeline are emitted too (thread = branch name, else session-id stub).
6. **Render** — injects the data into `template.html` → `trace.html` (self-contained, no deps).

## In the viz

- **Grid (home)** — one aligned strip per day, hour ruler on top, weekends tinted; hover for
  per-day stats, click (or the strip) to zoom into that day.
- **Stream** — zooming a day lands on its completed picture inside one continuous stream of
  all days; **Play** rewinds to that dawn and flows onward. Nights zip past inline (heavier
  midnight rule + date stamp); the ghost clock/date watermark tracks time behind the lanes.
  `▦` / Esc returns to the Grid; `‹ ›` or arrow keys hop days; Space toggles play.
- The point stays centered; the **day scrolls past**. Lanes are born on first visit, arranged
  around center, and **prune** (fade out) after idle — reappearing in their slot when the project
  returns.
- **Threads**: a lane splits into thin per-session threads only while sessions of that project
  interleave (labels at the braid's birth), and fuses back to one band after. The point hops
  between threads inside the braid — and only the **active** thread (the one it rides) draws
  full-color, the rest receding to faint guides, so the lit strand and each hop stay legible
  even with many concurrent threads.
- The point **parks** during dead time and turns **white** while hopping between lanes.
- **Elastic time**: slow through frantic switching (project *and* thread switches), fast through
  calm — asymmetric: it cruises most of a gap and brakes only just before the next switch.
- Controls: a minimal pill — `▦ |◀ ▶ ▶|` + date·time·project. Click the **date** to jump back
  to the Grid; hover any control for a tooltip. **Drag or horizontal-scroll to pan.**
  HUD: **🔒 Private** (alias preview) and ⓘ.

## Future

- Hover-to-read (session id / path / branch), an "other" lane for tiny cwds.
- **Viewer onboarding** — the replay explains nothing to a first-time viewer (no intro card,
  legend, or captions); improve this before sharing it beyond people who've seen it explained.
- Share Mode is built (see above); times/dates stay real by design — the rhythm is the story.
- **GitHub-style outer zoom** for the Grid once 6+ months of data exist (see ADR-0001).
- **Global lane-slot allocation** — stream lanes re-slot at each midnight (per-day
  assignment); allocate slots globally with reuse so a project keeps its lane across days
  (see ADR-0002).

## Files

- `build.py` — parser + generator
- `template.html` — the visualization (pencil-styled stream; reads injected `window.__DATA__`)
- `dashboard.template.html` — the Dashboard page (tracked time + tokens per project)
- `aliases.json` — Share Mode map (real name → public label / drop; gitignored — see
  `aliases.example.json`)
- `trace*.html`, `dashboard*.html` — generated outputs (gitignored; regenerate any time)
- `AGENTS.md` — install/verify runbook for AI agents
- `site/` — the project homepage + anonymized live demo
