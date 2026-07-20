#!/usr/bin/env python3
"""
Trace — turn Claude Code session transcripts into a "focus point moving through my days" view.

Deterministic (no LLM): reads ~/.claude/projects/*/*.jsonl, treats each message YOU TYPED
(promptSource typed/queued — not agent turns, tool results, or headless runs; see gather_events)
as activity, and builds per-day focus segments — a new segment starts whenever the project (cwd)
changes or there's an idle gap longer than --gap. Injects the result into template.html → trace.html.

Also emits a Dashboard (dashboard.html): the same days rolled up per project, filterable by
period, reporting two different clocks (see attribute_time) — Tracked time, which charges the
span between your typed messages to whatever you were on, and Claude time, which is how long
the model actually ran.

    python3 build.py                 # last --days days
    python3 build.py --days 30       # custom window
    python3 build.py --gap 15        # custom idle-gap (minutes)
    python3 build.py --offtime 20    # idle cut-off for Tracked time (minutes)
    python3 build.py --sources typed,queued,sdk   # include headless runs
    python3 build.py --no-dashboard  # Replay only
"""
import argparse, bisect, glob, json, os, sys, time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

HOME = os.path.expanduser("~")
LIVE = os.path.join(HOME, ".claude", "projects")
ARCHIVE = os.path.join(HOME, "claude-sessions-archive", "projects")
HERE = os.path.dirname(os.path.abspath(__file__))


def resolve_tz(name):
    """An IANA zone by name (e.g. 'America/New_York'), or the system local zone if unset.
    Local is a fixed offset for 'now' — pass --tz for exact DST handling across the window."""
    if name:
        return ZoneInfo(name)
    return datetime.now().astimezone().tzinfo

PALETTE = ["#4f83f1","#1fae8c","#9277ef","#ea6885","#2fb0d4","#e58a34","#c8a52f","#6bbf59",
           "#e0575b","#b07de0","#5aa9e6","#d98b3a","#3fb27a","#c86fa0","#7d8ca1","#4bbf9a"]
NESTED = {"clients","projects","temp","obsidian","personal","work","apps"}


def hsl_hex(h, s, l):
    import colorsys
    r, g, b = colorsys.hls_to_rgb(h/360.0, l/100.0, s/100.0)
    return "#%02x%02x%02x" % (int(r*255), int(g*255), int(b*255))


def project_of(cwd):
    parts = [x for x in (cwd or "").split("/") if x]
    if "dev" in parts:
        rest = parts[parts.index("dev")+1:]
        if rest and rest[0] in NESTED and len(rest) > 1:
            return rest[1]
        if rest:
            return rest[0]
    return parts[-1] if parts else "unknown"


def label_of(slug):
    return slug.upper() if len(slug) <= 3 else slug[:1].upper() + slug[1:]


def transcript_files(days_back):
    """Transcript paths touched inside the window, deduped by basename.

    A session can exist in both the archive and the live tree; keeping one path per basename
    stops the same messages being counted twice (which would silently inflate token totals)."""
    cutoff = time.time() - (days_back + 2) * 86400
    files = {}  # basename -> path (prefer live over archive)
    for root in (ARCHIVE, LIVE):
        for f in glob.glob(os.path.join(root, "*", "*.jsonl")):
            if os.path.getmtime(f) < cutoff:
                continue
            files[os.path.basename(f)] = f  # LIVE iterated last → wins on collision
    return list(files.values())


def gather_events(days_back, sources, tz):
    """Return [(local datetime, project label, sessionId, gitBranch)] for MESSAGES YOU TYPED.

    Deterministic 'my focus' filter (verified against real transcripts):
      - type == 'user' with a `promptSource` in `sources` (default typed+queued = keyboard)
      - NOT a tool result (`toolUseResult`), NOT injected meta (`isMeta`), NOT a subagent
      - excludes `sdk`/`system` promptSource = headless `claude -p`, agents, hook injections
    So the point traces where *you* were, not where the agents were."""
    events = []
    for path in transcript_files(days_back):
        try:
            fh = open(path, "r", encoding="utf-8")
        except OSError:
            continue
        with fh:
            for line in fh:
                if '"promptSource"' not in line:
                    continue
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                if d.get("type") != "user" or d.get("isSidechain"):
                    continue
                if "toolUseResult" in d or d.get("isMeta"):
                    continue
                if d.get("promptSource") not in sources:
                    continue
                c = d.get("message", {}).get("content")
                if isinstance(c, list) and not any(isinstance(b, dict) and b.get("type") == "text" for b in c):
                    continue
                ts, cwd = d.get("timestamp"), d.get("cwd")
                if not ts or not cwd:
                    continue
                try:
                    dt = datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(tz)
                except ValueError:
                    continue
                events.append((dt, project_of(cwd), d.get("sessionId") or "", d.get("gitBranch") or ""))
    return events


def gather_usage(days_back, tz):
    """Return (usage, stamps) describing MODEL TURNS, for the Dashboard.

      usage  = {(date, project label): token counters}
      stamps = {date: {project label: [minute-of-day, ...] sorted}}

    `stamps` is when the model was demonstrably running. attribute_time uses it to end an
    abandoned block at the last real response instead of guessing, and it is the basis of
    Claude time.

    This is deliberately the *inverse* of gather_events' filter, and the distinction matters:
    a Focus Segment answers "where was the person?", so it admits only typed messages. Tokens
    answer "what did the work cost?", which is spent almost entirely by the agent — inside
    sidechains, tool loops, and headless runs the focus filter throws away. Counting tokens
    with the focus filter would report near-zero, so here we take every assistant turn:
      - type == 'assistant' carrying `message.usage`
      - INCLUDING `isSidechain` (subagent turns bill to the project that spawned them)
      - excluding the `<synthetic>` model (client-generated error turns, never billed)
      - deduped by message `uuid`; a resumed or forked session replays earlier turns into a
        new file, and without this their tokens would be counted once per copy

    Cache fields are kept separate rather than folded into input: cache reads and cache writes
    are billed at different rates from fresh input, so summing them would misstate the cost.
    """
    per, stamps = {}, {}
    seen = set()
    for path in transcript_files(days_back):
        try:
            fh = open(path, "r", encoding="utf-8")
        except OSError:
            continue
        with fh:
            for line in fh:
                if '"usage"' not in line:
                    continue
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                if d.get("type") != "assistant":
                    continue
                msg = d.get("message") or {}
                u = msg.get("usage")
                if not isinstance(u, dict) or msg.get("model") == "<synthetic>":
                    continue
                uid = d.get("uuid")
                if uid:
                    if uid in seen:
                        continue
                    seen.add(uid)
                ts, cwd = d.get("timestamp"), d.get("cwd")
                if not ts or not cwd:
                    continue
                try:
                    dt = datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(tz)
                except ValueError:
                    continue
                plabel = label_of(project_of(cwd))
                stamps.setdefault(dt.date(), {}).setdefault(plabel, []).append(
                    dt.hour*60 + dt.minute + dt.second/60.0)
                k = (dt.date(), plabel)
                c = per.setdefault(k, {"in": 0, "out": 0, "cr": 0, "cc": 0, "turns": 0})
                # top-level usage is already the whole turn — `usage.iterations` re-states the
                # same numbers per step, so summing those instead would double count
                c["in"] += int(u.get("input_tokens") or 0)
                c["out"] += int(u.get("output_tokens") or 0)
                c["cr"] += int(u.get("cache_read_input_tokens") or 0)
                c["cc"] += int(u.get("cache_creation_input_tokens") or 0)
                c["turns"] += 1
    for by_proj in stamps.values():
        for v in by_proj.values():
            v.sort()   # transcripts interleave across files; attribute_time bisects these
    return per, stamps


def attribute_time(evs, day_stamps, offtime):
    """Charge the day's clock to projects. Returns {project: {"m": tracked, "cm": claude}}.

    Tracked time answers "how long was I on this?" by charging the span between consecutive
    typed messages to whatever project the EARLIER message was in — the next thing you type,
    on any project, is what ends the previous one:

        13:00 type on A ─┐
                         ├─ 12m charged to A
        13:12 type on B ─┘

    That deliberately counts thinking, reading, and waiting on the agent, because all of it is
    time spent on that project. It only breaks down when you walk away, so a gap wider than
    `offtime` is treated as leaving rather than working: the block ends at the last model turn
    for that project (real evidence that work was still happening), capped at `offtime` so a
    long unattended agent run can't bank an hour you weren't there for.

        13:12 type on B, model's last turn 13:20, next typing 14:15 (63m > offtime)
          → B gets 13:12–13:20 = 8m; 13:20–14:15 is charged to nobody

    Claude time is a different question — how long the model actually ran — measured from each
    typed message to the last turn it produced before you typed again. It is NOT capped: if an
    agent genuinely ran 40 minutes, that is the honest number. So Claude time can exceed
    tracked time on unattended runs, and is far below it on days of reading and thinking.
    """
    out = {}
    for i, (t, p, _, _) in enumerate(evs):
        nxt = evs[i+1][0] if i + 1 < len(evs) else None
        ss = day_stamps.get(p) or []
        # last model turn for this project inside [t, nxt) — the window this message owns
        lo = bisect.bisect_left(ss, t)
        hi = bisect.bisect_left(ss, nxt) if nxt is not None else len(ss)
        claude_end = ss[hi-1] if hi > lo else t

        if nxt is not None and nxt - t <= offtime:
            end = nxt                       # you came back in time — the whole gap is yours
        else:
            end = min(max(claude_end, t), t + offtime)   # you left — stop where work stopped

        r = out.setdefault(p, {"m": 0.0, "cm": 0.0})
        r["m"] += max(0.0, end - t)
        r["cm"] += max(0.0, claude_end - t)
    for r in out.values():
        r["m"] = round(r["m"], 2)
        r["cm"] = round(r["cm"], 2)
    return out


def coalesce(segs, min_dwell):
    """Absorb sub-min_dwell blips into the surrounding focus so heavy session concurrency
    (parallel agents whose messages interleave) collapses to where attention actually sat.
    A short blip between two same-project segments merges all three; otherwise the blip's time
    is handed to its longer neighbour. Repeats until every segment is >= min_dwell."""
    if min_dwell <= 0 or len(segs) < 2:
        return segs
    segs = [dict(s) for s in segs]
    while len(segs) > 1:
        durs = [s["e"] - s["s"] for s in segs]
        i = min(range(len(segs)), key=lambda k: durs[k])
        if durs[i] >= min_dwell:
            break
        left = segs[i-1] if i > 0 else None
        right = segs[i+1] if i < len(segs)-1 else None
        if left and right:
            if left["p"] == right["p"]:
                left["e"] = right["e"]; del segs[i:i+2]
            elif (left["e"]-left["s"]) >= (right["e"]-right["s"]):
                left["e"] = segs[i]["e"]; del segs[i]
            else:
                right["s"] = segs[i]["s"]; del segs[i]
        elif left:
            left["e"] = segs[i]["e"]; del segs[i]
        elif right:
            right["s"] = segs[i]["s"]; del segs[i]
        else:
            break
    return segs


def build_threads(evs, idle_gap):
    """Per-session Thread segments + session-switch timeline, only for projects with >= 2
    sessions that day (a Lane can only braid where sessions interleave; single-session
    projects render as a plain band, so emitting their threads would be dead weight).

    Returns (th, swp):
      th[p]  = [{id, label, segs: [[s,e],...]}, ...]  threads in first-appearance order
      swp[p] = [[minute, threadIdx], ...]             which thread the typed messages sat in
    """
    by_proj = {}
    for m, p, sid, branch in evs:
        by_proj.setdefault(p, []).append((m, sid, branch))
    th, swp = {}, {}
    for p, rows in by_proj.items():
        sids, branch_of = [], {}
        for m, sid, branch in rows:
            if sid not in branch_of:
                branch_of[sid] = ""
                sids.append(sid)
            if branch:
                branch_of[sid] = branch
        if len(sids) < 2:
            continue
        tlist = []
        for sid in sids:
            segs, cur = [], None
            for m, s2, _ in rows:
                if s2 != sid:
                    continue
                if cur and (m - cur[1]) <= idle_gap:
                    cur[1] = m
                else:
                    if cur:
                        segs.append(cur)
                    cur = [m, m]
            if cur:
                segs.append(cur)
            br = branch_of[sid]
            label = br if br and br not in ("main", "master", "HEAD") else sid[:6]
            tlist.append({"id": sid[:6], "label": label,
                          "segs": [[round(s, 2), round(max(e, s + 0.8), 2)] for s, e in segs]})
        th[p] = tlist
        sw, last = [], None
        for m, sid, _ in rows:
            idx = sids.index(sid)
            if idx != last:
                sw.append([round(m, 2), idx])
                last = idx
        swp[p] = sw
    return th, swp


def build_days(events, idle_gap, min_dwell, stamps=None, offtime=15.0):
    by_date = {}
    for dt, proj, sid, branch in events:
        m = dt.hour*60 + dt.minute + dt.second/60.0
        by_date.setdefault(dt.date(), []).append((m, label_of(proj), sid, branch))
    days = []
    activity = {}   # project -> total minutes after coalescing (for color ranking)
    raw_total = 0
    stamps = stamps or {}
    for date in sorted(by_date):
        evs = sorted(by_date[date], key=lambda t: t[0])
        segs = []
        cur = None
        for m, p, _, _ in evs:
            if cur and cur["p"] == p and (m - cur["e"]) <= idle_gap:
                cur["e"] = max(cur["e"], m)
            else:
                if cur:
                    segs.append(cur)
                cur = {"p": p, "s": m, "e": m}
        if cur:
            segs.append(cur)
        raw_total += len(segs)
        segs = coalesce(segs, min_dwell)
        for s in segs:
            s["e"] = round(max(s["e"], s["s"] + 1.0), 2)
            s["s"] = round(s["s"], 2)
            activity[s["p"]] = activity.get(s["p"], 0) + (s["e"] - s["s"])
        # Dashboard rollup. Tracked/Claude minutes come from attribute_time, NOT from the
        # Focus Segments the Replay draws — segments answer "where was the point?", which is
        # a narrower question than "how long was I on this?" (see attribute_time).
        st, sess = attribute_time(evs, stamps.get(date, {}), offtime), {}
        for r in st.values():
            r.setdefault("typed", 0); r.setdefault("sess", 0)
        for m, p, sid, _ in evs:
            st.setdefault(p, {"m": 0.0, "cm": 0.0, "typed": 0, "sess": 0})["typed"] += 1
            sess.setdefault(p, set()).add(sid)
        for p, r in st.items():
            r["sess"] = len(sess.get(p, ()))
        day = {"date": date.isoformat(),
               "label": date.strftime("%a %b %d"),
               "act": segs,
               "st": st}
        th, swp = build_threads(evs, idle_gap)
        if th:
            day["th"] = th
            day["swp"] = swp
        days.append(day)
    return days, activity, raw_total


def assign_colors(activity):
    ranked = sorted(activity, key=lambda p: -activity[p])
    colors = {}
    for i, p in enumerate(ranked):
        colors[p] = PALETTE[i] if i < len(PALETTE) else hsl_hex((i*47) % 360, 52, 58)
    return colors


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=60, help="rolling window shown in the grid")
    ap.add_argument("--gap", type=int, default=10, help="idle-gap minutes")
    ap.add_argument("--template", default="template.html", help="template file (for visual variants)")
    ap.add_argument("--out", default="trace.html", help="output file")
    ap.add_argument("--aliases", default="aliases.json",
                    help="alias map: true = show real name, \"Name\" = rename, false = drop, \"auto\" = Project A/B/...")
    ap.add_argument("--share", action="store_true",
                    help="bake aliases into the output: real names/branches never enter the file; dropped projects excluded")
    ap.add_argument("--min-dwell", type=float, default=0.0,
                    help="absorb focus blips shorter than this (minutes); 0 = raw (keep frantic switching)")
    ap.add_argument("--tz", default=None,
                    help="IANA timezone for rendering (e.g. America/New_York); default = system local")
    ap.add_argument("--sources", default="typed,queued",
                    help="which promptSources count as 'me' (comma list). "
                         "add 'sdk' to include headless runs, 'system' for injected prompts")
    ap.add_argument("--offtime", type=float, default=15.0,
                    help="Dashboard: a gap wider than this between typed messages counts as "
                         "away, not working; the block then ends at the last model turn")
    ap.add_argument("--dashboard-template", default="dashboard.template.html",
                    help="template for the Dashboard page")
    ap.add_argument("--dashboard-out", default="dashboard.html", help="Dashboard output file")
    ap.add_argument("--no-dashboard", action="store_true",
                    help="skip the Dashboard page (build only the Replay)")
    args = ap.parse_args()

    sources = set(s.strip() for s in args.sources.split(",") if s.strip())
    try:
        tz = resolve_tz(args.tz)
    except Exception:
        sys.exit(f"Unknown --tz '{args.tz}' — use an IANA name like America/New_York.")
    events = gather_events(args.days, sources, tz)
    if not events:
        sys.exit("No typed messages found — check --sources / that ~/.claude/projects is populated.")
    raw_usage, stamps = gather_usage(args.days, tz)
    days, activity, raw_total = build_days(events, args.gap, args.min_dwell, stamps, args.offtime)

    # Fold token counts onto the (day, project) cells the focus pass already found. Tokens
    # billed to a project on a day the person never typed in it (a cron or headless run) are
    # left out rather than inventing a Lane the Replay never shows — `orphan` reports how much
    # that was, so the omission is visible instead of silent.
    usage = {(d.isoformat(), p): c for (d, p), c in raw_usage.items()}
    for d in days:
        for p, row in d["st"].items():
            row.update(usage.pop((d["date"], p), {}))
    orphan = sum(c["in"] + c["out"] + c["cr"] + c["cc"] for c in usage.values())

    # Alias Map (Share Mode): every project resolves to a public label.
    amap = {}
    apath = os.path.join(HERE, args.aliases)
    if os.path.exists(apath):
        try:
            amap = json.load(open(apath, encoding="utf-8"))
        except ValueError:
            sys.exit(f"bad JSON in {apath}")
    ranked = sorted(activity, key=lambda p: -activity[p])
    alias, drop = {}, set()
    for i, p in enumerate(ranked):
        v = amap.get(p, "auto")
        auto = f"Project {chr(65 + i)}" if i < 26 else f"Project {i + 1}"
        if v is True:
            alias[p] = p
        elif v in (False, None):
            drop.add(p)
            alias[p] = "•••"
        elif isinstance(v, str) and v.strip() not in ("", "auto"):
            alias[p] = v.strip()
        else:
            alias[p] = auto
    if args.share:   # bake: relabel everything, drop dropped, replace branch labels with id stubs
        for d in days:
            d["act"] = [dict(s, p=alias[s["p"]]) for s in d["act"] if s["p"] not in drop]
            st2 = {}   # two real projects can share one alias — merge their counters, don't clobber
            for p, row in d["st"].items():
                if p in drop:
                    continue
                tgt = st2.setdefault(alias[p], {})
                for k, v in row.items():
                    tgt[k] = round(tgt.get(k, 0) + v, 2)
            d["st"] = st2
            if "th" in d:
                th2, sw2 = {}, {}
                for p, tl in d["th"].items():
                    if p in drop:
                        continue
                    th2[alias[p]] = [{"id": t["id"], "label": t["id"], "segs": t["segs"]} for t in tl]
                    sw2[alias[p]] = d["swp"][p]
                d.pop("th"); d.pop("swp")
                if th2:
                    d["th"], d["swp"] = th2, sw2
        act2 = {}
        for p, a in activity.items():
            if p not in drop:
                act2[alias[p]] = act2.get(alias[p], 0) + a
        activity = act2
        alias = {}

    # keep only the most recent N days that have activity
    days = [d for d in days if d["act"]][-args.days:]
    if not days:
        sys.exit("No days with activity in range.")

    lo = min(s["s"] for d in days for s in d["act"])
    hi = max(s["e"] for d in days for s in d["act"])
    win = [max(0, round(lo - 20)), min(1440, round(hi + 20))]
    colors = assign_colors(activity)
    data = {
        "range": f'{days[0]["label"]} → {days[-1]["label"]}',
        "idle_gap": args.gap,
        "win": win,
        "projects": colors,
        "alias": alias,
        "share": bool(args.share),
        # cross-link target, by basename so the two files sit side by side wherever they land.
        # Empty with --no-dashboard, and the Replay then hides the link entirely.
        "dashboard": "" if args.no_dashboard else os.path.basename(args.dashboard_out),
        # `st` is the Dashboard's rollup; the Replay never reads it, so it stays out of
        # trace.html — that payload is otherwise unchanged by this feature
        "days": [{k: v for k, v in d.items() if k != "st"} for d in days],
    }
    seg_final = sum(len(d["act"]) for d in days)

    tpl = open(os.path.join(HERE, args.template), encoding="utf-8").read()
    out = tpl.replace("__DATA_JSON__", json.dumps(data, ensure_ascii=False))
    out_path = os.path.join(HERE, args.out)
    open(out_path, "w", encoding="utf-8").write(out)

    dash_path = None
    if not args.no_dashboard:
        # The Dashboard only needs the per-day rollup — dropping act/th/swp keeps the page
        # small, and means Share Mode has one less real-name-bearing field to scrub.
        dash = {"range": data["range"], "gap": args.gap, "min_dwell": args.min_dwell,
                "offtime": args.offtime,
                "generated": datetime.now(tz).date().isoformat(),
                "tz": str(getattr(tz, "key", tz)),
                "replay": os.path.basename(args.out),
                "projects": colors, "alias": alias, "share": bool(args.share),
                "days": [{"date": d["date"], "label": d["label"], "st": d["st"]} for d in days]}
        try:
            dtpl = open(os.path.join(HERE, args.dashboard_template), encoding="utf-8").read()
        except OSError:
            sys.exit(f"missing dashboard template: {args.dashboard_template}")
        dash_path = os.path.join(HERE, args.dashboard_out)
        open(dash_path, "w", encoding="utf-8").write(
            dtpl.replace("__DATA_JSON__", json.dumps(dash, ensure_ascii=False)))

    # fresh input+output only — cache dwarfs both in volume but not in cost
    tok = sum(v.get(k, 0) for d in days for v in d["st"].values() for k in ("in", "out"))
    cache = sum(v.get(k, 0) for d in days for v in d["st"].values() for k in ("cr", "cc"))
    braided = sum(1 for d in days if d.get("th"))
    print(f"✓ {len(days)} days · {len(colors)} projects · {seg_final} focus-segments "
          f"(from {raw_total} raw, min-dwell {args.min_dwell}m) · "
          f"{braided} days with multi-session threads · "
          f"window {win[0]//60:02d}:00–{win[1]//60:02d}:00 · gap {args.gap}m")
    print(f"  range: {data['range']}")
    print(f"  projects (by time): " + ", ".join(sorted(activity, key=lambda p:-activity[p])[:12]))
    print(f"  → {out_path}")
    if dash_path:
        trk = sum(v.get("m", 0) for d in days for v in d["st"].values())
        cml = sum(v.get("cm", 0) for d in days for v in d["st"].values())
        print(f"  tracked: {trk/60:.0f}h (offtime {args.offtime:g}m) · claude ran {cml/60:.0f}h")
        print(f"  tokens: {tok/1e6:.1f}M in+out · {cache/1e6:.0f}M cache"
              + (f" · {orphan/1e6:.0f}M outside tracked focus (not shown)" if orphan else ""))
        print(f"  → {dash_path}")


if __name__ == "__main__":
    main()
