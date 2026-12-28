# Chimera research workspace

Chimera is an independent space biology research tool. Its interface puts the question, scientific findings, and original source evidence ahead of system metrics. Public NASA sources identify the data provenance; the product does not imply NASA affiliation.

## Interface

- Navy navigation, a quiet off-white canvas, and blue actions. Green denotes successful source checks, amber denotes review needs, and red denotes errors.
- Google Sans Flex for navigation, controls, headings, and research findings, with optical sizing enabled. Google Sans Code is used for identifiers and measured values. Next.js downloads the fonts at build time and serves them locally with the app.
- A research composer supports audience selection, question examples, and Ctrl/Cmd+Enter. Examples fill the composer without starting an expensive research run.
- Briefs separate findings from automated review details. Numbered citations open a source excerpt, publication identity, quote checks, and an original publication link.
- Literature filters, source counts, graph relationships, research events, and operation durations come from the local service. Graph edges are deduplicated and limited to displayed nodes.
- Markdown, presentation, executive-summary, and email-draft exports preserve sources. Email exports download a draft; no message is sent.

## Accessibility and responsive behavior

Semantic navigation and headings, labelled form controls, visible focus, reduced motion, keyboard citation access, modal focus containment and restoration, and native Escape handling are built in. The sidebar becomes a navigation dialog on smaller screens. The evidence rail stacks below the article when space is limited. Tables and reading layouts adapt down to a 320px viewport.

## Implementation

`src/index.css` owns tokens and shared controls. `src/App.css` owns workspace layouts and responsive rules. Research streaming, cancellation, and the non-streaming fallback live in `src/hooks/useResearch.ts`. `src/components/workspace` contains the source dialog, evidence reader, and research activity views. The backend research contracts are unchanged.

Run `npm run lint`, `npx tsc --noEmit`, and `npm run build` from the frontend directory. Browser verification should cover a real brief, citation focus restoration, all four exports, chat, literature filtering, graph controls, cancellation, and mobile navigation. Use an already-cached brief while compiling on machines with limited memory.
