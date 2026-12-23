# Content doctrine — your in-house content consultant

_Status: **active, canonical**._

**Source and permissions.** Aiden Johnston’s original Reel Studio plugin
includes these notes distilled from Mino Lee’s content course. They are
shared here with permission. The [MIT License](../LICENSE) covers Reel Studio’s
software. Redistributing the notes in this directory outside the course
community requires Mino Lee’s permission. [Original terms](https://github.com/AidenJohnston/reel-studio/blob/c07939d43c32ed7559f3d85c7dd399b8f02b2ed7/README.md#credits--licensing)

This tree is the distilled **content-creation doctrine** that the reel skills read before writing a hook or
a script. It is the "brain" of an in-house content consultant.

## Why this exists (the thesis)

Course chatbots that answer over raw call transcripts (RAG) have two structural limits they'll admit to:
they're **lossy** (chunking dilutes the intuition — "I get the words, not always the vibe"), and they carry
**no durable context about you** ("every session I start mostly fresh" — you get "frameworks applied to a
stranger").

This doctrine beats that on both axes:

1. **Distill, don't RAG.** Take the full course material and compress it, by judgment, into a compact body of
   doctrine *in plain prose* — the same move that produces a good editing SOP. Distillation beats chunking on the
   "vibe" axis because it's a judgment call, not a similarity score.
2. **Fuse with your brand.** Every framework here is meant to be annotated with how it maps to YOUR brand —
   your pillars, your voice, your proven winners (kept in your `brand.md`) — so output never reads as
   "applied to a stranger."

## The two non-negotiable rules for every entry

Every framework distilled into these files carries two things RAG cannot produce:

- **Reconciliation.** Check the framework against real evidence (your own posts, your breakout reels, your
  measured results). Agree → mark high-confidence. Conflict → log it in [DECISION-LOG.md](DECISION-LOG.md)
  and rule on it; never silently paste a claim that fights the data.
- **Fusion.** Give at least one worked example rewritten in your voice, mapped to a named pillar from your
  `brand.md`.

## Distill, don't dump (IP + quality)

The source course is paid IP. Its raw material (PDFs, docs, call transcripts) should live **outside version
control** and is **never committed**. Only *the synthesis* — these files, in distilled prose — is tracked.
This is both an IP-hygiene rule and a quality rule: the compression IS the value.

## Files

| File | What it holds |
|---|---|
| [hooks.md](hooks.md) | The hook archetype catalog — the consultant's core. |
| [scripting.md](scripting.md) | Script + retention structures (arcs, open loops, payoff, CTA). |
| [packaging.md](packaging.md) | Cover / title / caption psychology. |
| [growth-psychology.md](growth-psychology.md) | Parasocial/character, series, cadence, creator leverage. |
| [DECISION-LOG.md](DECISION-LOG.md) | Where a framework conflicts with real evidence, and the ruling. |

The file split flexes with what the source material actually contains — this is the target set, not a rigid
contract. Add a domain file when a body of doctrine outgrows a section.

## How the pipeline uses it

- Skills read these files from `${CLAUDE_PLUGIN_ROOT}/doctrine/` — e.g. the reel-scripting skill reads
  `hooks.md` + `scripting.md` before generating.
- Each skill also reads your `brand.md` (kept at your project root) for the persona, pillars, and funnel the
  reel serves. The doctrine holds the *method*; `brand.md` holds the part that's yours.
- As your own breakout data accumulates, **your real results outrank these priors** — update entries and log
  the shift in `DECISION-LOG.md`.

## Related
- Your `brand.md` — the persona, pillars, funnel rules, and voice this doctrine serves. Every skill reads it
  first.
