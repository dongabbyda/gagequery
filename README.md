# GageQuery

**Learn SQL by doing.** GageQuery is an interactive SQL course for beginners heading into analyst roles.
Every lesson has runnable examples and exercises, and every answer is checked instantly — in the learner's
own browser, with no server and no sign-up.

- **17 modules** in four phases: a 30-minute start, Fundamentals (including creating and changing tables) →
  Intermediate SQL & Analytics → Advanced SQL & Optimisation → Real-world analysis (Data Cleaning, Interview Practice with classic
  analyst questions, and a six-task capstone business review)
- **6 realistic datasets** (invented companies and people), switchable at any time: Sales (ShopCorp), Sport, Fashion, Politics, Finance, Healthcare
- **94 examples and 108 exercises**, each written for all six datasets (648 checked exercise variants)
- **MySQL syntax, with "In other databases" cards** showing the PostgreSQL and SQL Server equivalents where they differ
- **Smart checking:** compares results, not text; catches common mistakes (`= NULL`, fan-out joins, integer
  division, the `NOT IN` + `NULL` trap, a JOIN without ON, a missing GROUP BY); shows which columns, rows and order
  already match; checks views, indexes and transactions by inspecting the database afterwards
- **Three-level hints**, expected output, model answers with explanations, undoable reset, progress export/import,
  light and dark themes, phone-friendly
- **Motivation and review, all stored locally:** XP and levels, daily and weekly streaks, badges, a skills radar, and a
  Practice arena that brings back what you found hardest

## Quick start

Requirements: Node 18+, Python 3.10+ (linked to SQLite 3.39+).

```bash
npm ci
pip install -r requirements-dev.txt
python -m playwright install chromium    # only needed for browser tests (python3 on macOS/Linux)

npm run build    # verify all content and build dist/
npm run serve    # open http://127.0.0.1:8000
npm test         # content checks + end-to-end browser tests
```

## How it works

The build runs every example and model answer against every dataset (1,212 queries) using Python's SQLite with
the same MySQL compatibility functions the app uses, and refuses to build if anything is off. It then inlines the
SQL engine ([sql.js](https://github.com/sql-js/sql.js)), the editor ([CodeMirror 5](https://codemirror.net/5/)),
the course content and all six databases into one page. In the browser the engine runs in a Web Worker with a
time limit, so a runaway query can't freeze the page.

More: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) · [`docs/CONTENT_GUIDE.md`](docs/CONTENT_GUIDE.md) ·
[`docs/ROADMAP.md`](docs/ROADMAP.md)

## Deploying

The live site is on Cloudflare Pages at `gagequery.pages.dev`; it builds from `main`. (The old GitHub Pages deploy was retired.)

`dist/` is a static site. Any static host works; hosts that read `_headers` (Cloudflare Pages, Netlify) also
apply the security headers in `public/_headers`.

| Host | Build command | Output folder |
|---|---|---|
| Cloudflare Pages | `pip install pysqlite3-binary && npm ci && npm run build` | `dist` |
| Netlify | `npm run build` (already in `netlify.toml`) | `dist` |
| Anything else | build locally or in CI, upload `dist/` | — |

Pages use real paths such as `/joins/exercise-3`, so the host must serve `index.html` for any path that is not a file
(Cloudflare Pages does this by default; Netlify uses the redirect in `netlify.toml`; `npm run serve` does it too).

The build needs Python 3 on the build machine, linked to SQLite 3.39 or newer. Cloudflare's build image has an older
SQLite, so its build command installs `pysqlite3-binary` first (the build uses it automatically when needed). Set
`NODE_VERSION`, `PYTHON_VERSION`, `GOATCOUNTER_URL` and `GA_MEASUREMENT_ID` as build variables there. The page is ~3.5 MB uncompressed and ~740 KB gzipped; hosts
compress it automatically.

The same build also writes `build/gagequery.artifact.html`, a fragment that can be published as a claude.ai Artifact.

## Working on it with Claude Code

`CLAUDE.md` holds the project rules (verification, determinism, the fixed "today", the twin shim layers).
`.claude/skills/add-exercise` walks through adding or changing exercises safely. Start a session in the repo
root and ask for the change you want; ask it to finish with `npm run build` and `npm test`.

## Licence

Not yet chosen. Until a licence is added, all rights are reserved by the author.
