# Grid home with zoom-to-replay, barcode-stack layout

Trace began as a single-day moving-point replay. We decided the artifact's home view is now a
**Grid** — every day in a rolling window rendered as a full-width Day Strip, stacked
chronologically with time-of-day aligned vertically — and the replay becomes the deep-zoom
target: clicking a day lands on its *completed* replay frame (all lanes drawn, readable at
rest), and Play animates the point through it. Two zoom levels only; no intermediate view,
because the finished replay frame already *is* the static "day at a glance".

## Considered options

- **GitHub-style calendar grid** (weeks as columns, weekday rows) — rejected for now despite
  being the visual inspiration: it aligns days to reveal *weekday* rhythm, but Trace's story
  (late nights, dead hours, overnight fast-forward) lives on the *hour-of-day* axis, which the
  barcode stack aligns instead. May return later as an outer zoom level once 6+ months of
  data exist.
- **Grid/Replay as toggled sibling views or a minimap strip** — rejected: the zoom hierarchy
  is the point; a toggle demotes the grid to navigation chrome.
- **Three zoom levels** (grid → expanded static strip → replay) — rejected: the middle level
  duplicates the completed replay frame.
