<!--
  brand.md — your brand config for the reel-studio pipeline.

  HOW TO USE:
  1. Copy this file to the ROOT of the project where you'll be making reels, named `brand.md`.
       cp brand.example.md ../brand.md      (or just create ./brand.md in your project)
  2. Fill in every {{PLACEHOLDER}} with your own answers. Delete the guidance comments.
  3. That's it. Every skill in this plugin reads `brand.md` first, so your voice, audience,
     positioning, and look flow into every script it writes, every caption, every cover.

  The reel-studio skills contain the *method* (Mino Lee's MVES editing SOP, hook/scripting/
  packaging doctrine). THIS file contains the *brand* — the part that's yours. Keep the two
  separate and you can reuse the whole pipeline for any account.

  The example values shown after each `>` are one real filled-in answer, for reference only.
  Replace them.
-->

# brand.md

## Who you are

**Brand / creator name:** {{BRAND_NAME}}
> e.g. "Loop" — a note-taking app for students

**One-line pitch (what it is, in a sentence):** {{PITCH}}
> e.g. "An app that turns your lecture recordings into flashcards automatically."

**Are you the on-camera character, or is this a faceless brand account?** {{CREATOR_OR_BRAND}}
> e.g. "On-camera founder — I'm the face." OR "Faceless brand account, no single person."

## Who you're talking to

**Target viewer (the person scrolling who should stop):** {{AUDIENCE}}
> e.g. "A college student cramming for finals, scrolling at 1am." Be specific — one person.

**Are you running more than one content funnel?** {{FUNNELS}}
> Most creators have ONE. If you have two (e.g. a broad personal brand AND a narrow
> product-launch push to a specific city/niche), describe each and the RULE for which
> posts belong to which, so the skills don't mix them. Leave "just one" if that's you.
> e.g. "Just one — broad reach, students everywhere."

## Voice (this is law — caption + script copy must obey it)

**Person:** {{PERSON}}
> "I" (you're the character in your own talking-head) or "WE" (brand voice). Pick one as the
> default and note any exception. e.g. "First-person 'I' in talking-head reels; 'we/Loop' in
> the app/CTA copy."

**Banned punctuation / tics:** {{BANNED}}
> e.g. "ZERO em dashes (—) or en dashes (–) anywhere — a real viewer said dashes 'look AI.'
> Use periods, commas, or 'to' for ranges." (Strongly recommended — this one's near-universal.)

**Words / phrases to cut (filler that reads as fake):** {{FILLER_BLOCKLIST}}
> e.g. "hand-picked", "game-changer", "You're all set", "revolutionary", "seamless".

**Cadence / register:** {{CADENCE}}
> e.g. "Casual, texting cadence. Short sentences. Talk like you're explaining to a friend."

## Positioning guardrails (what NOT to claim)

**Sell it as:** {{POSITIONING_YES}}
> e.g. "It saves you time on busywork." — the honest, provable frame.

**Never say / never promise:** {{POSITIONING_NO}}
> e.g. "Don't say 'it studies for you.' Don't promise features that aren't shipped yet."

## Series / challenge label (optional — for covers)

**Do your covers use a recurring badge?** {{SERIES_LABEL}}
> e.g. "Yes — a tilted 'Day N' where N is my posting-streak day." OR "No badge." The
> create-thumbnail skill uses this. Leave "No badge" if you don't do a series.

## Look (visual tokens — the create-thumbnail + reel-animation skills read these)

**Accent color (hex):** {{ACCENT_COLOR}}
> e.g. "#4F46E5" (an indigo). One signature color.

**Text/ink color & background feel:** {{INK_AND_BG}}
> e.g. "Near-black ink #111 on warm off-white #FAF7F2. Light mode, editorial."

**Cover text style:** {{COVER_STYLE}}
> e.g. "One big word in white with a heavy black outline, slightly tilted. Nothing else."

**Font vibe:** {{FONT}}
> e.g. "A clean geometric sans for everything; a heavier weight for the cover word."

## Output location

**Where should the pipeline write files (assets, reels, research)?** {{OUTPUT_DIR}}
> Default is `marketing/` inside your project. The scripts write to `./marketing/...` relative
> to wherever you run them (or to `$REEL_STUDIO_ROOT` if you set that env var). Leave the
> default unless you have a reason to change it. e.g. "marketing/ (default)."
