# Faceless Factory: a multi-agent YouTube video pipeline with human approval gates

I built Faceless Factory to take a long-form YouTube video from idea to scheduled upload without a team of editors.

- **Before:** more than 20 hours of work per long video.
- **Now:** under 2 hours for a long video, under 30 minutes for a short.
- **Output so far:** 15 long-form videos shipped, 3 channels in different niches run from one app, each with its own visual style, voice and rules.

This repository is a **showcase**: the design, the key ideas, and a few real modules. It is not the full engine, which is private. The modules are excerpts and are not runnable on their own.

## How it works

```mermaid
flowchart LR
  A[Topic] --> B[Titles + thumbnails] --> C[Script] --> D[Voiceover] --> E[Pictures] --> F[Edit + sound] --> G[Render] --> H[Upload]
  A -. check .-> X
  B -. check .-> X
  C -. check .-> X
  E -. check .-> X
  G -. check .-> X
  X{{Cross-model check}} --> Y[Approve / Redo]
  Y --> A
```

Eight stages, run by specialized agents. After each one, the work stops at a gate.

## Four ideas that made it fast

**1. Approve or Redo at every step** ([docs/APPROVE_OR_REDO.md](docs/APPROVE_OR_REDO.md), [src/approvals.py](src/approvals.py))
A human signs off at each stage with one tap. Approve moves on at once. Redo starts the work again and sends it back. Nothing uploads without an explicit yes. Every flag shows exactly where: the picture, or a timestamp that jumps the player to the spot, so I never watch a whole video to find a problem.

**2. Check before you spend** ([src/gates.py](src/gates.py))
A gate map lists what must pass before each costly step. Check the text before paying for a voiceover. Check the picture before assembling. Check the volume before rendering. This stopped the most expensive mistakes: re-rendering twice, and paying for the same step twice.

**3. A different model checks the work.** The model that made a step is never the one that checks it. One model family drafts and the other reviews. Only a clear error that names where it is can block a step. Everything else is a note or a small tweak, saved and never blocking. A checker that hits its plan limit makes the check wait. The maker never stands in for it. Every check is logged (stage, model, seconds, errors) so I can see which checks earn their place.

**4. A self-fix loop** ([src/autofix.py](src/autofix.py))
A bad picture is not sent back to me. The factory looks at each shot with several checks, confirms any defect with a second independent look, then remakes the shot with the reason attached. A picture that passes is cleared without a tap from me. This audit loop, run after every video, is what took the time from 25 hours to under 2.

## Cost tracking ([src/costs.py](src/costs.py))
Every video logs what it cost in money, people's minutes and machine time, so the factory can see what to cut.

## What's in this repo
| Path | What it is |
|---|---|
| `docs/APPROVE_OR_REDO.md` | The rule every step follows |
| `src/approvals.py` | Records my approval for exactly what I was shown |
| `src/gates.py` | The check-before-you-spend gate map |
| `src/autofix.py` | The self-fix loop for pictures |
| `src/costs.py` | Cost and time per video |

## About
Built by Brookz (Ibrahim Ali), with Claude Code and Codex. More at brookzlab.com.

Source excerpts are shared for review. All rights reserved.
