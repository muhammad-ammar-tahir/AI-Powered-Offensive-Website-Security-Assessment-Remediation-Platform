---
name: Obsidian Sentinel
colors:
  surface: '#0f131c'
  surface-dim: '#0f131c'
  surface-bright: '#353943'
  surface-container-lowest: '#0a0e17'
  surface-container-low: '#181b25'
  surface-container: '#1c1f29'
  surface-container-high: '#262a34'
  surface-container-highest: '#31353f'
  on-surface: '#dfe2ef'
  on-surface-variant: '#bbc9cd'
  inverse-surface: '#dfe2ef'
  inverse-on-surface: '#2c303a'
  outline: '#859397'
  outline-variant: '#3c494c'
  surface-tint: '#2fd9f4'
  primary: '#8aebff'
  on-primary: '#00363e'
  primary-container: '#22d3ee'
  on-primary-container: '#005763'
  inverse-primary: '#006877'
  secondary: '#cebdff'
  on-secondary: '#381385'
  secondary-container: '#4f319c'
  on-secondary-container: '#bea8ff'
  tertiary: '#61f6b9'
  on-tertiary: '#003825'
  tertiary-container: '#3dd99e'
  on-tertiary-container: '#005a3e'
  error: '#ffb4ab'
  on-error: '#690005'
  error-container: '#93000a'
  on-error-container: '#ffdad6'
  primary-fixed: '#a2eeff'
  primary-fixed-dim: '#2fd9f4'
  on-primary-fixed: '#001f25'
  on-primary-fixed-variant: '#004e5a'
  secondary-fixed: '#e8ddff'
  secondary-fixed-dim: '#cebdff'
  on-secondary-fixed: '#21005e'
  on-secondary-fixed-variant: '#4f319c'
  tertiary-fixed: '#68fcbf'
  tertiary-fixed-dim: '#45dfa4'
  on-tertiary-fixed: '#002114'
  on-tertiary-fixed-variant: '#005137'
  background: '#0f131c'
  on-background: '#dfe2ef'
  surface-variant: '#31353f'
typography:
  headline-lg:
    fontFamily: Inter
    fontSize: 30px
    fontWeight: '700'
    lineHeight: 36px
    letterSpacing: -0.025em
  headline-lg-mobile:
    fontFamily: Inter
    fontSize: 24px
    fontWeight: '700'
    lineHeight: 30px
    letterSpacing: -0.02em
  headline-md:
    fontFamily: Inter
    fontSize: 20px
    fontWeight: '600'
    lineHeight: 28px
    letterSpacing: -0.015em
  headline-sm:
    fontFamily: Inter
    fontSize: 16px
    fontWeight: '600'
    lineHeight: 24px
    letterSpacing: -0.01em
  body-lg:
    fontFamily: Inter
    fontSize: 16px
    fontWeight: '400'
    lineHeight: 24px
    letterSpacing: 0em
  body-md:
    fontFamily: Inter
    fontSize: 14px
    fontWeight: '400'
    lineHeight: 20px
    letterSpacing: 0em
  body-sm:
    fontFamily: Inter
    fontSize: 12px
    fontWeight: '400'
    lineHeight: 18px
    letterSpacing: 0.01em
  label-lg:
    fontFamily: Inter
    fontSize: 14px
    fontWeight: '500'
    lineHeight: 20px
    letterSpacing: 0.01em
  label-md:
    fontFamily: Inter
    fontSize: 12px
    fontWeight: '500'
    lineHeight: 16px
    letterSpacing: 0.02em
  mono-md:
    fontFamily: JetBrains Mono
    fontSize: 13px
    fontWeight: '400'
    lineHeight: 20px
    letterSpacing: 0em
  mono-sm:
    fontFamily: JetBrains Mono
    fontSize: 12px
    fontWeight: '500'
    lineHeight: 16px
    letterSpacing: 0.02em
rounded:
  sm: 0.125rem
  DEFAULT: 0.25rem
  md: 0.375rem
  lg: 0.5rem
  xl: 0.75rem
  full: 9999px
spacing:
  gutter: 1.25rem
  margin: 1.5rem
  space-xs: 0.25rem
  space-sm: 0.5rem
  space-md: 1rem
  space-lg: 1.5rem
  space-xl: 2rem
---

## Brand & Style

This design system is crafted for a dark, modern cybersecurity operational dashboard serving a Head of Security overseeing an AI Security Assessment Platform. The brand personality is authoritative, precise, and vigilant—evoking calm operational control under high-stakes conditions.

The visual language blends **Corporate / Modern** structure with **Low-Contrast Outlines** and subtle **Tonal Layers**, creating an airy yet data-dense environment. It avoids bright gradients, playful illustrations, and cartoon icons, relying instead on crisp Lucide-style line iconography, disciplined typography, and semantic color coding. Every surface and token is engineered to reduce eye strain during extended monitoring while ensuring critical findings, AI-specific telemetry, and compliance states stand out immediately.

## Colors

The palette is anchored in deep slate neutrals with high-contrast semantic accents reserved strictly for actionable states, telemetry, and risk signaling.

- **Base & Surface Neutrals:** The primary canvas uses `#090d16` (slate-950), establishing a deep, low-glare operational backdrop. Elevated card surfaces sit at `#0f172a` (slate-900), separated by crisp `#1e293b` (slate-800) borders. Secondary text and muted metadata use `#94a3b8` (slate-400) for clear hierarchy without competing with primary data.
- **Primary (`#22d3ee` / cyan-400):** Reserved for primary actions, active navigation states, interactive highlights, and key focus rings.
- **Secondary (`#a78bfa` / violet-400):** Dedicated to AI-related elements, model assessment badges, prompt-injection telemetry, and automated agent indicators.
- **Semantic Status Accents:**
  - **Critical / High Risk (`#ef4444` / red-500):** Used for critical findings, failed security gates, and immediate remediation alerts.
  - **Warning / Medium Risk (`#fbbf24` / amber-400):** Used for warnings, pending reviews, and configuration drift.
  - **Resolved / Pass (`#34d399` / emerald-400):** Used for verified controls, passing assessments, and resolved findings.

Semantic colors should be applied sparingly—primarily as 1px borders, status dots, pill backgrounds at 10–15% opacity, and crisp icon strokes—to preserve the calm, disciplined aesthetic.

## Typography

The typographic system pairs **Inter** for all interface headings, body copy, and navigation with **JetBrains Mono** for technical identifiers, hashes, timestamps, and telemetry values.

- **Headings:** Tight tracking (`-0.025em` on `headline-lg`) and bold weights (`700`) give dashboard titles and KPI figures crisp authority.
- **Body & Metadata:** `body-md` (`14px`) serves as the default operational reading size, while `body-sm` (`12px`) in muted slate-400 handles secondary descriptions and table subtitles.
- **Monospace Telemetry:** All finding IDs, model hashes, CVE references, and IP addresses must use `mono-md` or `mono-sm` with tabular numerals enabled to ensure vertical alignment in dense tables.

## Layout & Spacing

The dashboard uses a **12-column fluid grid** with `1.25rem` (20px) gutters and `1.5rem` (24px) outer canvas margins, balancing high information density with breathing room.

- **Desktop (`>= 1280px`):** Full 12-column grid with a persistent collapsible left navigation rail. KPI summary cards typically span 3 columns (4-up), while primary assessment tables and threat-trend charts span 8 and 4 columns respectively, or 12 columns for full-width audit logs.
- **Tablet (`768px - 1279px`):** Reflows to an 8-column grid; KPI cards stack 2-up (4 columns each), and secondary side-panels stack below primary charts.
- **Mobile (`< 768px`):** Collapses to a single-column stack with `1rem` (16px) outer margins and `space-md` (`1rem`) vertical gaps between cards.

Card interiors use generous padding (`space-lg` / `1.5rem` or `1.25rem`) to keep dense operational data from feeling cramped.

## Elevation & Depth

Visual hierarchy is achieved through **Tonal Layers** and **Low-Contrast Outlines** rather than heavy drop shadows.

- **Surface Tiers:** The `#090d16` base canvas sits behind `#0f172a` card containers, creating a clear, quiet separation.
- **Borders:** Every card, table container, and input field is defined by a crisp `1px` border in `#1e293b` (slate-800).
- **Interactive Glow:** On hover, interactive cards and primary action buttons exhibit a subtle, diffused cyan-tinted outer glow (`0 0 20px -5px rgba(34, 211, 238, 0.15)`) paired with a slight border shift toward `rgba(34, 211, 238, 0.4)`, signaling interactivity without breaking the flat, disciplined surface plane.

## Shapes

The system adopts a **Soft** (`roundedness: 1`) geometric language—precise enough for a technical security tool, yet modern and approachable.

- **Cards & Panels:** Use `rounded-xl` (`0.75rem` / 12px) for primary containers and metric cards.
- **Buttons & Inputs:** Use `rounded-lg` (`0.5rem` / 8px) for form controls, action buttons, and dropdowns.
- **Status Pills & Badges:** Use `rounded-full` for severity pills, AI-model tags, and compliance status indicators to create immediate visual contrast against rectangular data tables.

## Components

All components use **Lucide-style 1.5px stroke line icons** and adhere strictly to the dark slate surface and semantic accent rules.

- **Buttons:**
  - *Primary:* Solid `#22d3ee` (cyan-400) background with `#090d16` (slate-950) bold text, `rounded-lg`, and subtle cyan hover glow.
  - *Secondary / Ghost:* Transparent or `#0f172a` background with `1px` `#1e293b` border, `#f8fafc` text, transitioning to `#1e293b` on hover.
  - *Destructive:* `#ef4444` (red-500) at 15% opacity background with `1px` `#ef4444` border and `#ef4444` text.
- **Cards:** `#0f172a` (slate-900) background, `1px` `#1e293b` (slate-800) border, `rounded-xl`, `p-5` or `p-6` (`1.25rem`–`1.5rem`) padding, and subtle cyan border/glow on hover for clickable cards.
- **Data Tables:** Clean horizontal row dividers (`1px` `#1e293b`), no vertical cell borders. Header labels use `label-md` uppercase in `#94a3b8` (slate-400). Finding IDs, model hashes, and timestamps render in `mono-md`.
- **Status Pills & Chips:** `rounded-full` badges with `1px` semantic borders and 10–15% opacity semantic fills (e.g., Critical in `#ef4444`, Warning in `#fbbf24`, Pass/Resolved in `#34d399`, AI-Element in `#a78bfa`).
- **Input Fields & Filters:** `#090d16` (slate-950) background, `1px` `#1e293b` border, `rounded-lg`, `#22d3ee` focus ring.
- **Checkboxes & Radio Buttons:** `1px` `#1e293b` border on `#090d16` fill; checked states fill with `#22d3ee` and a `#090d16` crisp checkmark.
- **AI Assessment Telemetry Bars:** Compact horizontal progress/risk bars using `#a78bfa` (violet-400) for AI confidence/coverage and `#ef4444` / `#fbbf24` / `#34d399` for risk distribution.