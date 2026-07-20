# Dashboard: tracked time and tokens per project, as a second page

The Replay answers "what did my day feel like?". It cannot answer "how much time and how many
tokens went into this project last week?" — reading that off a barcode stack means counting
slivers by eye. We add a **Dashboard** (`dashboard.html`): the same days rolled up per project
into tracked time and tokens, filtered by Today / Yesterday / Last 7 / Last 30 / All / custom
range. It is a second output of the same build, not a view inside the Replay.

The page reports **two clocks**, because "how long was I on this?" and "how long did the model
run?" are different questions and one number cannot answer both.

**Tracked time** charges the span between consecutive typed messages to the project of the
*earlier* message — the next thing you type, on any project, ends the previous block. Thinking,
reading and waiting on the agent all count, because all of it is time spent on that project.
A gap wider than `--offtime` is read as leaving rather than working: the block ends at the last
model turn for that project — evidence work was still happening — capped at `--offtime` so an
unattended overnight run cannot bank hours nobody was present for.

**Claude time** is measured from each typed message to the last model turn before the next one,
and is deliberately *not* capped. It is invariant to `--offtime`, which makes it a useful
control: on real transcripts tracked time moves 75h → 125h as `--offtime` goes 10 → 30, while
Claude time stays at 96h.

An earlier draft of this work reused Focus Segment time as the tracked number. It was rejected
once measured: Focus Segments end at `--gap`, so on agentic work — prompt, agent runs 20
minutes, reply — the wait fell outside every segment and the total came to ~1h/day against
~2.6h/day under the rule above. Segments answer "where was the Point?", which is the Replay's
question, not this page's.

**Tokens invert the Replay's filter, deliberately.** `gather_events` admits only typed
messages so the Point traces the person. Tokens are spent almost entirely by the agent —
inside sidechains, tool loops, and headless runs the focus filter discards — so
`gather_usage` counts every assistant turn instead. Applying the focus filter to tokens would
report near zero. The two filters answer different questions and are kept as separate passes
rather than one merged notion of "activity".

Cache reads and writes are reported apart from fresh input+output. On real transcripts cache
reads are ~95% of raw token volume but bill at a fraction of the input rate; summing all four
into one "Tokens" figure overstated the number by ~100× in the first cut of this work.

## Considered options

- **A stats panel inside the Replay** — rejected: ADR-0001 fixed the zoom hierarchy at two
  levels (Grid → day). A panel is a third thing that is neither, and the Grid's whole claim is
  that the day is legible without numbers. A separate page leaves that claim intact.
- **Wall-clock time from first to last message of a day** — rejected: it counts lunch, meetings,
  and overnight gaps as work. It would produce bigger, friendlier numbers that are simply false.
- **Focus Segment time as the tracked number** — rejected after measuring; see above.
- **A fixed tail on overflow** (credit N minutes and stop) — rejected: it credits the same N
  whether the model ran 20 seconds or 10 minutes, when the transcript already says which.
- **Crediting the full off-time on overflow** — rejected for the same reason, in the generous
  direction: it pays out the whole cut-off even when the model finished almost immediately.
- **Estimated cost in dollars** — rejected for now: it means hardcoding per-model prices that
  go stale silently and are wrong for anyone on a subscription rather than API billing. Tokens
  are the durable unit; a price map can layer on later if someone wants it.
- **Counting tokens only from non-sidechain turns** — rejected: subagent work is real work
  billed to the project that spawned it. Excluding it would make heavy-orchestration projects
  look cheap.
- **Attributing tokens from days with no typed messages** (cron/headless runs) — rejected:
  those projects have no Lane in the Replay and no entry in the Alias Map, so admitting them
  risks emitting an un-aliased real name into a `--share` build. They are excluded and the
  build summary prints how much was left out, so the gap is visible rather than silent.

## A note on the name

`CONTEXT.md` lists "dashboard" under _Avoid_ for **Replay**, to keep the Replay from being
described as a reporting artifact. That constraint still holds — this page is not a Replay and
makes no claim on that word. But the collision is real, and if the maintainer would rather this
page be called the **Ledger** (or anything else), the rename is mechanical: one template
filename, two flags, and the strings in this file.
