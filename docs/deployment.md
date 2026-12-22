# EC2 server and deployment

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

## How a deploy works

Nothing on the instance is set up by hand. The same deploy works on a new, empty instance and on one that was
deployed many times:

1. The workflow connects over SSH, clones the repository to `/home/ubuntu/ArgoPilot` if needed, and checks out the
   commit being deployed.
2. [`deploy/deploy.sh`](../deploy/deploy.sh) installs what is missing (Docker, uv, Node.js 24), starts PostgreSQL,
   installs each service's dependencies, writes each service's settings, creates any missing database tables, and
   builds the frontend.
3. It restarts the four services and checks that each one answers. If one doesn't, the job turns red and prints that
   service's log.

Good to know:

- The service definitions are in [`deploy/systemd/`](../deploy/systemd/). Change them there, not on the server: every
  deploy overwrites the server's copy.
- Existing data is never changed. The demo farms and plots are loaded only into an empty database, and North block is
  then moved into season. A new instance therefore shows one plot with a recommendation and three out of season.
- Plot photos go to the S3 bucket `noam-agropilot-photos` (`us-east-1`). The instance holds no AWS keys: an IAM role
  attached to it allows only uploading and downloading in that bucket. Without the role, the photo routes answer `503`.

## GitHub settings

These are in the repository on GitHub (Settings → Secrets and variables → Actions):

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

## Rollback

If a deploy breaks the server, open the last green **deploy** run on the Actions tab and choose **Re-run all jobs**.
A re-run deploys that run's commit, so the server is back on the working version within a few minutes. `main` does not change: fix or revert it next, or the next merge deploys the broken change again.
Never re-run an old **deploy-registry** run (the workflow's former name): it switches the registry back to SQLite.

## Deploy to another instance

For example, to a temporary clean instance for testing: Actions → **deploy** → **Run workflow**, then enter that
instance's public IP and its ECDSA fingerprint. A manual run has no default host, so it never deploys to production by accident. The instance must accept the same SSH key.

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

Run these commands on the EC2 instance. The units are `registry`, `weather`, `planner` and `frontend`:

```bash
sudo systemctl status registry.service    # or: start, stop, restart
sudo journalctl -u registry.service -n 50 # View recent logs
sudo journalctl -fu registry.service      # Follow logs

sudo docker ps                            # Is the agropilot-pg container running?
sudo docker logs agropilot-pg --tail 50   # PostgreSQL logs
sudo docker exec -it agropilot-pg psql -U postgres -d registry   # SQL shell on the registry database
```

## After a stop and start

Stop the instance when it is not needed, to avoid compute charges. EBS storage charges may continue.

The Elastic IP keeps the address the same, so `~/.ssh/config` and the `EC2_HOST` secret do not change. After a start,
wait until the instance's status checks pass, connect, and check that everything started by itself:

```bash
systemctl is-active registry weather planner frontend   # expect "active" four times
sudo docker ps --filter name=agropilot-pg
curl http://127.0.0.1:8000/health         # each one: {"status":"ok"}
curl http://127.0.0.1:8001/health
curl http://127.0.0.1:8002/health
```

To check the system from outside, open `http://<ELASTIC_IP>:3000` in a browser. The APIs answer only on the instance
itself.
