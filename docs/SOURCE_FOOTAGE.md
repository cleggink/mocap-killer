# Source footage: what exists online, and what to shoot instead (2026-11-16)

## The finding

**The best dropkick video on the free web is the one we already have.**

`media/dropkick_source.webm` is byte-identical to
[File:Dropkick - pro wrestling move.webm](https://commons.wikimedia.org/wiki/File:Dropkick_-_pro_wrestling_move.webm)
on Wikimedia Commons — the only video file in Commons' entire `Category:Dropkicks`, and
the clip that illustrates the Dropkick article on Wikipedia:

```
sha1  42429745b61cc3d6bf2166df1eeb9fe3dfb562bd  media/dropkick_source.webm
sha1  42429745b61cc3d6bf2166df1eeb9fe3dfb562bd  dropkick_-_pro_wrestling_move.webm
```

1280×720, VP9, 50 fps, 5.441 s, CC BY 3.0, author ROEwrestling. Same resolution, same
frame rate, same duration as the clip every stage has been tuned on. There is no
higher-quality replacement hiding behind a search we have not run: this *is* the source.

That also explains the defects we have been chasing. The clip is two dark-clothed men on a
cluttered gym floor, shot at 720p with a partner who lands in frame and stays there — the
f64-71 wall fragment, the D16 identity slide and the tail mix-up are all consequences of
the footage, not of the pipeline.

## What the survey actually returned

| source | result | usable? |
|---|---|---|
| Wikimedia Commons `Category:Dropkicks` | 38 files, **1 video** — ours | already have it |
| Pexels, `videos/dropkick` | no dropkick; results are parkour, flips, skateboarding, guitar | no |
| Pixabay, `videos/search/dropkick` | blocks automated fetches (HTTP 403); its top "flying kick" hit is a **3D stick figure** | no |
| Mixkit | karate kicks, **medium shot on black**, 24 fps, feet often outside frame | no — medium shot is unusable for root motion |
| Filmsupply 92551, "wrestler jumps up and kicks his opponent in the head" | 8 s, anamorphic, two wrestlers, ring ropes | paid, and two performers |
| Motion Array, "Pro Wrestling Dropkick" (Arthur Cauty) | 1920×1080, **25 fps**, ProRes, 112 MB | paid, and 25 fps is below our 30 fps target |
| Videvo | free tier is CC BY 3.0 / attribution, quality variable; no dropkick found under a usable free tag | no |

Every real dropkick on the open web is a *fight* shot: two people, ropes or crowd, camera
following the action, 24-25 fps. That is the opposite of what a monocular mocap pipeline
wants, and it is why the paid options are not an upgrade over 720p free footage — they
come with the same composition problems plus a licence fee.

## The capture spec

Ten minutes with a phone on a tripod beats every clip above. Requirements, derived from
what the stages actually need:

**Framing and camera**

- **One performer. Nobody else in shot, ever** — no partner, no bystanders, no one walking
  through at t≈2.3 s. This alone removes the D16 identity work and the wall fragment.
- **Locked tripod.** No pan, no zoom, no gimbal, no in-camera stabilisation or digital crop.
- Same device, lens, zoom, focus and resolution as the chessboard clip in
  `docs/CALIBRATION_CAPTURE.md` — that is the only way the focal length becomes a fact
  instead of `fx = hypot(w, h)`.
- Whole body in frame **at every instant**, including the jump apex and the moment he is
  lying down: standing height about **60-70 % of frame height**, with margin above the head
  at the apex. A performer who clips the top of frame for two frames destroys the root
  solve for twenty.
- 1080p minimum, 4K better; **50 or 60 fps** (we deliver 30, and the kick apex lasts ~4
  frames at 30).

**The room**

- Plain, matte, uniform floor; plain wall behind. No mirrors, windows with daylight,
  patterned wallpaper, or high-contrast clutter inside the frame.
- Even, diffuse light; no hard shadow across the performer; exposure locked. Shutter fast
  enough (≈1/250) that the kicking leg and the trailing hair/hands are not smeared — motion
  blur is what breaks limb tracking on the fast frames.
- Performer in a single flat colour distinct from floor and wall. The reason our current
  clip defeats ReID is that both men wear black on a dark floor; a pale kit fixes it for
  free.

**The performance** (one take, ~8 s, then repeat twice)

1. 1 s standing neutral, facing the camera at 3/4.
2. Walk in two steps, plant.
3. Jump: both feet leave the floor, body goes horizontal, **kick apex held for 2-3 frames**.
4. Land on the back, hold, roll to one knee.
5. Stand up fully and settle for 1 s — the last second is what makes D14 testable.

Add a turn (walk across, turn 180°, walk back) in the second take: yaw is what the current
clip only barely provides, and it is what exposed the 826° accumulation.

## Bottom line

Do not spend more time searching. Either accept the 720p two-man clip and keep the tail
defects documented as footage limits, or shoot the spec above — the second option is the
only one that makes D14, D15, D16 and the missing focal length go away at once.
