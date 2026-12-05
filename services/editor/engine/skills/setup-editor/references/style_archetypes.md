# Motion & Visual Style Archetypes

Use these five distinct starting directions during `setup-editor` Phase 4 to help the user discover and refine their channel's visual language. **Never lock the user into one preset** — treat these as concrete conversation starters, render real stills of 2–3 candidates, and remix typography, palette, surfaces, and spring feel through multiple rounds of feedback until they love how it looks.

---

## Archetype 1: Editorial Paper & Ink (Warm Light Canvas)
**Best for:** Deep-dive essays, strategy breakdowns, product design, research, document-heavy workflows.
- **Vibe:** Crisp print magazine meets clean technical diagramming. High-contrast ink on warm off-white paper, thin hairline rules, subtle warm accent highlights.
- **Google Font Pairing:**
  - Display / Headlines: `Instrument Serif` or `Fraunces` (700) paired with `Plus Jakarta Sans` (500–700)
  - Labels / Data: `JetBrains Mono` (600)
- **Palette (`theme.ts`):**
  - `bg`: `#F7F5F0` | `CANVAS_BG`: `radial-gradient(1200px 800px at 50% 20%, #FFFFFF 0%, #EFECE4 85%)`
  - `surface`: `rgba(255, 255, 255, 0.94)` | `surfaceBorder`: `rgba(24, 24, 27, 0.12)`
  - `text`: `#141413` | `muted`: `rgba(20, 20, 19, 0.68)` | `ink`: `#FFFFFF`
  - `accent`: `#D94E28` (vermilion) or `#1D6F5E` (forest)
- **Motion Physics:** Composed, zero-bounce editorial settle (`SPRING_IN = { damping: 24, stiffness: 165, mass: 0.85 }`). Line rules draw smoothly left-to-right; cards rise 20 px with crisp opacity fade.

---

## Archetype 2: Minimalist Keynote (Deep Obsidian & Pure Typography)
**Best for:** Founder updates, product launches, clean coding tutorials, high-clarity explainers.
- **Vibe:** Clean keynote restraint — generous negative space, razor-sharp sans-serif hierarchy, solid matte surfaces with ultra-subtle 1 px inner borders, zero neon glow.
- **Google Font Pairing:**
  - Display & UI: `Plus Jakarta Sans` or `Inter` (500, 700, 800) with tight `-0.035em` headline tracking
  - Mono: `IBM Plex Mono`
- **Palette (`theme.ts`):**
  - `bg`: `#0A0A0C` | `CANVAS_BG`: `radial-gradient(1100px 750px at 50% 18%, #17181D 0%, #09090B 80%)`
  - `surface`: `rgba(24, 25, 30, 0.92)` | `surfaceBorder`: `rgba(255, 255, 255, 0.09)`
  - `text`: `#F8FAFC` | `muted`: `rgba(248, 250, 252, 0.66)` | `ink`: `#09090B`
  - `accent`: `#F59E0B` (warm amber), `#10B981` (emerald), or `#38BDF8` (clean sky)
- **Motion Physics:** Weighty, confident deceleration (`SPRING_IN = { damping: 21, stiffness: 180, mass: 0.8 }`). Words reveal cleanly by phrase; numbers tick smoothly with `Easing.out(Easing.exp)`.

---

## Archetype 3: Swiss Grid & Technical Blueprint
**Best for:** Engineering architecture, benchmarks, DevOps/AI pipelines, finance/quant, CLI & code walkthroughs.
- **Vibe:** Precision instrumentation — visible subtle grid hairlines, corner registration ticks, monospace step indices (`01 // INPUT`), sharp `8px`–`12px` corners instead of pill shapes, high-information density without clutter.
- **Google Font Pairing:**
  - Display / Headlines: `Space Grotesk` (700)
  - Body & Technical Labels: `IBM Plex Mono` or `JetBrains Mono` (500, 700)
- **Palette (`theme.ts`):**
  - `bg`: `#0C1015` | `CANVAS_BG`: subtle `48px` grid CSS background over `#0C1015`
  - `surface`: `rgba(17, 23, 31, 0.95)` | `surfaceBorder`: `rgba(148, 163, 184, 0.20)`
  - `text`: `#F1F5F9` | `muted`: `#94A3B8` | `ink`: `#0C1015`
  - `accent`: `#22C55E` (terminal green) or `#FF6B2C` (industrial orange)
- **Motion Physics:** Snappy, mechanical precision (`SPRING_IN = { damping: 20, stiffness: 260, mass: 0.65 }`). Connectors draw along orthogonal 90-degree paths; badges snap on in 6 frames.

---

## Archetype 4: Warm Studio & Tactile Cards
**Best for:** Creator businesses, design/creative tools, lifestyle tech, approachable tutorials, storytelling.
- **Vibe:** Cozy, approachable, tactile — rich espresso/charcoal or warm sand backdrop, generous `28px`–`36px` rounded cards, soft layered drop shadows, playful spring micro-overshoot on badges and icons.
- **Google Font Pairing:**
  - Display / Headlines: `Outfit` or `Bricolage Grotesque` (700, 800)
  - Body: `DM Sans` (500, 700)
- **Palette (`theme.ts`):**
  - `bg`: `#161311` | `CANVAS_BG`: `radial-gradient(1200px 800px at 50% 25%, #26201C 0%, #14110F 80%)`
  - `surface`: `rgba(38, 32, 28, 0.92)` | `surfaceBorder`: `rgba(255, 244, 230, 0.12)`
  - `text`: `#FDF8F3` | `muted`: `rgba(253, 248, 243, 0.70)` | `ink`: `#161311`
  - `accent`: `#FB923C` (tangerine) + `ACCENT2`: `#FBBF24` (honey)
- **Motion Physics:** Lively tactile bounce (`SPRING_IN = { damping: 14, stiffness: 195, mass: 0.7 }`, `SPRING_POP = { damping: 11, stiffness: 230, mass: 0.65 }`). Step cards cascade in with subtle `1.5deg` tilt-to-zero settle.

---

## Archetype 5: Custom Brand / Reference Remix
**Best for:** Users who already have a website, brand palette, design tokens, or 1–2 favorite channels whose pacing/typography they admire.
- Ask the user for:
  1. Their website URL, hex colors, or brand font names (or a screenshot placed in the chat).
  2. What they like *specifically* about any reference style (e.g., *"fast kinetic type on key claims"*, *"clean dark flowcharts"*, *"warm paper diagrams"*) — extract the **principles** (contrast, pacing, layout density, motion physics) and design an **original** component family tailored to their brand.

---

## Core Graphic Pack to Co-Design in Phase 4

Once the user picks and approves their visual direction (`theme.ts`), build and preview a cohesive **6-component starter library** in `remotion/src/motion/graphics/` (registered in `graphics/index.ts`):

1. **`callout` (Side-Column Anchor):** Compact headline + accent tag + optional subtitle/badge for `side: "left" | "right"` while the speaker stays on camera.
2. **`steps` / `checklist` (Side or Full-Frame):** Numbered 2–4 step progressive reveal where each step lights up on its spoken `cues` timestamp!
3. **`comparison` (`scene-compare`):** Clean two-column contrast scene (before vs after, manual vs automated, cost/time comparison) with staggered entrance.
4. **`metric` (`AnimatedCounter`):** Big high-impact number/stat readout (`3.4x`, `42 ms`, `$0 -> $5k`) with unit label and context subline.
5. **`scene-flow` (Full-Frame Diagram):** 3–4 node architecture or process pipeline on `<Stage>` with animated connectors lighting up on spoken `cues` + `<SpeakerPip>`.
6. **`scene-spotlight` (`FocusFrame` Real Screenshot):** Displays an actual project screenshot/artifact with slow Ken Burns push-in and callout highlights — essential for authentic, non-generic hooks!
7. **`chapters.tsx` (`ChapterCardA` / `ChapterCardB`):** Styled to match the exact typography, borders, and spring feel of their chosen pack.
