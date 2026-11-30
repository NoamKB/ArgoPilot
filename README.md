# AgroPilot

AgroPilot helps a grower manage agricultural crops with modern AI. It answers the grower's daily question: *should I
water this plot today, and for how many minutes?*

The project is built in course assignments, each on top of the previous one:

| Assignment | Status | What it added | Specification |
| --- | --- | --- | --- |
| P1 — Registry Service API | Complete | `registry-service`: farms, plots, and the crop, soil and emitter catalogues | [p1_registry_api.md](https://github.com/alonitac/OzVeruach26/blob/main/tasks/p1_registry_api.md) |
| P2 — Weather, planner, and the daily plan | Complete | PostgreSQL for the registry, `weather-service`, `planner-service`, and the `frontend` | [p2.md](https://github.com/alonitac/OzVeruach26/blob/main/tasks/p2.md) |

Instructor clarifications that change or add to a specification are in
[`docs/instructor-clarifications.md`](docs/instructor-clarifications.md).

## How the system fits together

```text
                                      ┌────────────────────┐
                               ┌────► │  registry-service  │ ──► SQLite (local) or PostgreSQL (production)
                               │      │  :8000             │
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
| `registry-service` | 8000 | Stores farms and plots, and serves the crop, soil and drip-emitter catalogues. SQLite on a developer's machine, PostgreSQL in production. | [README](services/registry-service/README.md) |
| `weather-service` | 8001 | Daily forecast (ET0 and rain) from Open-Meteo, cached in memory per 0.1° grid cell, with retries and a stale fallback. | [README](services/weather-service/README.md) |
| `planner-service` | 8002 | The 1–7 day irrigation plan of a plot (FAO-56), from the registry and the forecast. | [README](services/planner-service/README.md) |
| `frontend` | 3000 | Next.js web app: the farms and plots, today's recommendation, the 7-day plan, and a status line for the three services. | [README](services/frontend/README.md) |

## Run the whole system locally

### Prerequisites

| Tool | Check |
| --- | --- |
| [uv](https://docs.astral.sh/uv/) (installs Python 3.12 by itself) | `uv --version` |
| `sqlite3` command-line tool (preinstalled on macOS) | `sqlite3 --version` |
| Node.js 24, through [nvm](https://github.com/nvm-sh/nvm) or installed directly | `node --version` |
| `curl`, and optionally [`jq`](https://jqlang.org/) to format JSON | `curl --version` |
| Internet access (weather-service calls Open-Meteo; no API key needed) | — |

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
nvm use                                   # Node 24 from .nvmrc (skip if Node 24 is your default)
npm install && cp .env.example .env.local # first time
npm run dev
```

The `cp` commands copy the safe example settings, which already point at the ports above. Don't run them again
later: they overwrite your own settings.

### Check that it works

In a fifth terminal:

```bash
curl http://127.0.0.1:8000/health         # each one: {"status":"ok"}
curl http://127.0.0.1:8001/health
curl http://127.0.0.1:8002/health
```

Then open http://localhost:3000. It lists two farms with four plots, and the status line at the top shows the three
services as up.

### Get a plan: add a plot that is in season

The four demo plots were planted in February to May 2026. Their seasons (tomato 180 days, bell pepper 210 days) are
over, so their plot pages say **"No plan for this plot"** (the planner answers `409 PLOT_OUT_OF_SEASON`). That is the
correct answer, not a bug.

To see a plan, add a tomato plot planted 60 days ago:

```bash
PLANTED=$(date -v-60d +%F)                # macOS; on Linux: date -d '60 days ago' +%F
curl -X POST http://127.0.0.1:8000/v1/plots -H "Content-Type: application/json" -d "{\"farm_id\": \"b7e2c0a0-3c1d-4f0a-9a11-0c5d2e6f1001\", \"name\": \"Demo in-season plot\", \"area_m2\": 1000, \"crop_id\": \"tomato\", \"planting_date\": \"$PLANTED\", \"soil_id\": \"loam\", \"row_spacing_m\": 1.5, \"emitter_spacing_m\": 0.4, \"emitter_id\": \"dripnet-pc-1.0\", \"lat\": 31.25, \"lon\": 34.79}"
```

The response is the new plot with its `id` (status `201`). Reload http://localhost:3000 and open "Demo in-season plot":
it shows today's recommendation and the 7-day plan. The plan assumes the soil is full this morning, so the first days
often need no water. To see a watering day on this in-season plot, use the simulation form below the plan, for
example a 40% start (`?soil=40` in the page address). A simulation changes only the starting soil water, not the
season: the demo plots still say "No plan for this plot" with any `?soil` value. The same plan as JSON:

```bash
curl "http://127.0.0.1:8002/v1/plots/<the new id>/plan" | jq .
```

Running the `POST` a second time gives `409`, because the farm already has a plot with that name. The plot stays in
`registry.db`; delete it with `curl -X DELETE http://127.0.0.1:8000/v1/plots/<the new id>`.

## Run the tests

Every test runs offline: the other services and Open-Meteo are replaced by fakes, and no test reads your `.env`.

| Service | Command (from the service folder) | What it checks |
| --- | --- | --- |
| `registry-service` | `uv run pytest` | The API on SQLite. For PostgreSQL and the 100% coverage over both, see its [README](services/registry-service/README.md#7-run-tests--coverage). |
| `weather-service` | `uv run pytest --cov` | All tests, 100% branch coverage |
| `planner-service` | `uv run pytest --cov` | All tests, including the skill's worked examples, 100% branch coverage |
| `frontend` | `npm run build && npm run lint` | Production build and ESLint |
| UI test (whole system) | `bash .github/e2e/start_stack.sh`, then `npx playwright test` in `services/frontend` | A real browser opens `/`, then North block, and sees today's recommendation. See the frontend [README](services/frontend/README.md#ui-test). |

The performance checks (NFR-1.1, NFR-2.2, NFR-2.3) are described in the registry and weather READMEs.

## Continuous integration and deployment

- **CI:** every pull request into `main` runs [`ci.yaml`](.github/workflows/ci.yaml). Its jobs run at the same time:
  - `registry-test`, `weather-test`, `planner-test`: each suite in parallel (`pytest -n auto`) with 100% branch
    coverage (the registry on SQLite and PostgreSQL together). The HTML coverage report is uploaded as an artifact,
    also when tests fail.
  - `python-audit`, `frontend-audit`: `uv audit` and `npm audit` through
    [`.github/audit/audit_gate.py`](.github/audit/audit_gate.py), which fails only on a critical advisory (uv's report
    has no severity, so each id is looked up in OSV). Fixture reports in `.github/audit/fixtures/` prove that a
    critical finding fails and a high one passes.
  - `ui-test`: the Playwright test against the whole system, started by
    [`.github/e2e/start_stack.sh`](.github/e2e/start_stack.sh) with a fake Open-Meteo and no AWS.

  The `protect-main` ruleset requires a pull request and all six jobs to pass.
- **CD:** every push to `main` runs [`deploy.yaml`](.github/workflows/deploy.yaml). It connects to the EC2 server
  over SSH, checks out exactly that commit, and runs [`deploy/deploy.sh`](deploy/deploy.sh), which sets up the
  instance, deploys the whole system and ends with health checks (see [How a deploy works](#how-a-deploy-works)).

## EC2 server

The whole system runs on one Ubuntu EC2 instance on AWS. The four services are `systemd` units and PostgreSQL is a
Docker container; all of them start automatically when the instance boots. The instance has an Elastic IP, so its
address stays the same after a stop and start. When you choose the root disk size, leave room to grow: a deploy adds
about 2.5 GB to a clean Ubuntu install (Docker and the PostgreSQL image, Node.js, the Python environments, the
frontend's packages and build). Check free space with `df -h /`, and grow the volume when it runs low.

| What | Listens on | Reachable from |
| --- | --- | --- |
| `frontend` | `0.0.0.0:3000` | The internet: open `http://<ELASTIC_IP>:3000` |
| `registry-service`, `weather-service`, `planner-service` | `127.0.0.1:8000`, `:8001`, `:8002` | The instance only |
| PostgreSQL (container `agropilot-pg`, database `registry`) | `127.0.0.1:5436` | The instance only |

The Security Group needs inbound rules for 22 (SSH) and 3000 only. The other ports listen on `127.0.0.1`, so they are
not reachable from outside even with a rule.

### How a deploy works

Nothing on the instance is set up by hand. A deploy brings a new, clean instance to the same state as one that was
deployed many times:

1. The workflow installs `git` if it is missing, clones the repository to `/home/ubuntu/ArgoPilot` if it is not
   there, then fetches and checks out the run's own commit (`github.sha`).
2. [`deploy/deploy.sh`](deploy/deploy.sh) runs on the instance as `ubuntu`. It:
   - installs `curl`, Docker and uv if they are missing, and Node.js 24 from the signed NodeSource apt repository if
     the installed Node is not version 24;
   - creates the `agropilot-pg` container with the named volume `agropilot-pg-data` if it does not exist, otherwise
     makes sure it is running, and waits until PostgreSQL accepts connections;
   - runs `uv sync --locked` for the three Python services and writes their `.env` files from scratch: the registry's
     with the PostgreSQL URL and the plot photo bucket and region, weather's and planner's as a copy of
     `.env.example`;
   - runs `scripts.setup_postgres`, which adds missing tables and catalogue rows and never changes existing rows, and
     loads the demo farms and plots only when the database has no farms;
   - runs `npm ci` and `npm run build` for the frontend, with `.env.local` copied from `.env.example`;
   - installs the four unit files from [`deploy/systemd/`](deploy/systemd/) and restarts them in dependency order:
     registry, weather, planner, frontend.
3. The script checks each service (`/health` on 8000, 8001 and 8002, `/v1/crops`, and the frontend's home page) and
   turns the job red if one fails, printing that service's log.

Edit the unit files in the repository, not on the server: every deploy overwrites them in `/etc/systemd/system/`.
The old SQLite database, `services/registry-service/registry.db`, is left on the instance untouched as a backup.

Plot photos are stored in the S3 bucket `noam-agropilot-photos` (`us-east-1`). The instance has no AWS keys: the
registry reaches S3 through an IAM role attached to the instance, which allows only `s3:PutObject` and `s3:GetObject`
on that bucket. Without the role, the photo routes answer `503`.

**GitHub settings** (Settings → Secrets and variables → Actions):

| Name | Kind | Value |
| --- | --- | --- |
| `EC2_HOST` | Secret | The Elastic IP |
| `EC2_SSH_KEY` | Secret | The whole `.pem` file |
| `EC2_HOST_FINGERPRINT` | Variable | The instance's ECDSA host key fingerprint, `SHA256:...`. The job refuses to connect without it. |
| `POSTGRES_PASSWORD` | Secret | The database password, from `openssl rand -hex 24`. The deploy refuses to start without it. |

Keep a copy of `POSTGRES_PASSWORD`, and do not change it after the first deploy. PostgreSQL takes the password only
when it creates the volume, so after a change the registry would connect with a password the database does not know.

To read the fingerprint, run `ssh-keygen -lf /etc/ssh/ssh_host_ecdsa_key.pub` on the instance, over an SSH connection
you already trust. You can also find it in the EC2 console under Actions → Monitor and troubleshoot → Get system log.
The fingerprint changes only when the instance is replaced.

**Rollback:** open the last good **deploy** run on the Actions tab and choose **Re-run all jobs**. A re-run deploys
its own commit, not the tip of `main`. Do not re-run a **deploy-registry** run (the workflow's name before the
PostgreSQL deploy): it would switch the registry back to SQLite, which has only the seed data. The PostgreSQL data
stays in its volume, but nothing written after the switch would be visible.

**Deploy to another instance** (for example, a temporary clean instance for testing): Actions → **deploy** →
**Run workflow**, then enter that instance's public IP and its ECDSA fingerprint. A manual run has no default host, so
it never deploys to production by accident. The instance must accept the same SSH key.

### SSH access

```bash
ssh -i ~/.ssh/ozveruach-dev-ec2-key.pem ubuntu@<EC2_PUBLIC_IP>
ssh agropilot-ec2                         # the same, with the SSH alias below
```

### Managing the services

Run these commands on the EC2 instance. The units are `registry`, `weather`, `planner` and `frontend`:

```bash
sudo systemctl status registry.service    # Check status
sudo systemctl start registry.service     # Start service
sudo systemctl stop registry.service      # Stop service
sudo systemctl restart registry.service   # Restart service
sudo journalctl -u registry.service -n 50 # View recent logs
sudo journalctl -fu registry.service      # Follow logs

sudo docker ps                            # Is the agropilot-pg container running?
sudo docker logs agropilot-pg --tail 50   # PostgreSQL logs
sudo docker exec -it agropilot-pg psql -U postgres -d registry   # SQL shell on the registry database
```

### Connecting after an EC2 restart

The Elastic IP keeps the address the same after a stop and start, so `~/.ssh/config` and the `EC2_HOST` secret do not
change.

1. Open **AWS Console → EC2 → Instances**.
2. Select the instance and click **Instance state → Start instance**, if stopped.
3. Wait until the instance is running and its status checks pass.
4. Reconnect with `ssh agropilot-ec2`, and check that everything started by itself:

   ```bash
   systemctl is-active registry weather planner frontend   # expect "active" four times
   sudo docker ps --filter name=agropilot-pg
   curl http://127.0.0.1:8000/health
   ```

The SSH alias in `~/.ssh/config`:

```sshconfig
Host agropilot-ec2
    HostName <ELASTIC_IP>
    User ubuntu
    IdentityFile ~/.ssh/ozveruach-dev-ec2-key.pem
    IdentitiesOnly yes
```

To check the system from outside, open `http://<ELASTIC_IP>:3000` in a browser. The APIs answer only on the instance
itself.

**Note:** stop the EC2 instance when it is not needed, to avoid compute charges. EBS storage charges may continue.

## Documentation

- [`docs/superpowers/`](docs/superpowers/): the design document and implementation plan for moving the registry to
  PostgreSQL, written with the Superpowers skills.
- [`services/planner-service/docs/research/fao56.md`](services/planner-service/docs/research/fao56.md): the FAO-56
  research behind the irrigation formulas.
- [`.claude/skills/irrigation-calc-reference/`](.claude/skills/irrigation-calc-reference/SKILL.md): the irrigation
  formulas, units, rounding rules and worked examples that the planner follows exactly.
- [`docs/judgment-log.md`](docs/judgment-log.md): significant engineering decisions and their reasons.
