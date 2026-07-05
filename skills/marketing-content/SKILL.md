---
name: marketing-content
description: >-
  Write the caption, hashtag set, keywords, geotag, and posting calendar for a Reel
  or post following the Instagram playbook (hard 5-hashtag cap, keyword-SEO, local
  geotag). Use when packaging content for posting or planning a content calendar.
allowed-tools: Read, Glob, Grep, Write, Edit
---

# Marketing content packaging

Package a Reel/post for maximum organic reach. This produces the caption + hashtags + geotag +
calendar. It does NOT post anything.

**Read `brand.md` (your project root) first** for voice, audience, positioning, hashtag pools, and
geotag policy.

## Source of truth (read every time — don't reinvent the rules)
Your `brand.md` is canonical for voice, tag pools, geotag policy, and which funnel/phase a post serves.
If it and this file ever disagree on a brand-specific rule, `brand.md` wins.

## The rules that matter (2026)
- **Hard 5-hashtag cap.** Instagram/Reels strip or demote posts over 5 tags. Use **3 to 5**,
  hyper-local/niche, and **rotate them** (identical repeated sets read as spam).
- **Keywords drive discovery, not hashtags.** The algorithm reads caption words, on-screen text,
  and spoken/transcribed audio. A keyword-rich caption beats a hashtag pile.
- **Geotag:** follow the geotag policy in `brand.md`. Common pattern: a local/venue geotag when the goal
  is local reach, and no geotag when the goal is broad/national reach (a local pin caps national reach).

**Which audience/phase?** Pick tags, keywords, geotag, and skew per the audience/funnel section of your
`brand.md`. Match the tags and keywords to the post's actual topic and target viewer.

## Caption structure (three parts)
1. **Hook + primary keyword** — first ~60 to 80 chars (the visible line before "…more"). Lead with the
   search words a target viewer would type for this topic.
2. **Value / context** — next ~100 to 200 chars: the relatable payoff, or what the product is + the one
   reason to care (follow the positioning guardrails in `brand.md`).
3. **One specific CTA** — a single clear ask (a comment prompt, "follow the build", a waitlist link, etc.),
   per `brand.md`.

Voice: follow the voice spec in `brand.md`. Common defaults: **zero em/en dashes**, texting cadence, no
filler. Audience skew: follow the audience/funnel section of `brand.md`.

## Hashtag pool (pick 3 to 5, rotate)
Pull the tag pools from your `brand.md` and match them to the post's topic and phase. General guidance:
- Match the tags to the actual post; don't force off-topic brand/local tags on.
- Rotate sets across posts (identical repeated sets read as spam).
- Skip giant generic tags (`#dating`, `#love`) — you drown.

## Also specify (the skipped free-reach steps)
- On-screen keyword text overlay, keywords spoken aloud, auto-captions ON, strong first frame.

## Output template
```
[HOOK LINE — keyword + curiosity, before "…more"]

[1 to 2 sentences: what the product is + the one reason the target viewer cares.]

[CTA — one ask]

#Tag1 #Tag2 #Tag3 #Tag4 #Tag5   ← 3 to 5, rotated
```
Plus: ✅ geotag (per brand.md)  ✅ on-screen keyword text  ✅ keywords spoken  ✅ auto-captions.

## Posting calendar
When asked for a calendar, lay out which drafted Reels post on which days, keep the hashtag sets
rotating across posts, and follow the gating in `brand.md` (nothing goes live before whatever milestone
it names). Save to `marketing/calendar.md` (or a dated calendar file).

## Save to
Caption/hashtag drafts: `marketing/scripts/` alongside the script, or `marketing/captions/`.
Calendar: `marketing/calendar.md`.
