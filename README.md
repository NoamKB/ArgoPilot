# AgroPilot

AgroPilot helps a grower manage agricultural crops with modern AI. It answers the grower's daily question: *should I
water this plot today, and for how many minutes?*

The system was built in three phases, each on top of the previous one:

| Phase | What it added |
| --- | --- |
| 1. Registry API | `registry-service`: farms, plots, and the crop, soil and emitter catalogues |
| 2. Weather, planner and the daily plan | PostgreSQL for the registry, `weather-service`, `planner-service`, and the `frontend` |
| 3. CI/CD and cloud deployment | One CI pipeline (tests of every service, a dependency audit, a browser test), automatic deploys of the whole system to AWS EC2 with rollback, and plot photos stored in S3 |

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

**CI.** Every pull request into `main` runs [`ci.yaml`](.github/workflows/ci.yaml). Its six jobs run at the same time,
and all six must pass before a merge:

| Job | What it checks |
| --- | --- |
| `registry-test`, `weather-test`, `planner-test` | The service's tests, with 100% branch coverage. The coverage report is on the run's **Summary** page, also when tests fail. |
| `python-audit`, `frontend-audit` | Known security issues in the dependencies. Only a critical one fails the job ([`audit_gate.py`](.github/audit/audit_gate.py)). |
| `ui-test` | A real browser opens the app and reads today's plan for North block, with a fake weather provider ([`start_stack.sh`](.github/e2e/start_stack.sh)). |

An audit job can turn red with no change in the code, because new security advisories are published all the time. The
job's log names the package: update it in the lockfile.

**CD.** Every merge into `main` runs [`deploy.yaml`](.github/workflows/deploy.yaml), which deploys the whole system to
the EC2 server and checks that every service answers (see [How a deploy works](#how-a-deploy-works)).

## EC2 server

The whole system runs on one Ubuntu EC2 instance on AWS:

- The four services run as `systemd` services, and PostgreSQL runs in a Docker container. All of them start by
  themselves when the instance boots.
- The instance has an Elastic IP, so its address stays the same after a stop and start.
- Disk: a deploy adds about 2.5 GB to a clean Ubuntu install, so leave room to grow. Check free space with `df -h /`.

| What | Listens on | Reachable from |
| --- | --- | --- |
| `frontend` | `0.0.0.0:3000` | The internet: open `http://<ELASTIC_IP>:3000` |
| `registry-service`, `weather-service`, `planner-service` | `127.0.0.1:8000`, `:8001`, `:8002` | The instance only |
| PostgreSQL (container `agropilot-pg`, database `registry`) | `127.0.0.1:5436` | The instance only |

The Security Group needs inbound rules for 22 (SSH) and 3000 only. The other ports listen on `127.0.0.1`, so they are
not reachable from outside even with a rule.

### How a deploy works

Nothing on the instance is set up by hand. The same deploy works on a new, empty instance and on one that was
deployed many times:

1. The workflow connects over SSH, clones the repository to `/home/ubuntu/ArgoPilot` if needed, and checks out the
   commit being deployed.
2. [`deploy/deploy.sh`](deploy/deploy.sh) installs what is missing (Docker, uv, Node.js 24), starts PostgreSQL,
   installs each service's dependencies, writes each service's settings, creates any missing database tables, and
   builds the frontend.
3. It restarts the four services and checks that each one answers. If one doesn't, the job turns red and prints that
   service's log.

Good to know:

- The service definitions are in [`deploy/systemd/`](deploy/systemd/). Change them there, not on the server: every
  deploy overwrites the server's copy.
- Existing data is never changed. The demo farms and plots are loaded only into an empty database, and North block is
  then moved into season. A new instance therefore shows one plot with a recommendation and three out of season.
- Plot photos go to the S3 bucket `noam-agropilot-photos` (`us-east-1`). The instance holds no AWS keys: an IAM role
  attached to it allows only uploading and downloading in that bucket. Without the role, the photo routes answer `503`.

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

**Rollback:** if a deploy breaks the server, open the last green **deploy** run on the Actions tab and choose
**Re-run all jobs**. A re-run deploys that run's commit, so the server is back on the working version within a few
minutes. `main` does not change: fix or revert it next, or the next merge deploys the broken change again.
Never re-run an old **deploy-registry** run (the workflow's former name): it switches the registry back to SQLite.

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
- [`docs/instructor-clarifications.md`](docs/instructor-clarifications.md): clarifications that change or add to the
  original requirements.
