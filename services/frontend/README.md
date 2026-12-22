# frontend

The AgroPilot web app for growers: the farms, their plots, and each plot's irrigation plan. Next.js (App Router),
TypeScript, Tailwind CSS and shadcn/ui.

| Page | Shows |
| --- | --- |
| `/` | Every farm with its plots; each plot links to its page (FR-2.15) |
| `/plots/{id}` | Today's recommendation first ("Water for N minutes" or "No irrigation today"), then the 7-day plan (FR-2.16). `?soil=40` simulates another starting soil level |

Every page also shows whether registry-service, weather-service and planner-service are up (`GET /health`, FR-2.19).

- **The browser never calls the services.** Pages fetch on the server, and every call lives in `src/lib/`
  (`registry.ts`, `planner.ts`, `health.ts`). There are no API routes and no `NEXT_PUBLIC_` variables.
- **Stale forecast (FR-2.17):** each affected day carries a "Stale forecast" badge, and a note says how old the
  forecast is.
- **Errors (FR-2.18):** the planner's error is shown in plain words. A down service is named, for example
  "weather-service is unavailable or did not answer in time." An out-of-season plot, an unknown plot and an unreachable
  planner each get their own message. Unexpected errors show a short message and a retry button, never a stack trace.
- **Starting soil water:** the planner can't measure the soil, so every plan says which starting level it assumed.
  By default that is "full (100%), default assumption, not a measurement".
- **Simulation (optional):** below the plan, a small form sets `?soil=0`–`100` in the page URL. The page passes it to
  the planner as `initial_soil_water_pct`, and the planner does the calculation. A simulated plan carries a
  "Simulation" badge and a note that it isn't a field-verified recommendation, with a stronger warning when the start
  is below the watering line or a day reaches the 24-hour limit. An invalid value, or a planner that doesn't echo the
  value back, shows a message instead of a plan. The code is in `src/lib/simulation.ts`,
  `src/components/simulation-form.tsx` and `src/components/simulation-notice.tsx`.
- **Phones (NFR-2.8):** below 640 px the 7 days are a list instead of a table, so a 375 px screen doesn't scroll
  sideways, and today's recommendation sits above the fold.

## Prerequisites

| Tool | Check |
| --- | --- |
| Node.js 24, the version in the repo's `.nvmrc` (Next.js 16 needs at least 20.9). With [nvm](https://github.com/nvm-sh/nvm), `nvm install` installs it once, and `nvm use` picks it later | `node --version` |
| npm (comes with Node.js) | `npm --version` |
| registry-service (8000), weather-service (8001) and planner-service (8002), running. Start them as in the [root README](../../README.md#run-the-whole-system-locally) | `curl http://127.0.0.1:8002/health` |

## Run

```bash
cd services/frontend
nvm install                     # first time: Node 24 from .nvmrc; later: nvm use
npm ci                          # first time, and after package-lock.json changes
cp .env.example .env.local      # first time only; .env.local is git-ignored
npm run dev                     # http://localhost:3000
```

Open http://localhost:3000. You should see two farms with four plots, and a status line with all three services
`up`. The four demo plots are out of season, so their pages say "No plan for this plot". To see a plan, move North
block into season with the command in the [root README](../../README.md#see-todays-recommendation-for-north-block).

Use `npm ci`, not `npm install`: it installs exactly the versions in `package-lock.json` and never changes the file.

Checks:

```bash
npm run build                   # production build
npm run lint                    # ESLint
```

## UI test

One Playwright test, [`tests/grower-flow.spec.ts`](tests/grower-flow.spec.ts), follows the grower's path in a real
browser: open `/`, open North block, and see today's recommendation ("Water for … minutes" or "No irrigation today").
It needs the whole system. [`.github/e2e/start_stack.sh`](../../.github/e2e/start_stack.sh) starts it on ports 8000–8002
and 3000, with a fake Open-Meteo and a throwaway SQLite registry in which North block is in season. It needs the
installed dependencies (`npm ci`), and never touches your own database:

```bash
# Terminal 1, from the repository root. First stop your own services: they use the same ports
nvm use
bash .github/e2e/start_stack.sh          # wait for "Stack is up"; Ctrl+C stops everything

# Terminal 2
cd services/frontend
nvm use
npx playwright install chromium          # first time only; on Linux: npx playwright install --with-deps chromium
npx playwright test                      # or --ui to watch every step
```

The HTML report is in `playwright-report/` (`npx playwright show-report`). In CI the `ui-test` job runs the same
script and uploads the report as the `playwright-report` artifact.

## Troubleshooting

| Symptom | Cause | Fix |
| --- | --- | --- |
| `npm run dev` fails with a Node.js version error | The shell's Node.js is too old | `nvm use` in this folder (`nvm install` first if nvm says the version is not installed). |
| `npm run dev` says a server is already running and prints its address | Next.js runs one dev server per folder | Use the server it names, or stop it (`Ctrl+C` in its terminal) and start again. |
| The status line shows a service `down` | That service isn't running, or `.env.local` has the wrong URL | Start the service, and check the URLs in `.env.local`. |
| A plot page says "No plan for this plot" | The plot is outside its growing season (planner `409`) | Expected for the demo plots. A `?soil` value doesn't change it, because the season comes from the planting date. Move North block into season (see [Run](#run)). |
| "Something went wrong" on every page | A variable is missing from `.env.local` | The `npm run dev` terminal names it. Copy it from `.env.example`. |

## Configuration

`.env.local`, read on the server at request time:

| Variable | Example | Used for |
| --- | --- | --- |
| `REGISTRY_URL` | `http://127.0.0.1:8000` | Farms and plots, and the status line |
| `WEATHER_URL` | `http://127.0.0.1:8001` | The status line only (the planner calls weather-service itself) |
| `PLANNER_URL` | `http://127.0.0.1:8002` | The plan, and the status line |

A missing variable stops the page with "Something went wrong", and the server log names the variable.
