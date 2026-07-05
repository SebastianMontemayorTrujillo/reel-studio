---
name: reel-scripting
description: >-
  Turn a marketing concept into a shootable Instagram/TikTok Reel: hook, spoken
  script, on-screen text, and a shot list, in your brand's voice. Use when writing
  or polishing a Reel/short script.
allowed-tools: Read, Glob, Grep, Write, Edit
---

# Reel scripting

Convert a concept into a **shootable Reel**: a scroll-stopping hook, a tight spoken
script, matching on-screen text, and a shot list the creator can film in one take.
Output is prep, never published (see the reel-producer agent's rules).

**Read `brand.md` (your project root) first** for voice, audience, and positioning.

## Read first
- `${CLAUDE_PLUGIN_ROOT}/doctrine/hooks.md` + `${CLAUDE_PLUGIN_ROOT}/doctrine/scripting.md` — the distilled hook + retention doctrine
  (the content consultant's brain). Pull named archetypes from here instead of improvising the swing each time.
- Your `brand.md` — the persona, pillars, and which funnel this reel serves. Start from a concept there
  (or a new one you're given) and follow its audience/funnel section.

## Voice (hard rules — copy fails review if broken)
Follow the voice spec in your `brand.md`. Some common defaults:
- **Person:** follow the Person setting in `brand.md` (some brands narrate as "I", some as "we"). A
  personal-brand talking-head reel is often first-person "I" (the creator is the character); brand/product
  copy is often "we". Let `brand.md` decide.

Universal (these are common defaults — see `brand.md` for any brand-specific overrides):
- **ZERO em/en dashes.** Use periods, commas, or "to" for ranges.
- Irreverent, casual, texting cadence. Sounds human, not AI. No startup filler ("game-changer",
  "hand-picked", "You're all set").
- Positioning: follow the positioning guardrails in `brand.md` (how to describe the product, what not to
  over-promise).

**Audience:** follow the audience/funnel section of `brand.md` — don't default to a skew it doesn't call for.

## The format to output (per Reel)

**Title / concept + bucket** (which content bucket it serves, per `brand.md`).

**Hook (0 to ~1.7s)** — the first spoken line AND the first on-screen text. Viewers decide
in ~1.7s, so front-load the keyword + curiosity. Lead with words the target viewer would *search*.
**Give 3 to 5 hook options spanning the spectrum** so you can test and
pick: a **bold / ragebait swing**, a **targeted / curiosity** line, and a **from-the-heart confessional**.
Note if a hook **reuses a proven winner** (re-running a hook that worked is expected, not lazy). The lever
is an **emotional rollercoaster > pure ragebait** — write the range and let the numbers decide.
**Pull named archetypes from `${CLAUDE_PLUGIN_ROOT}/doctrine/hooks.md`** (the distilled catalog) rather than improvising each
swing; the spectrum posture is in your `brand.md`.
Keep the **face visible in the first ~3s** and put the hook TEXT at the **TOP of the frame over the
face, never covering it**. A face-less opener (or one where text/a card sits over the face) makes
scrollers bail. B-roll that still shows the face is fine.

**Spoken script** — line by line, ~15 to 30s of talking max. Conversational, in-voice.
Say the keywords out loud (auto-captions get transcribed and indexed).
**One idea at a time.** When a beat shows a dense visual (a chart, a list, a comparison), the spoken
line must VERBALIZE where to look, e.g. over a 6-row chart say out loud "we're going with number one,
Men's Lust" so the viewer knows what to read. The VO drives the visual, never the reverse — do not
make the viewer parse a dense card on their own while you talk past it.

**On-screen text** — the text overlays keyed to each beat (most Reels are watched on mute, and
the algorithm reads on-screen text). Keep each overlay short. Put a keyword in the first frame.
Opening hook text goes at the **TOP of the frame over the face**, not centered over it. For a dense
card (chart/list), reveal or highlight only the one row the VO is naming, on its word, so the viewer
parses one thing at a time.

**Filming setup** — state the on-camera rig for THIS reel so it's shot right: lighting,
room/background, framing, and delivery tone. **Default to the intimate confessional rig** (dark room, one
key light on the face, sit at eye level and close, talk to one viewer like a 2am confession) unless the
concept calls for a different look. See your `brand.md` for the on-camera rig doctrine.

**Shot list** — numbered shots: what's on camera, framing, any B-roll, and any screen-recording
of the product. Keep it filmable solo in one sitting.

**Editing handoff** — scripting stops at the words + shot list. The actual cut (timeline, dead-space
trims, b-roll cadence, caption chunks, music) is the `reel-editing` skill's job — it turns this
script into a `build.md` you or Vyra executes. Here, just flag any beat that needs a specific
b-roll clip or a hard hook cut so `reel-editing` honors it.

**Caption + hashtags** — hand off to the `marketing-content` skill for the final caption,
5-hashtag set, and geotag; here just note the intended primary keyword and CTA.

## Save to
`marketing/scripts/YYYY-MM-DD-<slug>.md`. One file per Reel (or one batch file per shoot).
