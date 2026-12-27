# AgroPilot

AgroPilot helps a grower manage agricultural crops with modern AI. It answers the grower's daily question: *should I
water this plot today, and for how many minutes?*

The system was built in three phases, each on top of the previous one:

| Phase | What it added |
| --- | --- |
| 1. Registry API | `registry-service`: farms, plots, and the crop, soil and emitter catalogues |
| 2. Weather, planner and the daily plan | PostgreSQL for the registry, `weather-service`, `planner-service`, and the `frontend` |
| 3. CI/CD and cloud deployment | One CI pipeline (tests of every service, a dependency audit, a browser test, a Docker image per service), automatic deploys of the whole system to AWS EC2 with Docker Compose and rollback, and plot photos stored in S3 |

## How the system fits together

```text
                                      ┌────────────────────┐
                               ┌────► │  registry-service  │ ──► SQLite (local) or PostgreSQL (production)
                               │      │  :8000             │ ──► S3 (plot photos)
 ┌─────────┐   ┌────────────┐  │      └────────────────────┘
 │ Browser │ ─►│ frontend   │ ─┤      ┌────────────────────┐      ┌────────────────────┐
 └─────────┘   │ :3000      │  └────► │  planner-service   │ ───► │  registry-service  │
               └────────────┘         │  :8002             │      └────────────────────┘
                                      │                    │      ┌────────────────────┐
                                      │                    │ ───► │  weather-service   │ ──► Open-Meteo
                                      └────────────────────┘      │  :8001             │
                                                                  └────────────────────┘
```

Each service is self-contained in `services/<name>/`, with its own dependencies, its own `.env`, and its own README.
Services never import each other's code; they talk over HTTP only. The browser talks only to the frontend, which
calls the services from the server.

| Service | Port | What it does | Guide |
| --- | --- | --- | --- |
| `registry-service` | 8000 | Stores farms and plots, and serves the crop, soil and drip-emitter catalogues. SQLite on a developer's machine, PostgreSQL in production. Each plot can have one photo, stored in S3. | [README](services/registry-service/README.md) |
| `weather-service` | 8001 | Daily forecast (ET0 and rain) from Open-Meteo, cached in memory per 0.1° grid cell, with retries and a stale fallback. | [README](services/weather-service/README.md) |
| `planner-service` | 8002 | The 1–7 day irrigation plan of a plot (FAO-56), from the registry and the forecast. | [README](services/planner-service/README.md) |
| `frontend` | 3000 | Next.js web app: the farms and plots, today's recommendation, the 7-day plan, and a status line for the three services. | [README](services/frontend/README.md) |

## Run the whole system locally

### Prerequisites

macOS or Linux, with:

| Tool | Check |
| --- | --- |
| [uv](https://docs.astral.sh/uv/) (installs Python 3.12 by itself) | `uv --version` |
| `sqlite3` command-line tool (preinstalled on macOS; on Ubuntu: `sudo apt install sqlite3`) | `sqlite3 --version` |
| Node.js 24, through [nvm](https://github.com/nvm-sh/nvm) or installed directly | `node --version` |
| `git`, `curl`, and optionally [`jq`](https://jqlang.org/) to format JSON | `curl --version` |
| Internet access (weather-service calls Open-Meteo; no API key needed) | — |
| Optional, for plot photos only: the AWS CLI with your own credentials, and an S3 bucket | `aws sts get-caller-identity` |

### Get the code

```bash
git clone https://github.com/NoamKB/ArgoPilot.git
cd ArgoPilot
```

### Start the services

Start them in this order, **each in its own terminal**, from the repository root. Each one keeps running until you
press `Ctrl+C`. The "first time" lines are needed only once.

**Terminal 1: registry-service** (on SQLite; PostgreSQL is in its [README](services/registry-service/README.md#5-run-with-postgresql))

```bash
cd services/registry-service
uv sync && bash seed_registry.sh          # first time: install, and create registry.db with the demo data
uv run uvicorn main:app --host 127.0.0.1 --port 8000
```

**Terminal 2: weather-service**

```bash
cd services/weather-service
uv sync && cp .env.example .env           # first time
uv run uvicorn main:app --host 127.0.0.1 --port 8001
```

**Terminal 3: planner-service**

```bash
cd services/planner-service
uv sync && cp .env.example .env           # first time
uv run uvicorn main:app --host 127.0.0.1 --port 8002
```

**Terminal 4: frontend**

```bash
cd services/frontend
nvm install                               # Node 24 from .nvmrc; later: nvm use (skip both if you don't use nvm)
npm ci && cp .env.example .env.local      # first time
npm run dev
```

The `cp` commands copy the safe example settings, which already point at the ports above. Don't run them again
later: they overwrite your own settings.

**Plot photos are optional.** Everything else works without them. To use them, add `AWS_S3_BUCKET` and `AWS_REGION`
to `services/registry-service/.env`, as described in the registry
[README](services/registry-service/README.md#plot-photos-optional). Your AWS keys stay in `~/.aws/credentials`, never in `.env`.

### Check that it works

In a fifth terminal:

```bash
curl http://127.0.0.1:8000/health         # each one: {"status":"ok"}
curl http://127.0.0.1:8001/health
curl http://127.0.0.1:8002/health
```

Then open http://localhost:3000. It lists two farms with four plots, and the status line at the top shows the three
services as up.

### See today's recommendation for North block

The four demo plots have fixed planting dates in early 2026, so their growing seasons are over. That lets you see both
answers the planner can give.

**1. Out of season: no plan.** Open http://localhost:3000 and click any demo plot, for example **East block**. The page
says "No plan for this plot", which is correct: there is no irrigation plan outside the season. The planner's own answer
is `409`:

```bash
curl -i http://127.0.0.1:8002/v1/plots/d9a4e2c1-5e3f-4b6a-9c33-2e7f4a803003/plan
# HTTP/1.1 409 Conflict … {"code":"PLOT_OUT_OF_SEASON","detail":"The plot is outside its growing season."}
```

**2. In season: a recommendation.** Move North block into season by setting its planting date to 60 days ago (macOS and
Linux):

```bash
PLANTED=$(date -v-60d +%F 2>/dev/null || date -d '60 days ago' +%F)
curl -X PATCH http://127.0.0.1:8000/v1/plots/c8f3d1b0-4d2e-5a1b-8b22-1d6e3f702002 -H "Content-Type: application/json" -d "{\"planting_date\": \"$PLANTED\"}"
```

Now open **North block**: it shows today's recommendation ("Water for … minutes" or "No irrigation today") and the
7-day plan. The other three plots stay out of season.

- The command changes only this demo plot's date, in your local database. The date works for about 16 weeks; then run
  the command again.
- The plan assumes the soil is full this morning, so the first days often need no water. To see a watering day, set a
  lower starting level in the form below the plan, for example 40%.
- The same plan as JSON: `curl http://127.0.0.1:8002/v1/plots/c8f3d1b0-4d2e-5a1b-8b22-1d6e3f702002/plan`

## Run it with Docker Compose instead

[`compose.yaml`](compose.yaml) runs the whole system, with PostgreSQL, from the images on Docker Hub. It needs only
Docker, and it uses the same ports as above, so stop those services first. From the repository root:

```bash
cp .env.example .env                      # first time: then set POSTGRES_PASSWORD and IMAGE_TAG in it
docker compose run --rm registry python -m scripts.setup_postgres --demo   # first time: tables and demo data
docker compose up -d --wait               # returns when all five services are healthy
docker compose down                       # stop; the data stays in the pgdata volume (-v would delete it)
```

[`compose.override.yaml`](compose.override.yaml) is loaded automatically. It gives the registry read-only access to your
`~/.aws` for plot photos. The server doesn't get this file: it uses its IAM role.

## Run the tests

Every test runs offline: the other services, Open-Meteo and S3 are replaced by fakes, and no test reads your `.env`.
Add `-n auto` to any `pytest` command to run the suite in parallel, as CI does.

| Service | Command (from the service folder) | What it checks |
| --- | --- | --- |
| `registry-service` | `uv run pytest` | The API on SQLite. For PostgreSQL and the 100% coverage over both, see its [README](services/registry-service/README.md#7-run-tests--coverage). |
| `weather-service` | `uv run pytest --cov` | All tests, 100% branch coverage |
| `planner-service` | `uv run pytest --cov` | All tests, including worked examples of the irrigation formulas, 100% branch coverage |
| `frontend` | `npm run build && npm run lint` | Production build and ESLint |
| UI test (whole system) | Follow the frontend [README](services/frontend/README.md#ui-test). Stop your running services first: the test starts its own on the same ports. | A real browser opens `/`, then North block, and sees today's recommendation |

Performance benchmarks are described in the registry and weather READMEs.

## Continuous integration and deployment

**CI.** Every pull request into `main` runs [`ci.yaml`](.github/workflows/ci.yaml). Ten checks must pass
before a merge:

| Job | What it checks |
| --- | --- |
| `registry-test`, `weather-test`, `planner-test` | The service's tests, with 100% branch coverage. The coverage report is on the run's **Summary** page, also when tests fail. The registry's tests run first in `registry-matrix`, once on SQLite and once on PostgreSQL; `registry-test` combines their coverage and fails if either run failed. |
| `python-audit`, `frontend-audit` | Known security issues in the dependencies. Only a critical one fails the job ([`audit_gate.py`](.github/audit/audit_gate.py)). |
| `ui-test` | A real browser opens the app and reads today's plan for North block, with a fake weather provider ([`start_stack.sh`](.github/e2e/start_stack.sh)). |
| `registry-service-image`, `weather-service-image`, `planner-service-image`, `frontend-image` | The service's Docker image builds, starts and answers. After a merge, each one is also pushed to Docker Hub, tagged with the commit SHA. |

An audit job can turn red with no change in the code, because new security advisories are published all the time. The
job's log names the package: update it in the lockfile.

**CD.** After a merge into `main`, `ci.yaml` runs again. When every job has passed, its last job calls
[`deploy.yaml`](.github/workflows/deploy.yaml), which runs exactly those images on one AWS EC2 server with Docker Compose
and checks that every service is healthy. The server, its settings, rollback and SSH access are
described in [`docs/deployment.md`](docs/deployment.md).

## Documentation

- [`docs/deployment.md`](docs/deployment.md): the EC2 server: how a deploy works, GitHub settings, rollback, SSH
  access and managing the services.
- [`docs/superpowers/`](docs/superpowers/): the design document and implementation plan for moving the registry to
  PostgreSQL, written with the Superpowers skills.
- [`services/planner-service/docs/research/fao56.md`](services/planner-service/docs/research/fao56.md): the FAO-56
  research behind the irrigation formulas.
- [`.claude/skills/irrigation-calc-reference/`](.claude/skills/irrigation-calc-reference/SKILL.md): the irrigation
  formulas, units, rounding rules and worked examples that the planner follows exactly.
- [`docs/judgment-log.md`](docs/judgment-log.md): significant engineering decisions and their reasons.
- [`docs/instructor-clarifications.md`](docs/instructor-clarifications.md): clarifications that change or add to the
  original requirements.
