# iLit visual style

The look of Home, Research (search and reader) and the Workbench. One stylesheet holds it:
`backend/pages/ilit_style.css`. It is loaded after every other page style, and before the phone layout, so it wins where
two rules meet. Pages built from a Python string add it with `backend/pages/ilit_style.py` (`inject_style`).
The proposal and its reasons are in the project files (`ui-overhaul-2026-12-28`).

## Rules
- Restyle what is live. No new layout or features without Daniel asking. One format for every decision.
- Two families: IBM Plex Sans (interface) and Newsreader (page and case titles, decision text). Upright and italic files are in `site_assets/fonts`.
- Nothing under 16px. A test fails if a page style sets a smaller size.
- Colour always means something, and the same thing everywhere: gold is a cited case, purple is a statute, green is a tag.
  The switch above the text, the mark in the text and the item in the side panel use the same three colour names
  (`--ilit-case`, `--ilit-law`, `--ilit-tag`), so changing one changes all three. Blue is a link, an action or the current tab.
- Court and outcome are boxes because they are read first. Everything else on a facts line is plain text.
- Two corner sizes: 4px for controls and boxes, 6px for panels. No shadows, gradients, tracked capitals or decorative icons.
- Outcomes always carry their words: "Individual won" (red) and "Government won" (green), the colours Daniel chose on 2027-01-01. The words are the same everywhere.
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
| Government won | green `#12805c` |
| Individual won | red `#8a2f0a` |
| Overturned on appeal (warning) | red `#8a2f0a` |
| Chart bar / track | `#2f5f95` / `#e3e8ee` |
| Cited case fill / line / ink | `#f8e6a7` / `#d3b04a` / `#4f3d0c` |
| Tag fill / line / ink | `#ccebd5` / `#7fbc94` / `#124a2c` |
| Court box: SCC / FCA / FC | ink / `#2f5d75` / `#5f6f80` |

The old names (`--teal`, `--rust`, `--green`, `--red`, `--muted`...) still exist in older rules. `ilit_style.css` points them at the
colours above, so `--teal` and `--rust` now mean the link blue and `--green` and `--red` mean the two outcome colours.

## Parts
- Top bar: white, name on the left, links straight after it, current page bold with a blue underline. Who is signed in is at the far right.
- Buttons: one filled blue action (`Search cases`, `Save to Workbench`); everything else outlined.
- Search: one list with lines between decisions, the same on a phone. On very wide screens the list stops at 1920px.
- Reader: the open decision is exactly one screen tall; only the text and the side panel scroll.
  - Case family is in the side panel (About), right under the outcome: one row per decision, citation then what happened.
    The full court name, date and title show on hover. A family of more than seven shows six and folds the rest.
  - The decision text fills its pane. There is no inner sheet. The type grows with the pane (19px to 24px), and a line stops
    at 60em so it stays readable. Paragraph numbers hang in their own column, and headings, quotes and text share one left edge.
  - The blue line beside a paragraph means other decisions cite it.
- Intelligence tab: the live layout restyled. Each section folds from its heading; the three count tiles stay shown.
  A tab row with only one tab is not drawn.
- Bug button: small, white, on the right edge, inside the page margin.
