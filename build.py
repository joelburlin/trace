#!/usr/bin/env python3
"""
Trace — turn Claude Code session transcripts into a "focus point moving through my days" view.

Deterministic (no LLM): reads ~/.claude/projects/*/*.jsonl, treats each message YOU TYPED
(promptSource typed/queued — not agent turns, tool results, or headless runs; see gather_events)
as activity, and builds per-day focus segments — a new segment starts whenever the project (cwd)
changes or there's an idle gap longer than --gap. Injects the result into template.html → trace.html.

    python3 build.py                 # last --days days
    python3 build.py --days 30       # custom window
    python3 build.py --gap 15        # custom idle-gap (minutes)
    python3 build.py --sources typed,queued,sdk   # include headless runs
"""
import argparse, glob, json, os, sys, time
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


def gather_events(days_back, sources, tz):
    """Return [(local datetime, project label, sessionId, gitBranch)] for MESSAGES YOU TYPED.

    Deterministic 'my focus' filter (verified against real transcripts):
      - type == 'user' with a `promptSource` in `sources` (default typed+queued = keyboard)
      - NOT a tool result (`toolUseResult`), NOT injected meta (`isMeta`), NOT a subagent
      - excludes `sdk`/`system` promptSource = headless `claude -p`, agents, hook injections
    So the point traces where *you* were, not where the agents were."""
    cutoff = time.time() - (days_back + 2) * 86400
    files = {}  # basename -> path (prefer live over archive)
    for root in (ARCHIVE, LIVE):
        for f in glob.glob(os.path.join(root, "*", "*.jsonl")):
            if os.path.getmtime(f) < cutoff:
                continue
            files[os.path.basename(f)] = f  # LIVE iterated last → wins on collision
    events = []
    for path in files.values():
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


def build_days(events, idle_gap, min_dwell):
    by_date = {}
    for dt, proj, sid, branch in events:
        m = dt.hour*60 + dt.minute + dt.second/60.0
        by_date.setdefault(dt.date(), []).append((m, label_of(proj), sid, branch))
    days = []
    activity = {}   # project -> total minutes after coalescing (for color ranking)
    raw_total = 0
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
        day = {"date": date.isoformat(),
               "label": date.strftime("%a %b %d"),
               "act": segs}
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
    args = ap.parse_args()

    sources = set(s.strip() for s in args.sources.split(",") if s.strip())
    try:
        tz = resolve_tz(args.tz)
    except Exception:
        sys.exit(f"Unknown --tz '{args.tz}' — use an IANA name like America/New_York.")
    events = gather_events(args.days, sources, tz)
    if not events:
        sys.exit("No typed messages found — check --sources / that ~/.claude/projects is populated.")
    days, activity, raw_total = build_days(events, args.gap, args.min_dwell)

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
        "days": days,
    }
    seg_final = sum(len(d["act"]) for d in days)

    tpl = open(os.path.join(HERE, args.template), encoding="utf-8").read()
    out = tpl.replace("__DATA_JSON__", json.dumps(data, ensure_ascii=False))
    out_path = os.path.join(HERE, args.out)
    open(out_path, "w", encoding="utf-8").write(out)

    braided = sum(1 for d in days if d.get("th"))
    print(f"✓ {len(days)} days · {len(colors)} projects · {seg_final} focus-segments "
          f"(from {raw_total} raw, min-dwell {args.min_dwell}m) · "
          f"{braided} days with multi-session threads · "
          f"window {win[0]//60:02d}:00–{win[1]//60:02d}:00 · gap {args.gap}m")
    print(f"  range: {data['range']}")
    print(f"  projects (by time): " + ", ".join(sorted(activity, key=lambda p:-activity[p])[:12]))
    print(f"  → {out_path}")


if __name__ == "__main__":
    main()
