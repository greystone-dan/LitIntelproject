# iLit visual style

The look of Home, Research (search and reader) and the Workbench. One stylesheet holds it:
`backend/pages/ilit_style.css`. It is loaded after every other page style, and before the phone layout, so it wins where
two rules meet. Pages built from a Python string add it with `backend/pages/ilit_style.py` (`inject_style`).
The proposal and its reasons are in the project files (`ui-overhaul-2026-12-28`).

## Rules
- Restyle what is live. No new layout or features without Daniel asking. One format for every decision.
- Two families: IBM Plex Sans (interface) and Newsreader (page and case titles, decision text). Upright and italic files are in `site_assets/fonts`.
- Nothing under 16px. A test fails if a page style sets a smaller size.
- Hairlines, not cards. No pills, shadows, gradients, tracked capitals, coloured left bars or decorative icons.
- Outcomes always carry their words: "Individual won" and "Government won". The words are the same everywhere.
  The old "Government lost" is gone.
- Case type labels stay hidden (PR 954).

## Colours
| Use | Value |
|---|---|
| Ink (all text) | `#1c2630` |
| Secondary ink | `#3d4a57` |
| Lines | `#cdd5dc`, strong `#8795a3` |
| Link and primary action | `#1b4f8f` (links underlined) |
| Page / surface | `#f3f5f7` / `#ffffff` |
| Individual won | `#12805c` |
| Government won | `#8a2f0a` |
| Chart bar / track | `#2f5f95` / `#e3e8ee` |

The old names (`--teal`, `--rust`, `--green`, `--red`, `--muted`...) still exist in older rules. `ilit_style.css` points them at the
colours above, so `--teal` and `--rust` now mean the link blue and `--green` and `--red` mean the two outcome colours.

## Parts
- Top bar: white, name on the left, plain links on the right, current page bold with an ink underline.
- Buttons: one filled blue action (`Search cases`, `Save to Workbench`); everything else outlined. 2px corners.
- Reader: white title block, left panel (About, Authorities, Intelligence), decision text on a white sheet in Newsreader 19px.
- Intelligence tab: the live layout restyled. Each section folds from its heading; the three count tiles stay shown.
- Bug button: small, white, bottom right, in the same two families.
