<!-- LOVABLE:BEGIN -->
> [!IMPORTANT]
> This project is connected to [Lovable](https://lovable.dev). Avoid rewriting
> published git history — force pushing, or rebasing/amending/squashing commits
> that are already pushed — as it rewrites history on Lovable's side and the
> user will likely lose their project history.
>
> Commits you push to the connected branch sync back to Lovable and show up in
> the editor, so keep the branch in a working state.
<!-- LOVABLE:END -->

- All site copy, placeholders, data and links live in src/content.ts; components only read from it, so replacing placeholders is a one-file edit.
- Design tokens (colors, type scale, spacing, fonts) live only in src/styles.css, because the separate app reuses them.
- Scroll-pinned story sections use the shared PinnedSequence component (CSS scroll-driven animations on a named view timeline, keyframes generated from content data) with per-section scroll lengths and a settle that runs only after scrollend plus a quiet period and only when resting mid-transition (never inside a hold), so continuous motion stays off the main thread and the settle never fights the reader.
- Scroll-linked visuals (header progress line, pinned sequences) use CSS scroll/view timelines only; no JS scroll listeners write styles, and html has no global smooth scrolling, because mixed JS/CSS drivers caused the scroll jitter.
