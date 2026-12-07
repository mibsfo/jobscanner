# JobScanner design system

Operate-mode dashboard for triaging roles, in Apple's macOS/iOS app language: quiet
surfaces, system type, one blue accent, color reserved for meaning (match quality).

## Tokens (`web/css/app.css`)

| Token | Light | Dark |
| --- | --- | --- |
| `--bg` | #f5f5f7 | #0e0e10 |
| `--surface` | #ffffff | #1c1c1f |
| `--text` / `--text-2` | #1d1d1f / #5f5f66 | #f5f5f7 / #b0b0b6 |
| `--accent` | #0068d6 | #3b9bff |
| High match | ink #146c2e on #e2f5e7 | ink #6fdc8c on green 16% |
| Medium match | ink #8a5a00 on #fff2d1 | ink #ffcf5c on amber 15% |
| Low match | ink #5f5f66 on #ececf0 | ink #b0b0b6 on white 8% |

Match is always color **and** text ("High match", "Medium match", "Low match").

- Type: system stack (SF Pro on Apple devices), one family; tabular numerals for counts.
- Shape: cards and sheets 18px, controls 10px, pills and badges fully round.
- Icons: Phosphor (regular + fill), vendored in `web/vendor/phosphor`.
- Light is the default; the toggle stores the choice in localStorage.

## Layout

- Desktop (>900px): sidebar navigation, sticky frosted toolbar, card grid (auto-fill, min 330px, up to 4 columns).
- Mobile: single-column cards, horizontally scrolling filter row, bottom tab bar, detail as a bottom sheet.

## Motion

Custom ease-out `cubic-bezier(0.23, 1, 0.32, 1)`, UI transitions under 300ms.
- Cards stagger in (28ms apart) when you switch views, not on every filter change.
- A card leaving the current view scales down with a slight blur; the grid then reflows via View Transitions.
- Status menu scales from its trigger; detail sheet slides with the drawer curve.
- Theme toggle: circular reveal from the button.
- `prefers-reduced-motion` removes movement; `prefers-reduced-transparency` removes blur.
