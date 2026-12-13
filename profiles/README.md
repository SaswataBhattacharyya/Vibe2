# Profiles · the director's taste

Taste lives in files, not code. Three independent choices plus project overrides:

| Layer | Sets | Files | First ones (build step 3) |
| --- | --- | --- | --- |
| **Type** | Conventions of the deliverable | `types/<type>/profile.json`, `directing.md` | `movie` |
| **Style** | Directing choices: what the audience learns when, cut motivation, pacing, sound | `styles/<type>/<style>/style.json`, `style.md`, `evidence/` | `movie/suspense`, `movie/comedy` |
| **Look** | Rendering: palette, texture, character design, lighting language | `looks/<look>/look.json`, `look.md` | `realistic`, `anime` |
| **Overrides** | This film's own decisions | `01_direction/direction.json` in the production | — |

**Load order:** type → style → look → project overrides. A later layer wins on a conflict. Style and look never set each other's fields.

**Versions.** Every profile file has a semver `version`. Every shot record stores the versions it was made under. Changing a profile mid-production produces a proposal against approved work, never a silent change.

**What every style must contain** (decision D4): scene-intention requirements, numeric ranges (shot length, holds, camera movement as subject growth in frame over a beat), `cut_motivation_rules`, per-style `anti_patterns`, worked examples with their exceptions, and the review questions. The test: two different agents given the same screenplay and profile choose similar cuts.

**Worked example shared by suspense and comedy:** the Lion & Mouse catch, with geography and plot fixed (see the plan's "One scene, two readings").

The folders below are empty until build step 3.
