# EC2 server and deployment

The whole system runs on one Ubuntu EC2 instance on AWS, with Docker Compose:

- [`compose.yaml`](../compose.yaml) defines five containers: the four services and PostgreSQL. All of them start by
  themselves when the instance boots.
- The instance has no code on it, only Docker and the folder `/home/ubuntu/agropilot` with `compose.yaml`,
  `deploy/deploy.sh` and `.env`. The images come from Docker Hub.
- The instance has an Elastic IP, so its address stays the same after a stop and start.
- Disk: 20 GB. The images of the last two releases stay on it. Check free space with `df -h /`.

| Container | Listens on | Reachable from |
| --- | --- | --- |
| `frontend` | `0.0.0.0:3000` | The internet: open `http://<ELASTIC_IP>:3000` |
| `registry`, `weather`, `planner` | `127.0.0.1:8000`, `:8001`, `:8002` | The instance only |
| `db` (PostgreSQL 17, database `registry`) | No port on the instance | The other containers only |

The Security Group needs inbound rules for 22 (SSH) and 3000 only.

## How a deploy works

After a merge, [`ci.yaml`](../.github/workflows/ci.yaml) runs on `main`. It tests everything and pushes one image per
service to Docker Hub, tagged with the commit's SHA. Only when every job has passed does its last job call
[`deploy.yaml`](../.github/workflows/deploy.yaml):

1. The workflow copies `compose.yaml` and [`deploy/deploy.sh`](../deploy/deploy.sh) to the instance and runs the script.
2. The script installs Docker and Compose if they are missing, writes `.env`, and downloads the commit's images while
   the current release still runs. If an image is missing, the deploy stops here.
3. It starts the database and creates any missing tables.
4. It starts the new release and waits until every container is healthy. If one crashes or doesn't answer, the job
   turns red and prints the logs.
5. It removes AgroPilot images older than the last two successful releases.

The same deploy works on a new, empty instance and on one that was deployed many times.

Good to know:

- Existing data is never changed. The demo farms and plots are loaded only into an empty database, and North block is
  then moved into season. A new instance therefore shows one plot with a recommendation and three out of season.
- Plot photos go to the S3 bucket `noam-agropilot-photos` (`us-east-1`). The instance holds no AWS keys: an IAM role
  attached to it allows only uploading and downloading in that bucket. Without the role, the photo routes answer `503`.
- A container is one network hop further from the role's credentials than the instance itself. The instance's metadata
  option `HttpPutResponseHopLimit` must therefore be at least 2.
- Merge one pull request at a time. If two merges are close together, the older run could finish last and deploy the
  older version.

## Settings

Each value has one place:

| Kind | Name | Where |
| --- | --- | --- |
| Secret | `EC2_HOST`: the Elastic IP | Actions secret |
| Secret | `EC2_SSH_KEY`: the whole `.pem` file | Actions secret |
| Secret | `POSTGRES_PASSWORD`: from `openssl rand -hex 24` | Actions secret |
| Secret | `DOCKERHUB_USERNAME`, `DOCKERHUB_TOKEN` | Actions secrets. The server gets only the user name, to build the image names |
| Depends on the environment | `EC2_HOST_FINGERPRINT`: the instance's ECDSA host key fingerprint, `SHA256:...` | Actions variable. The job refuses to connect without it |
| Depends on the environment | `AWS_S3_BUCKET`, `AWS_REGION` | Actions variables |
| Fixed | Service URLs, timeouts, retries, forecast hours | `compose.yaml` |
| Version | `IMAGE_TAG` | The commit's SHA, set by the workflow |

Secrets and variables are in the repository on GitHub, under Settings → Secrets and variables → Actions.

**Different from the tutorial.** The exercise says to write every `.env` from Actions secrets. Here the script writes
one `.env` for Compose, from secrets and variables. Values that are not secret stay readable in GitHub and in Git, where
a review can see a change to them.

Keep a copy of `POSTGRES_PASSWORD`, and do not change it after the first deploy. PostgreSQL takes the password only
when it creates the volume, so after a change the registry would connect with a password the database does not know.

To read the fingerprint, run `ssh-keygen -lf /etc/ssh/ssh_host_ecdsa_key.pub` on the instance, over an SSH connection
you already trust. You can also find it in the EC2 console under Actions → Monitor and troubleshoot → Get system log.
The fingerprint changes only when the instance is replaced.

The images are public, so the instance downloads them without logging in. With private repositories, the instance would
need its own `docker login` with a read-only Docker Hub token before the download.

## Rollback

If a release breaks the server, open the last green **ci** run of `main` on the Actions tab, open its **deploy** job and
choose **Re-run job**. It deploys that run's commit again. The previous release's images are still on the instance, and
older ones are downloaded from Docker Hub. `main` does not change: fix or revert it next, or the next merge deploys the broken change again.

Never re-run a **deploy** run from before the move to Compose (a separate workflow run, not a job inside **ci**): it
starts the old systemd setup on the same ports.

## Deploy to another instance

For example, to a temporary clean instance for testing: Actions → **deploy** → **Run workflow**. Enter that instance's
public IP, its ECDSA fingerprint, and the full SHA of a commit on `main` as the image tag. All three are required, so a
manual run never deploys to production by accident. The instance must accept the same SSH key.

## SSH access

Add this alias to `~/.ssh/config`:

```sshconfig
Host agropilot-ec2
    HostName <ELASTIC_IP>
    User ubuntu
    IdentityFile ~/.ssh/ozveruach-dev-ec2-key.pem
    IdentitiesOnly yes
```

Then connect with `ssh agropilot-ec2`. Without the alias:

```bash
ssh -i ~/.ssh/ozveruach-dev-ec2-key.pem ubuntu@<ELASTIC_IP>
```

## Managing the services

Run these commands on the EC2 instance. The services are `db`, `registry`, `weather`, `planner` and `frontend`:

```bash
cd ~/agropilot
sudo docker compose ps                          # state and health of every container
sudo docker compose logs --tail 50 registry     # recent logs; add -f to follow them
sudo docker compose restart registry
sudo docker compose exec db psql -U agropilot -d registry   # SQL shell on the registry database
```

The data is in the Docker volume `agropilot_pgdata`. It survives deploys, restarts and `docker compose down`. **Never
add `-v` to `docker compose down`**: it deletes the volume.

## After a stop and start

Stop the instance when it is not needed, to avoid compute charges. EBS storage charges may continue.

The Elastic IP keeps the address the same, so `~/.ssh/config` and the `EC2_HOST` secret do not change. After a start,
wait until the instance's status checks pass, connect, and check that everything started by itself:

```bash
cd ~/agropilot && sudo docker compose ps        # expect "healthy" five times
```

To check the system from outside, open `http://<ELASTIC_IP>:3000` in a browser. The APIs answer only on the instance
itself.
