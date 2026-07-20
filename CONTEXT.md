# Trace

A replay of a person's working days built from their Claude Code transcripts: a glowing
point (the person) moves between project lanes as the day scrolls past. Personal mirror
first, shareable artifact second.

## Language

**The Point**:
The glowing dot representing the person's attention; always centered while the day scrolls past.
_Avoid_: cursor, marker, dot

**Replay**:
A generated, self-contained animation of a person's days (`trace.html`).
_Avoid_: viz, report, dashboard

**Stream**:
The single continuous timeline of all days in view; nights compress and flow past inline.
_Avoid_: movie, multi-day mode

**Typed Message**:
A message the person physically typed into a session; the only activity that counts.
_Avoid_: event, prompt (agent turns, tool results, and headless runs are NOT typed messages)

**Focus Segment**:
A continuous stretch of attention on one project, ended by a project switch or an idle gap.
_Avoid_: block, session

**Lane**:
A project's horizontal track, born on first touch of the day.
_Avoid_: row, track

**Thread**:
One session's track inside a Lane, existing only while two or more sessions of that
project interleave; identified by its git branch (or a session-id stub).
_Avoid_: sub-lane, session track

**Park**:
The Point's resting state during dead time (no typed activity).
_Avoid_: idle state, sleep

**Prune**:
A Lane fading out after sustained inactivity; it reappears in its slot when the project returns.
_Avoid_: expire, collapse

**Elastic Time**:
Playback pacing that slows through frantic switching and speeds through calm.
_Avoid_: variable speed, time warp

**Grid**:
The home view: all days stacked as Day Strips with time-of-day aligned vertically.
_Avoid_: calendar, heatmap, commit graph

**Day Strip**:
One day rendered as a full-width row of colored slivers (its Focus Segments) on a 00–24 axis.
_Avoid_: bar, timeline row

**Share Mode**:
A Replay variant safe to publish: project names replaced via the Alias Map, chosen lanes
dropped; times and dates stay real.
_Avoid_: anonymized mode, export

**Alias Map**:
A user-maintained mapping from real project names to public labels, including which
projects to drop entirely; unmapped projects get auto-aliases.
_Avoid_: rename file, scrub list

## Relationships

- The **Grid** contains one **Day Strip** per day; zooming into a **Day Strip** drops into the **Stream** at that day
- A **Replay** shows the **Stream** through exactly one **Point**; a **Lane** is born each day its project is touched
- A **Focus Segment** belongs to exactly one **Lane**; a **Typed Message** falls inside exactly one **Focus Segment**
- A **Lane** splits into **Threads** while sessions interleave and fuses back to one band after; a **Thread** belongs to exactly one **Lane**
- **Share Mode** applies the **Alias Map** to every **Lane** in a **Replay**
- The **Point** is either inside a **Focus Segment**, moving between **Lanes**, or **Parked**

## Example dialogue

> **Dev:** "If I send someone my **Replay**, do they see my client names?"
> **Domain expert:** "Only if you skipped **Share Mode** — with it, every **Lane** is labeled
> from the **Alias Map**, and lanes marked drop never render. The times stay real; the
> rhythm is the story."

## Flagged ambiguities

- "share" was used to mean both distributing the tool and publishing a **Replay** —
  resolved: replay-first; sharing the tool (others run it on their own transcripts) is a
  later, separate track.
- "event" in `build.py` means what the glossary calls a **Typed Message** — the code term
  is broader-sounding than what it actually admits.
