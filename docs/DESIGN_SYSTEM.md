# FINORA — Design & Motion System

## Principles

1. **Precision over spectacle.** Every animation explains, navigates or confirms. Nothing loops for its own sake.
2. **Figures are sacred.** Tabular numerals everywhere. Counters always land on the exact value. Charts never distort values for effect.
3. **Restrained glass.** Translucency, blur and a hairline border, with no neon glows. Text contrast never depends on what is behind the glass.
4. **Accessible by construction.** WCAG 2.1 AA contrast in both themes (verified by automated axe tests), a visible focus ring, a skip link, full keyboard support, and respect for reduced motion.

## Tokens — `frontend/src/app/globals.css`

| Token | Dark | Light | Use |
|---|---|---|---|
| `--bg` | midnight `oklch(.145 .012 240)` | paper `oklch(.982 .004 160)` | page |
| `--bg-elevated` / `--bg-sunken` | graphite | white / mist | cards, inputs |
| `--surface` | graphite @ 55% | white @ 72% | glass panels |
| `--text` / `--text-muted` / `--text-subtle` | 0.96 / 0.72 / 0.64 L | 0.20 / 0.47 / 0.51 L | hierarchy (subtle ≥ 5:1) |
| `--accent` | emerald `.79 .15 163` | emerald `.48 .12 163` | primary actions, focus |
| `--teal`, `--violet` | secondary light sources | | illustration, data series |
| `--positive` / `--negative` / `--warning` | | | money in / out / caution |

Light-theme values were chosen by computing WCAG ratios (e.g. accent text on the accent tint is 5.2:1, white on accent is 6.0:1) and are guarded by `e2e/a11y.spec.ts`.

The theme is set by `<html data-theme>` and the motion mode by `<html data-motion>`, both applied by a pre-paint script.

**Type:** Geist Sans and Geist Mono. Headlines use negative tracking (−0.025 to −0.035em). Small-caps labels use 0.14em tracking in uppercase.

**Radius:** sm 8, md 12, lg 16, xl 22 px.

## Motion — `frontend/src/lib/motion.ts`

| Token | Value |
|---|---|
| Durations | instant 80 ms · fast 160 · base 260 · slow 420 · cinematic 900 |
| Easing | `outExpo [.16,1,.3,1]` (entrances) · `inOutQuint` (camera/story) · `standard [.2,0,0,1]` |
| Springs | `snappy` (toggles, buttons) · `smooth` (cards, layout, nav indicator) · `gentle` (large surfaces) · `counter` |
| Stagger | tight 30 ms · base 50 · relaxed 80 |

**Modes** (user setting, persisted to the account):

- **Cinematic:** fuller blur and fade entrances, WebGL at higher pixel ratio, 3D where available.
- **Balanced (default):** premium transitions with a capped pixel ratio.
- **Minimal:** near-instant transitions. WebGL is replaced by a static CSS rendering and `MotionConfig reducedMotion="always"` applies.

The OS `prefers-reduced-motion` setting always wins.

**Performance rules:** animate only `transform`, `opacity` and `filter`. Pointer effects are rAF-throttled. WebGL pauses off-screen and on hidden tabs (IntersectionObserver plus `visibilitychange`), and its pixel ratio adapts to CPU core count. Animations never block input.

## Components

| Component | Notes |
|---|---|
| `Button` | variants primary/secondary/ghost/outline/danger; `loading`; optional `magnetic` pull (off in minimal mode) |
| `Input`, `Field`, `Select`, `PasswordInput` | labelled, `aria-invalid`, animated inline errors with `role=alert` |
| `Card` | glass, cursor-following spotlight via CSS variables (no re-renders) |
| `Segmented` | radio-group semantics, shared-layout sliding indicator |
| `Switch` | Radix switch with spring thumb |
| `Modal` | Radix dialog with spring entrance/exit, focus-trapped |
| `AnimatedNumber` | counts up once in view; screen readers get only the final value |
| `Skeleton` | shimmer (disabled in minimal mode) |
| `CommandPalette` | Ctrl/⌘+K, cmdk, navigation + appearance + account actions |
| `ShaderOrb` | custom GLSL fragment shader (raw WebGL, ~0 KB dependency), cursor-lit, CSS fallback |
| `AmbientBackground` | mesh gradient, fine grain, cursor light; pure CSS |

## Charts and data visualisation

Charts live in `frontend/src/components/charts/`. `spec.ts` turns each API chart (`{id, title, type, data, meta}`) into one of a few forms: cartesian (bar, horizontal bar, line, area, stacked area), donut, heatmap, calendar, ranked list, waterfall, Sankey, treemap or empty. `charts.tsx` renders them with Recharts.

**Palette tokens** (defined in `globals.css`; light and dark each have their own validated steps):

| Token | Use |
|---|---|
| `--series-1` … `--series-8` | Categorical identity, assigned in a **fixed order** (blue, orange, teal, amber, pink, green, violet, red). Never cycled: a 9th category folds into "Other" (`--chart-other`). A filter that removes series doesn't recolour the ones that remain |
| `--seq-1` … `--seq-7` | Sequential single-hue (blue) ramp for magnitude, e.g. heatmaps and calendar. Light→dark in light mode, reversed in dark mode |
| `--chart-grid`, `--chart-axis`, `--chart-ink-2` | Recessive grid, axis lines and secondary text |
| status colours (`--positive`, `--warning`, `--negative`) | Reserved for budget and health status, always with a text label, never used as a series colour |

**Rules every chart follows:**

- One y-axis. Two measures at different scales are shown as two charts.
- Thin marks: 2px lines, rounded bar ends anchored to the baseline, a 2px surface gap between donut segments.
- A legend when there are two or more series. Labels and values use text tokens, never the series colour.
- A hover tooltip on every mark.
- A **table view** toggle on every chart card, so each figure can be read without colour or a pointer.
- Empty data shows an empty state, never placeholder numbers.
- Long category labels are truncated with an ellipsis (the full name is in the tooltip and table). Horizontal bar charts size their height to the number of rows.
