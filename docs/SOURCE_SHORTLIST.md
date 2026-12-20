# Replacement source footage — what was searched, what was measured

Question: the supplied dropkick clip is too ambiguous; find a clearer one with a static
camera, preferably a dropkick. This records every candidate found and why it was kept or
rejected, so the search is not repeated from scratch.

Method: `tools/source_candidate_scan.py` (new). For each candidate it reports

* **camera** — median/p95 frame-to-frame global shift in pixels (phase correlation) and
  the number of cut-like events. A locked camera reads ~0 px and 0 cuts.
* **people per frame** — how often MediaPipe sees one body versus two or none, i.e. how
  ambiguous the frame is for a single-performer pipeline.
* **airborne kicks** — windows where the torso is past 45° *and* the feet are clear of
  the floor line by more than 10 % of frame height.

Reproduce any row:

    .venv-pose/bin/python tools/source_candidate_scan.py CLIP \
        --model models_cache/pose_landmarker_heavy.task \
        --out out/source_scan_NAME.json --stride 3 --num-poses 2 --width 640

Raw results are `out/source_scan_*.json`.

## Measured candidates

| candidate | licence | format | camera (median / p95 / cuts) | people per frame | move | verdict |
|---|---|---|---|---|---|---|
| `media/dropkick_source.webm` (**current**) | CC BY 3.0, ROEwrestling | 1280×720, 50 fps, 5.4 s | **0.08 px / 0.32 px / 0 cuts** | 1 person on 80 %, 2 on 23 frames | **dropkick, 3.32–4.00 s** | **keep** — best of everything measured |
| Commons `Dropkick - pro wrestling move.webm` | CC BY 3.0, ROEwrestling | same | same | same | same | **identical file** (1,637,859 B) — not a replacement |
| MJF vs Ken Broadway (HOG) | CC BY 3.0 | 1920×1080, 24 fps, 14.8 min | 1.2 px / 195 px / 72 cuts | — | matches | reject: handheld multicam |
| Will Ospreay vs Amazing Red | CC BY 3.0 | 1920×1080, 30 fps, 33.3 min | 11.6 px / 234 px / 129 cuts | — | matches | reject: handheld multicam |
| Heavyweight Wrestling, Manchester 1937 | public domain | 640×480, 25 fps, 118 s | 5.9 px / 135 px / 109 cuts | 1 on 74 %, 2 on 83 frames | **2 dropkick windows: 87.4 s, 89.0 s** | reject: edited newsreel, 480p B&W |
| Danno O'Mahony vs Chief Little Wolf 1935 | public domain | 640×480, 25 fps, 196 s | 4.8 px / 86 px / 50 cuts | — | — | reject: edited newsreel |
| Joe Savoldi vs Man Mountain Dean 1934 | public domain | 640×480, 25 fps, 58 s | 15.4 px / 121 px / 26 cuts | — | — | reject: edited newsreel |
| Red Black & Blue on Classic Wrestling | CC BY 3.0 | 640×480, 30 fps, 30 s | not static | pose found on only 20 % of frames | — | reject: cuts + tiny subject |
| Kukkiwon Taekwondo Demonstration | public domain | 1920×1080 (AV1), 50 fps, 56 s | 18.8 px / 191 px / 77 cuts | — | jumping kicks | reject: handheld, edited |
| Pexels 6296285 "a man kicking" | Pexels licence | 1080×1920, 25 fps, 5.9 s | 2.2 px / 5.9 px / **0 cuts** | **1 on 100 %** | standing roundhouse at a bag | reject: wrong move |
| Pexels 6005331 "girl taekwondo" | Pexels licence | 720×1280, 25 fps, 12 s | 5.0 px / 25 px / 7 cuts | **1 on 100 %** | standing karate kicks | reject: wrong move |
| Motion Array 825396 "Pro Wrestling Dropkick" (paid) | commercial, ~$ | 3840×2160, 25 fps, 8 s | — (verified from preview) | 2–4 | dropkick **montage** | reject: multi-cut edit, not a single take |

Also searched and found to contain **no dropkick at all**: Pexels (catalogue search on
"dropkick" and "flying kick" — 24 results, all bag work, sparring or skateboarding),
Mixkit (`dropkick`, `flying-kick`, `jump-kick` all return zero clips), Coverr, and
Commons category `Dropkicks` (38 files: one webm — the current clip — plus still images
and GIFs). Pixabay and the premium libraries were checked only through web search
results, not a catalogue search, because both block unauthenticated access.

## What the measurements actually say

1. **The current clip's camera is already static.** 0.08 px median, 0.32 px p95, zero
   cuts, over 135 samples — better than every alternative measured, including the paid
   one. "Find a static camera" is not fixable by replacing this file; it is already the
   best available in that respect.
2. **The ambiguity is framing, not camera.** The performer's hip-to-ankle span is 22 % of
   frame height (~158 px at 720p, 0.22 of frame), he sits low-centre with a second man
   and a wall edge in the same frame, and 23 of 136 sampled frames contain two people.
   That is what makes the track ambiguous — measured in D16.
3. **Free stock has no dropkick.** The closest clean footage is a single-subject studio
   kick (Pexels 6005331) — static-ish, plain background, full body, one body per frame —
   but it is a standing kick, which does not carry the airborne/horizontal phase the
   pipeline is being asked to reproduce.
4. **Every published wrestling match is edited.** Even 1930s-40s public-domain matches
   are newsreels with 26–109 cuts; modern CC-BY indies are handheld multicam. Only
   locked-off studio footage survives the static test, and none of it is a dropkick.

## Recommendation, in order

1. **Shoot a 6–10 s reference** (cheapest fix, removes every defect class):
   tripod, 50–60 fps, 1080p or better, one performer, plain background, camera 4–6 m
   away at chest height, whole body plus 20 % margin in frame at all times, and the
   performer's path kept clear of the frame edges. That single change fixes D16's cause
   (identity ambiguity) rather than compensating for it.
2. **If it must come from the library**, license a dropkick and ask for the **raw take**,
   not the montage: the Motion Array clip is 8 s of cuts between several matches.
3. **If free is mandatory**, keep `media/dropkick_source.webm` and treat ambiguity as a
   pipeline problem — the `track` fixes in `mocap/engines.py` already remove the wrong-
   person window, and D16 records the residual.

Not checked: whether a paid library other than Motion Array sells a single-take dropkick
(Adobe Stock and Storyblocks were not searched — they require an account to preview).
