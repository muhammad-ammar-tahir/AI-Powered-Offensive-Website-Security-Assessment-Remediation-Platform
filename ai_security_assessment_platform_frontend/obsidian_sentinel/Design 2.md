---
name: "AegisAI Security Platform"
description: "Dark-mode operational cybersecurity design system for authorized AI-driven offensive security assessments."
---

## Overview

AegisAI is an operational offensive security assessment platform designed for a Head of Security to orchestrate controlled vulnerability scans, inspect AI-discovered attack paths, and govern remediation across enterprise environments.

The visual language is **Dark Technical Minimalism**: deep slate surfaces (`#090d16` base, `#0f172a` cards) paired with crisp `1px` borders (`#1e293b`), high-contrast slate typography, and surgical semantic color accents. Every element is built for rapid scanning, data clarity, and zero visual noise—no bright gradients, no playful illustrations, no cartoon icons.

## Colors

The palette anchors on a deep slate-950 canvas (`#090d16`) and slate-900 card surfaces (`#0f172a`) separated by `1px` `#1e293b` borders. Interactive focus and primary actions use Cyan (`#22d3ee`), while severity and AI intelligence states use dedicated semantic roles.

- **Primary (`#22d3ee`):** Cyan-400 for primary CTAs, active navigation states, and live scan progress indicators.
- **Error / Critical (`#ef4444`):** Red-500 reserved strictly for critical findings, exploitability alerts, and failed checks.
- **Warning (`#fbbf24`):** Amber-400 for medium/high warnings, pending approvals, and rate-limit notices.
- **Success (`#34d399`):** Emerald-400 for resolved findings, verified patches, and passing controls.
- **AI Violet (`#a78bfa`):** Violet-400 for AI-synthesized attack paths, autonomous agent telemetry, and model-assisted triage.

```yaml
colors:
  surface: "#090d16"
  on-surface: "#f8fafc"
  on-surface-variant: "#94a3b8"
  surface-container: "#0f172a"
  surface-container-high: "#162033"
  surface-container-lowest: "#060910"
  outline: "#334155"
  outline-variant: "#1e293b"
  primary: "#22d3ee"
  on-primary: "#090d16"
  primary-container: "#0e3a4c"
  on-primary-container: "#a5f3fc"
  error: "#ef4444"
  on-error: "#090d16"
  error-container: "#3b1219"
  on-error-container: "#fca5a5"
  warning: "#fbbf24"
  on-warning: "#090d16"
  warning-container: "#332409"
  on-warning-container: "#fde68a"
  success: "#34d399"
  on-success: "#090d16"
  success-container: "#0b2e23"
  on-success-container: "#a7f3d0"
  ai-violet: "#a78bfa"
  on-ai-violet: "#090d16"
  ai-violet-container: "#261c47"
  on-ai-violet-container: "#ddd6fe"
```

## Typography

**Inter** serves as the unified sans-serif for tight, authoritative headings (`30px` bold with `-0.025em` tracking) and crisp operational UI copy. **JetBrains Mono** handles scan IDs, commit hashes, CVE identifiers, IP ranges, and tabular telemetry figures (`tabular-nums`).

Icons: inline Lucide-style SVG (`stroke="currentColor"`, `stroke-width="1.75"`, `stroke-linecap="round"`, `stroke-linejoin="round"`, `fill="none"`). Do not use Material Symbols, emoji, or cartoon icons.

```yaml
typography:
  display-lg:
    fontFamily: "Inter"
    fontSize: 36px
    fontWeight: 700
    lineHeight: 42px
    letterSpacing: -0.9px
  display-lg-mobile:
    fontFamily: "Inter"
    fontSize: 28px
    fontWeight: 700
    lineHeight: 34px
    letterSpacing: -0.7px
  headline-lg:
    fontFamily: "Inter"
    fontSize: 30px
    fontWeight: 700
    lineHeight: 36px
    letterSpacing: -0.75px
  headline-md:
    fontFamily: "Inter"
    fontSize: 20px
    fontWeight: 600
    lineHeight: 28px
    letterSpacing: -0.3px
  title-md:
    fontFamily: "Inter"
    fontSize: 15px
    fontWeight: 600
    lineHeight: 22px
    letterSpacing: -0.15px
  body-md:
    fontFamily: "Inter"
    fontSize: 14px
    fontWeight: 400
    lineHeight: 20px
  body-sm:
    fontFamily: "Inter"
    fontSize: 13px
    fontWeight: 400
    lineHeight: 18px
  label-md:
    fontFamily: "Inter"
    fontSize: 12px
    fontWeight: 500
    lineHeight: 16px
  label-sm:
    fontFamily: "Inter"
    fontSize: 11px
    fontWeight: 600
    lineHeight: 16px
    letterSpacing: 0.4px
  mono-sm:
    fontFamily: "JetBrains Mono"
    fontSize: 12px
    fontWeight: 500
    lineHeight: 16px
```

## Layout & Spacing

Desktop-first operational shell with a collapsible left sidebar (`240px` expanded, `68px` collapsed), a `64px` sticky top bar, and a `1440px` max-width main content container with generous `24px` (`gutter-lg`) grid gaps and `20px`–`24px` (`card-pad`) internal card padding.

```yaml
spacing:
  xs: 4px
  sm: 8px
  md: 12px
  lg: 16px
  xl: 20px
  2xl: 24px
  3xl: 32px
```

## Elevation & Depth

Hierarchy is established through **tonal stepping and crisp hairline borders** (`1px solid #1e293b`) rather than heavy drop shadows. Interactive cards elevate subtly on hover with a soft cyan-tinted border transition and a faint outer glow (`0 0 20px -6px rgba(34, 211, 238, 0.12)`). Bright gradients and glassmorphism are strictly avoided.

## Shapes

Cards and primary containers use `12px` (`rounded-xl`) corners. Buttons, inputs, and table rows use `8px` (`rounded-lg`), while status pills, severity badges, and role chips use `9999px` (`rounded-full`).

```yaml
rounded:
  sm: 4px
  DEFAULT: 8px
  lg: 12px
  xl: 12px
  full: 9999px
```

## Motion & Micro-interaction

Transitions are crisp, mechanical, and restrained. Hover states and sidebar collapse transitions complete within `150ms`–`200ms` using `ease-out`. Subtle progress bars and active scan indicators communicate live state without distracting pulse animations.

```yaml
motion:
  state-change:
    duration: 150ms
    delay: 0ms
    timingFunction: ease-out
  panel-collapse:
    duration: 200ms
    delay: 0ms
    timingFunction: cubic-bezier(0.2, 0, 0, 1)
```

## Voice & Content Strategy

- **Tone:** Authoritative, clinical, concise. Speak in direct security engineering terms ("Exploitable", "Verified", "In Scope", "Scan #SCN-8492").
- **Capitalisation:** Sentence case for headings and descriptions; uppercase `label-sm` for table column headers and micro-tags.
- **Formatting:** Always use `tabular-nums` for counts, percentages, timestamps, and CVSS scores; monospace for IDs, hashes, and endpoints.
- **Negative Constraints:** Never use bright gradients, playful illustrations, cartoon icons, or marketing buzzwords.

## Components

Component implementations live as individual HTML sticker sheet files in
`components/`. Each file contains the canonical, styled HTML components with
`<!-- COMPONENT: name -->` comment markers. Read each file before use.

- **Badge** → `@components/badge.html` — `badge-numeric`, `badge-dot`
- **Button** → `@components/button.html` — `button-primary`, `button-icon`, `button-with-icon`
- **Card** → `@components/card.html` — `card-elevated`, `card-action`, `card-interactive`, `card-interactive-2`
- **Table** → `@components/table.html` — `table-standard`, `table-interactive`, `table-selectable`
