# Library · the four direction settings and the model rules

Shared across projects. A project never reads this folder while it runs: it pins versions and copies them into `<production>/settings/pinned/` (spec `core/specs/rev6.md` §3).

| Kind | Decides | Shipped |
| --- | --- | --- |
| **Type** | The deliverable: length, aspect, structure, narration, hard limits | `normal` (narrative film) |
| **Genre** | What the audience is promised to feel and how information is released; set per scene as percentages | `normal` (straight drama), `suspense`, `comedy` |
| **Style** | How the director tells any story: shot length, scale mix, camera, lens, cutting | `normal` (classical continuity) |
| **Look** | How it is rendered: palette, light rendering, texture, character design | `normal` (photoreal), `anime` |
| **Model rules** | Grammar of each target model's prompt | `h3`, `image`, `first-frame`, `blender`, `bgm` |

Which setting may set which field is in `core/ownership.json`. Load order: type → style → genre (lead genre whole, numbers blended) → look → project overrides → owner edits.

## Rules

- **`normal` never changes in place.** Only a Vibe2 release adds a new `normal` version. Nothing is learned into it: fork a named preset first.
- **A version folder is frozen.** A change is a new folder: patch for wording, minor for a new or changed rule, major for a rule that reverses an old one.
- **A custom preset is its parent plus differences.** `fields` holds only what it changes; `"<list>__remove"` drops an inherited list item.
- **New versions reach a project only by choice**, through the setting-change popup.
- **`preset.json` wins over `rules.md`.** Every version has a `changelog.md` entry.

## Where the 0.x profiles went

| Profiles 0.2.0 | Library 1.0.0 |
| --- | --- |
| `types/movie` | `types/normal` (deliverable and limits) and `styles/normal` (camera, coverage, cutting) |
| `styles/movie/suspense` | `genres/suspense` |
| `styles/movie/comedy` | `genres/comedy` |
| `looks/realistic` | `looks/normal` |
| `looks/anime` | `looks/anime` |

Productions made with the 0.x profiles keep them as pinned snapshots (`preset_format: "profiles-0"`) until the owner upgrades them.
