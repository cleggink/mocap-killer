# D22 — why the People stage splits one actor into three, and how to merge correctly

Measured on `media/dropkick_source.webm` through the GUI: **Person 1 f0–f71** (auto-checked),
Person 2 f0–f163, Person 3 f84–f163. Two men are in frame, so the correct answer is two
identities, and the default pick should cover the whole performance.

## What the code does today

`mocap/person_tracking.py`:

- **BoT-SORT** (`with_reid=True`, OSNet x0.25) produces tracklets; each new tracklet id is
  handed to `IdentityRegistry.identify(track_id, frame, box, feature, occupied, color)`.
- `identify` compares the tracklet's `smooth_feat` against every live person's gallery
  (`max cosine` over up to 8 stored features) and reconnects only if
  **`similarity >= .88`** (or a colour-based recovery that also needs
  `similarity >= .38`, `own >= .45`, margin `>= .12`, distance `<= .65 * height`),
  **and** the best two candidates differ by `>= .08`.
- Otherwise it **creates a new person id**. There is no deferred/ambiguous state.
- `people_store.visible_runs(indices, fps, first, end, max_gap_seconds=.5)` then splits each
  person's frames into *takes* at gaps over 0.5 s, and `publish_discovery` marks
  `active` = the **first** person created.

## Why that cannot work on this footage

The decisive number is measured, not assumed. On this clip OSNet scores the **same** man
across a pose change at 0.49–0.57, and the *other* man at 0.56 (A-02/A-03 measurements at
the tail). So:

- any threshold above ~0.6 loses the true reconnection (→ new person),
- any threshold below ~0.55 also accepts the opponent (→ wrong merge).

One threshold cannot be both, per frame. And because `identify` mints a new id on the first
ambiguous frame, one bad frame is permanent: the rest of that tracklet is stuck in the new
identity. The `>= .08` top-2 margin, added to stop exactly the wrong merge, guarantees a new
id whenever the two men are close in appearance — which here is always.

## What to do instead

### 1. Decide per **tracklet**, not per frame

`smooth_feat` is a single exponential average; one occluded interval drags it. Aggregate
instead: cosine of the **mean of the tracklet's top-3 features** against the person's
gallery, computed once per tracklet, and require at least N=5 confident observations (score
> 0.5) before the tracklet is allowed to vote. This alone removes most of the noise that the
0.88 gate was fighting.

### 2. Stop minting identities on ambiguity — defer

Give the registry a third outcome: `unassigned`. A tracklet that fails the gate but is
within, say, 0.75 of some person is parked with its features, boxes and frame range. When the
tracklet ends, a second pass assigns parked tracklets by the same cost, now with a full
tracklet of evidence. New ids come only from tracklets that match nobody after that pass,
so a person's id count is decided once, globally, not frame by frame.

### 3. Build the assignment as a graph over tracklets

Nodes = tracklets. Edges = a cost built from, in this order of reliability:

| Term | Weight | Note |
| --- | --- | --- |
| mean OSNet cosine (top-3) | 0.45 | the only learned cue; weak here, so never alone |
| **temporal exclusion** | hard | two tracklets that are visible *simultaneously* with overlapping boxes cannot be the same person — this one constraint kills the "Person 1 vs Person 3 both exist at f84–f163" error outright |
| colour-histogram cosine (upper body) | 0.15 | already implemented as `color_signature` |
| predicted-position residual | 0.20 | constant velocity from the tracklet's last 3 boxes, as `engines.track` already does for the single-actor path |
| mean box-height ratio | 0.10 | height is stable per person over seconds, unstable only across a fall |
| **motion energy** | 0.10 | mean frame-difference / flow magnitude inside the box; the mover and the prone body separate strongly at f84–f163, which is exactly where appearance fails |

Then solve globally (Hungarian on the tracklet cost matrix, or greedy best-first with the
exclusion constraint). Merging by *global* assignment is what makes two-people-on-a-floor
separable: appearance is ambiguous, but "these two boxes are on screen at the same time"
and "one of them is not moving" are not.

### 4. Merge, then stitch — do not leave a 44 % take

After identity assignment, build one take per person spanning the union of its frames, with
holes marked unobserved, instead of `visible_runs` splitting at 0.5 s gaps. `prepare_person`
already accepts a `(first, end)` range and downstream stages interpolate unobserved frames
(`engines.track` does exactly this), so a 0–163 take with a few missing frames is better than
three takes the user has to notice.

### 5. Choose the default person by coverage, not by creation order

`publish_discovery` sets `active` to the first id. Set it to the person with the most observed
frames (ties → longest contiguous run). On this clip that is Person 2 (0–163), i.e. the whole
performance, instead of 44 % of it.

### 6. Keep the user in the loop, and keep their decision

- Show the `registry.decisions` records (already collected, capped at 128) behind a "why did
  this split?" panel — frame, tracker id, candidate, similarity, colour margin, recovered.
- Add **Merge people** (select two rows) and **Link take** actions; store the merges keyed
  to the discovery fingerprint so re-running discovery replays them rather than undoing them.
- A one-click "this is the same person" is worth more than any threshold tuning here, and it
  is the only thing that will work on dark-on-dark footage without motion cues.

### 7. Guardrails that would have caught this automatically

- `identity_count <= median simultaneous detections + 1` → warn if exceeded.
- every person's coverage share of the clip; warn if the active person covers `< 60 %`.
- assert two identities never have overlapping boxes at the same frame (they are, after all,
  one box per person).
- folding these into `tools/track_score.py`'s style makes D22 a regression test, not a report.

## Smallest change that fixes this clip

If only one thing is changed: in `identify`, before creating a new id, look for an existing
person whose `last` observation is within `fps*2` frames and within `1.2 * height` of the new
box, and attach to that person unless appearance is *decisively* against it (margin
`>= .15` in favour of some other person). That single rule collapses Person 3 into Person 1
and turns three identities into two, without touching the thresholds that protect the
crossing in f44–f63.
