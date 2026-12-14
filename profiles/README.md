# Profiles · the director's taste

Taste lives in files, not code. Three independent choices plus project overrides:

| Layer | Sets | Files | Available |
| --- | --- | --- | --- |
| **Type** | Conventions of the deliverable | `types/<type>/profile.json`, `directing.md` | `movie` |
| **Style** | Directing choices: what the audience learns when, cut motivation, pacing, sound | `styles/<type>/<style>/style.json`, `style.md`, `evidence/` | `movie/suspense`, `movie/comedy` |
| **Look** | Rendering: palette, light, texture, character design, image prompt words | `looks/<look>/look.json`, `look.md` | `realistic`, `anime` |
| **Overrides** | This film's own decisions | `01_direction/direction.json` in the production | — |

The `.json` file is what agents apply. The `.md` file explains it with examples; when they disagree, the JSON wins and the `.md` is corrected.

## How the layers combine

Load order: **type → style → look → project overrides**. To resolve:

- **Objects merge key by key.** A later layer's value for a key replaces the earlier one (`shot_length_frames.typical` in a style replaces the type's).
- **These lists accumulate** instead of replacing: `cut_motivation_rules`, `anti_patterns`, `review_questions`, `examples`. A style adds to the type's rules; it never deletes them.
- **Every other list or value replaces.**
- A look sets only look fields (`palette`, `lighting`, `texture`, `character_design`, `scale_rules`, `image_prompt`, `h3_visual_words`, plus its own `anti_patterns` and `review_questions`). A style never sets look fields, and a look never sets directing fields.
- An override in `direction.json` applies only to the shots or scenes it names.

`scripts/profile.py resolve <production>` will print the resolved profile (spec: `core/specs/step3.md`). Until it exists, read the three JSON files in load order and apply these rules by hand.

## Versions

Every profile file has a semver `version`. Every shot records the versions it was made under. Changing a profile mid-production produces a proposal against approved work, never a silent change.

## What every style must contain (decision D4)

Scene-intention requirements (from the type), `audience_knowledge`, `pacing`, numeric ranges (shot length, holds), preferred camera moves as growth in frame, sound rules, `cut_motivation_rules`, `anti_patterns`, worked examples with their exceptions, and review questions. The test: two different agents given the same screenplay and profile choose similar cuts.

## The worked examples

The movie type and both styles use the owner's full Lion & Mouse beat list (`examples/lion-and-mouse-full/00_brief/brief.md`). The same beats, read as suspense and as comedy, show what a style changes while the plot and geography stay fixed.
