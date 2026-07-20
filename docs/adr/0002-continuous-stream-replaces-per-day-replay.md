# Continuous stream replaces per-day replay

The replay no longer resets at day boundaries: all days in the window sit on one absolute
time axis, and zooming a day from the Grid drops into that point of the **Stream** — Play
rewinds to that day's dawn and then flows onward through nights (which zip past inline via
elastic time, marked by a heavier midnight rule and a date stamp). The per-day mode's
reload-at-midnight, Auto-next toggle, and scrub bar were removed as meaningless in a stream.
Decided after side-by-side variations: the day-boundary reload was the last "website-y"
seam in what should feel like one continuous experience.

## Consequences

- Lane slots are still assigned per day, so a project's lane can shift position across a
  midnight. It flies by during the night zip, but the proper fix — global slot allocation
  with reuse, so a project keeps its lane across days — is known future work.
- Elastic time gained asymmetric braking (cruise until ~88% of a gap, brake in the last
  ~12%) because symmetric deceleration made arrivals feel sluggish over long night gaps.
