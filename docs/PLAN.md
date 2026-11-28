# MOSAIC Mobile UX & Apple HIG Polish Plan (`max-width: 780px`)

## Goal
Resolve all four mobile visual bugs across `/map`, `/plan`, `/`, and `/itinerary` on small viewports (`<= 780px`), elevate `.v3-rail` to a persistent iOS-style floating frosted-glass bottom tab bar, and refine typography, spacing, materials, and touch feedback under `/apple-design` principles without altering desktop (`>= 781px`) or `/prototype` layouts.

---

## 1. Root Causes & Mobile UX Architecture

| Area | Observed Root Cause | Mobile Architecture Fix |
| --- | --- | --- |
| **1. Map obscured on `/map`** | In `apps/web/app/delhi/delhi.css` (`@media(max-width:780px)`), `.atlas` switches to `display: flex; flex-direction: column; height: auto;` while `.maplibre-host` (`z-index: 0`) stays `position: absolute; inset: 0;`. Consequently, `.map-dock` (`width: 100%`) and `.atlas-right-stack` (`z-index: 2..3`) stack vertically over 100% of the MapLibre canvas. | Introduce a `.atlas-map-viewport` wrapper inside `.atlas` around `.maplibre-host`, `.map-fallback-note`, `.atlas-right-stack`, and `.atlas-tools`. On desktop (`>= 781px`), `.atlas-map-viewport` uses `display: contents` (zero layout change). On `<= 780px`, `.atlas` stacks `.atlas-map-viewport` (`position: relative; height: clamp(330px, 44dvh, 400px); border-radius: var(--r-card); overflow: hidden;`) *above* `.map-dock` (rendered as a clean translucent control sheet below the map with zero map coverage). `.map-layers` stays compact in the top-right corner of `.atlas-map-viewport`, and `.map-inspector` renders cleanly below `.map-layers` or as a dismissible compact card without hiding `.map-dock`. |
| **2. Top rail scrolls away** | On `<= 780px`, `.v3-rail` is `position: relative; top: 0;` at the top of `.v3-frame`, scrolling out of reach. Also `apps/web/app/layout.tsx` omits `viewportFit: 'cover'`, preventing `env(safe-area-inset-bottom)` from resolving on notched phones. | Export `viewport: Viewport = { width: 'device-width', initialScale: 1, viewportFit: 'cover' }` in `apps/web/app/layout.tsx`. On `<= 780px`, fix `.v3-rail` as a floating frosted-glass bottom pill (`position: fixed; bottom: max(10px, env(safe-area-inset-bottom)); left: 12px; right: 12px; z-index: 40; border-radius: var(--r-pill);`) with `backdrop-filter: blur(20px) saturate(180%)`, top-edge specular highlight, `>= 48px` tap targets, and rounded `.navigation-lens` (`border-radius: var(--r-pill)`). Add `.delhi` bottom scroll clearance `padding-bottom: calc(92px + env(safe-area-inset-bottom))` (preserving `.delhi:has(.entry-scene) { padding-bottom: 0 }` and `.delhi-workspace[hidden]` hiding the rail during entry). |
| **3. `/plan` input overflow & stacked checkbox** | In `delhi.css`, `.v3-panel label` (`display: grid`, specificity `0,1,1`) overrides `.step-free-toggle` (`display: flex`, specificity `0,1,0`), forcing the checkbox onto its own row above the label. `input[type="datetime-local"]` overflows `.v3-panel` on narrow grids because WebKit/Chromium intrinsic min-width resists `1fr` without `min-width: 0` on ancestors and `max-width: 100%; overflow: hidden;` containment. `.v3-tabs` (`width: fit-content; border-radius: 22px`) feels oversized on narrow phones. | Use `.v3-panel label.step-free-toggle { display: flex; align-items: center; gap: 10px; min-height: 44px; }` with `flex: none; width: 18px; height: 18px;` on the checkbox. Enforce `min-width: 0; max-width: 100%;` on `.v3-columns > *`, `.v3-panel`, `.v3-panel label`, and `input[type="datetime-local"] { display: block; width: 100%; max-width: 100%; min-width: 0; }`. Compact `.v3-tabs` on `<= 780px` (`width: 100%; border-radius: 18px;`) with responsive flex/pill buttons (`padding: 7px 11px; font-size: 13px; min-height: 44px;`). |
| **4. Overlapping `TripTravelFigure` labels** | In `apps/web/app/delhi/map-canvas.tsx` (`TripTravelFigure`), a fixed `viewBox="0 0 310 74"` places all leg labels on `y={20}` and all stop labels on `y={59}` with `Math.max(46, ...)` segment width—guaranteeing text collisions on `Walk 329 m · 4 min` / `B 620DOWN · 9 min` and `Starting point` / `Rail Bhawan Me`. | Refactor `TripTravelFigure` into a collision-free two-part figure: (a) a crisp proportional SVG route track (`viewBox="0 0 320 28"`, colored mode lines + start/transfer/end nodes only—zero overlapping SVG text), paired with (b) a semantic, responsive HTML/CSS leg-chip strip (mode icon/color dot + concise route & duration badge) and an ordered stop-breadcrumb row (`flex-wrap` / grid with `min-width: 0` and clean ellipsis) inside `.travel-figure`. Zero text overlap at `320px–1440px` and full Dynamic Type scaling. |
| **5. Breathability & Apple HIG polish** | Oversized headings (`.delhi h1` `44px+`, `.map-dock h2` `40px` at `<= 550px`, `.water-pocket h1` `64px`), heavy padding/radii (`--r-card: 28px`, `--r-panel: 32px`), missing `:active` press response, and missing reduced-transparency fallback on the floating bottom rail. | Apply `/apple-design` optical typography scale on `<= 780px` (tighter negative tracking `-0.025em`, proportional `clamp()` sizes: `.delhi h1` `28–36px`, `.water-pocket h1` `42–56px`, `.map-dock h2` `24–30px`, `.v3-panel h2` `22–28px`), tighten radii (`--r-card: 20px; --r-panel: 22px; --r-input: 13px;`) & `.v3-panel`/`.page-intro`/`.v3-header` spacing, add pointer-down `:active { transform: scale(0.97); transition: transform 100ms ease-out; }` (guarded by `prefers-reduced-motion: no-preference`), and add `@media (prefers-reduced-transparency: reduce)` / `(prefers-contrast: more)` solid surface rules for `.v3-rail`. |

---

## 2. Parallel Phase 2 Agent Assignments

### Track A — `frontend-specialist` (Shell, Navigation, Styles & Safe Areas)
**Owned files:** `apps/web/app/layout.tsx`, `apps/web/app/delhi/delhi.css`, `apps/web/app/(delhi)/home.css`, `apps/web/app/nav-water.css`, `apps/web/app/delhi/shell.tsx`
1. **`layout.tsx`**: Export `viewport: Viewport = { width: 'device-width', initialScale: 1, viewportFit: 'cover' }` so `env(safe-area-inset-*)` works on mobile browsers.
2. **Floating Bottom Glass Tab Bar (`delhi.css`, `nav-water.css`, `shell.tsx`)**:
   - Move `.v3-rail` at `@media (max-width: 780px)` to `position: fixed; bottom: max(10px, env(safe-area-inset-bottom)); left: 12px; right: 12px; width: auto; z-index: 40; border-radius: var(--r-pill);` with translucent dark navy glass (`backdrop-filter: blur(20px) saturate(180%)`, top specular hairline, layered shadow).
   - Keep 6-column equal grid (`grid-template-columns: repeat(6, minmax(0, 1fr))`), `min-height: 48px` tap targets (`>= 44px`), icon-only labels below `480px` (with `aria-label` intact), and `border-radius: var(--r-pill)` on `.delhi .liquid-navigation .navigation-lens` at `<= 780px`.
   - Ensure `.v3-rail` stays hidden when `.delhi-workspace[hidden]` is active during the opening/entry sequence, and add `.delhi` bottom padding `calc(92px + env(safe-area-inset-bottom))` at `<= 780px` (excluding `.delhi:has(.entry-scene)`).
   - Add solid high-contrast fallback for `.v3-rail` under `@media (prefers-reduced-transparency: reduce), (prefers-contrast: more)`.
   - Verify `nav-water.css` changes are either scoped under `.delhi` or safe for `/prototype` (`.rail` in `globals.css`).
3. **Mobile Map Stack & Breathability (`delhi.css`, `home.css`)**:
   - Style `.atlas-map-viewport` (`display: contents` on `>= 781px`; `position: relative; height: clamp(330px, 44dvh, 400px); border-radius: var(--r-card); overflow: hidden;` on `<= 780px`) and style `.map-dock` below it as a clean frosted sheet (`width: 100%; margin: 0; padding: 16px;`).
   - Keep `.atlas-right-stack` compact and top-right inside `.atlas-map-viewport` on mobile (`width: auto; max-width: calc(100% - 24px); top: 10px; right: 10px;`), and ensure `.map-inspector` stays readable without overflowing the viewport.
   - Fix `.v3-panel label.step-free-toggle` specificity (`display: flex; align-items: center; gap: 10px;`), `datetime-local` containment (`min-width: 0; max-width: 100%;`), compact `.v3-tabs`, scaled mobile headings/radii/padding (`delhi.css` & `home.css`), and instant `:active` scale feedback under `prefers-reduced-motion: no-preference`.

### Track B — `performance-optimizer` (Interactive Map, Route Diagram, Motion & GPU Audit)
**Owned files:** `apps/web/app/delhi/map-canvas.tsx`, `apps/web/app/delhi/travel.tsx`, `apps/web/app/liquid-motion.tsx`
1. **Map Viewport Wrapper (`map-canvas.tsx`)**:
   - Wrap `.maplibre-host`, `.map-fallback-note`, `.atlas-right-stack`, and `.atlas-tools` inside `<div className="atlas-map-viewport">` inside `<section className="atlas">`, keeping `<div className="map-dock">` as a sibling right after `.atlas-map-viewport`.
   - Verify the existing `ResizeObserver` on `containerRef` (`map.resize()`) cleanly updates MapLibre dimensions when switching between desktop and mobile viewports.
2. **Collision-Free `TripTravelFigure` (`map-canvas.tsx`)**:
   - Replace the overlapping SVG `<text>` layers (`y={20}` / `y={59}` in `viewBox="0 0 310 74"`) with a clean proportional SVG track (mode-colored segments + start/transfer/end nodes) plus responsive non-overlapping HTML leg chips (`Walk 329 m · 4 min`, `Bus 620DOWN · 9 min`) and stop sequence rows inside `.travel-figure` (matching styles in `delhi.css`).
3. **Plan Form & Motion Efficiency (`travel.tsx`, `liquid-motion.tsx`)**:
   - Audit `travel.tsx` (`datetime-local`, `.step-free-toggle`, `.v3-tabs`, `.saved-pill-row`) for any inline width/flex constraints on narrow screens (`390px`) and ensure zero horizontal overflow.
   - Audit `LiquidNavigation` in `liquid-motion.tsx` on mobile: verify `ResizeObserver` / `measure()` handles orientation/breakpoint switches and `navigation-lens` alignment inside the horizontal floating pill (`translate3d` compositor-only transforms, `pointerType === 'touch'` skip, `prefers-reduced-motion: reduce` instant snap).
   - Confirm all mobile animations/transitions use only compositor properties (`transform`, `opacity`, `scale`) and no layout-thrashing loops run on mobile scroll.

### Track C — `test-engineer` (Static Checks, Build & Mobile Browser Verification)
**Depends on:** Track A + Track B completion.
1. **Static & Security Gates**:
   - `cd apps/web && npm run typecheck` (`tsc --noEmit` → 0 errors).
   - `cd apps/web && npm run build` (production webpack build → exit 0).
   - `python .agent/skills/vulnerability-scanner/scripts/security_scan.py .`
   - `python .agent/skills/lint-and-validate/scripts/lint_runner.py .`
2. **Headless Chromium Responsive Verification (`390x844` mobile & `1280x800` desktop)**:
   - Start `apps/web` dev/production server and capture screenshots across `/`, `/map`, `/plan`, and `/itinerary` (or active trip steps view with `TripTravelFigure`) at `390x844` (`hasTouch: true`) and `1280x800`.
   - Assert programmatically via Playwright/DOM inspection:
     - `document.documentElement.scrollWidth <= window.innerWidth` (zero horizontal overflow on all tested routes at `390x844`).
     - `.atlas-map-viewport` bounding box height `>= 320px` and zero overlap between `.map-dock.getBoundingClientRect()` and `.maplibre-host.getBoundingClientRect()` at `390x844`.
     - `.v3-rail` is `position: fixed`, stays anchored near the bottom viewport edge after `window.scrollTo(0, 600)`, every `.v3-rail .nav-item` height/width `>= 44px`, and bottom CTA/content is not occluded at max scroll.
     - `.step-free-toggle` checkbox and label share the same horizontal band (`Math.abs(checkboxRect.top - labelRect.top) < 16`) and `input[type="datetime-local"].getBoundingClientRect().right <= panelRect.right`.
     - `TripTravelFigure` leg/stop elements have zero bounding-box intersections.
     - Desktop `1280x800` (`/map`, `/plan`, `/prototype`) preserves existing sidebar rail and overlay map dock layout.

---

## 3. Rollback & Safety Notes
- **Desktop Preservation (`>= 781px`)**: All mobile layout and typography overrides MUST live inside `@media (max-width: 780px)` (or `@media (max-width: 550px)` / `(max-width: 480px)`) and `.atlas-map-viewport { display: contents; }` on desktop so desktop grid, sidebar `.v3-rail`, and overlay `.map-dock` remain bit-for-bit intact.
- **`/prototype` Preservation**: Do not alter `.rail` or `.app` rules in `apps/web/app/globals.css`; scope any `LiquidNavigation` lens radius/mobile adjustments to `.delhi` in `delhi.css` (or additive classes) so `/prototype` is unaffected.
- **Accessibility & Motion**: Preserve `aria-label`, `aria-current="page"`, keyboard `:focus-visible` outlines, `prefers-reduced-motion: reduce`, `prefers-reduced-transparency: reduce`, and `prefers-contrast: more`.
- **Clean Rollback**: Changes are isolated to CSS/TSX presentation layers (`layout.tsx`, `delhi.css`, `home.css`, `nav-water.css`, `shell.tsx`, `liquid-motion.tsx`, `map-canvas.tsx`, `travel.tsx`) with no backend, API, or schema changes; any single track can be reverted cleanly via `git checkout -- <file>`.
