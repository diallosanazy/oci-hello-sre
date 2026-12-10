# oci-hello-sre

A containerized Flask web service running on Oracle Cloud Infrastructure. It serves a hello page and a health endpoint, and it recovers on its own after a process kill and after a VM reboot.

Time spent: about 2 hours.

---

## Prerequisites

- OCI Free Tier account, with a VM created in US East (Ashburn)
- SSH key for the VM, on the machine you connect from
- Docker installed on the VM, or install it with the commands in Setup
- Port 8080 open in the OCI Security List and in the host firewall, as shown in Network rules

---

## Architecture

```
Evaluator / Browser / curl
        |
        |  HTTP, TCP 8080
        v
+---- OCI: US East (Ashburn) --------------------------------------------+
| VCN: hello-sre-vcn                                                     |
| Internet Gateway                                                       |
| Public subnet + Default Security List                                  |
|   - Ingress TCP 8080 from 0.0.0.0/0  (app, public)                     |
|   - Ingress TCP 22 from <MY_IP>/32  (SSH, only my IP)                  |
|                                                                        |
|    +---- VM: VM.Standard.E2.1.Micro, Ubuntu 22.04 -------------------+ |
|    | Host firewall (iptables): allow 22, 8080; reject the rest       | |
|    | Docker Engine (systemd service, enabled at boot)                | |
|    |   +-- container "hello-sre" (image hello-sre:v1)                | |
|    |       gunicorn on 0.0.0.0:8080 -> Flask app                     | |
|    |       restart policy: unless-stopped                            | |
|    |       runs as non-root user "appuser"                           | |
|    +-----------------------------------------------------------------+ |
+------------------------------------------------------------------------+
```

- VM: `instance-20261210-0027`, public IP 129.158.210.57, 956 MiB RAM, 45 GB disk, 2 GB swap
- Image: `hello-sre:v1`, built from `python:3.12-slim`
- App: Flask 3.0.3 with Gunicorn 22.0.0, 1 worker, running as non-root user `appuser`
- No database. No other services.

---

## Endpoints

| Path | Response |
| --- | --- |
| `/` | `200` + `Hello from Al's OCI SRE demo!` |
| `/health` | `200` + `{"status":"ok"}` while the app process is responding |

---

## Files

| File | What it does |
| --- | --- |
| `app.py` | Flask app with `/` and `/health`, logs to stdout |
| `requirements.txt` | Pinned versions: Flask 3.0.3, gunicorn 22.0.0 |
| `Dockerfile` | Python 3.12 slim image, runs as non-root, gunicorn on `0.0.0.0:8080` |
| `evidence.txt` | Captured output from the kill test and reboot test |

---

## Setup

### VM setup

```bash
# 2 GB swap (kept after reboot)
sudo fallocate -l 2G /swapfile
sudo chmod 600 /swapfile
sudo mkswap /swapfile
sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab

# Docker, started at boot
sudo apt install -y docker.io
sudo systemctl enable --now docker
sudo usermod -aG docker ubuntu  # log out and back in after this
```

### Run the app

On the VM, in `~/hello-sre`:

```bash
docker build -t hello-sre:v1 .
docker run -d --name hello-sre --restart unless-stopped -p 8080:8080 hello-sre:v1
```

---

## Network rules

### 1. OCI Security List (cloud firewall)

| Direction | Protocol | Port | Source | Why |
| --- | --- | --- | --- | --- |
| Ingress | TCP | 8080 | `0.0.0.0/0` | App is public for the evaluator |
| Ingress | TCP | 22 | `<MY_IP>/32` | SSH only from my IP |

### 2. Host firewall on the VM (iptables)

OCI's Ubuntu image allows only SSH and rejects everything else. I added port 8080 above the REJECT rule and saved it so it stays after a reboot:

```bash
sudo iptables -L INPUT --line-numbers    # REJECT was on line 5
sudo iptables -I INPUT 5 -m state --state NEW -p tcp --dport 8080 -j ACCEPT
sudo netfilter-persistent save
```

---

## Verification

```bash
curl -i http://localhost:8080/
curl -i http://localhost:8080/health
curl -i http://129.158.210.57:8080/
curl -i http://129.158.210.57:8080/health
docker ps
docker logs hello-sre
```

All four curl checks returned HTTP 200.

---

## Failure and recovery

Results tested Dec 10, 2026. Full log in `evidence.txt`.

Kill test: I killed the container process. Docker restarted it in 2.8 seconds. RestartCount went from 0 to 1, and `/health` returned 200 again.

```bash
sudo kill -9 $(docker inspect -f '{{.State.Pid}}' hello-sre)
```

Reboot test: I ran `sudo reboot`. The container was back up about 1 to 1.5 minutes after the reboot started, and `/health` returned 200 again. The `--restart unless-stopped` flag is what brings it back.

```bash
sudo reboot
```

---

## Security

- SSH key only, no password login.
- Only port 8080 and SSH are open.
- The container runs as a non-root user.
- No credentials or secrets in the code, image, or this README.

---

## Logs

```bash
docker logs hello-sre
docker logs -f hello-sre
```

Each request is logged.

---

## Key decisions

- Flask and Gunicorn, not the Flask dev server, because Gunicorn is a proper production server and logs each request.
- 1 Gunicorn worker, because the VM has only 956 MiB RAM.
- `python:3.12-slim` image, to keep the image small on a small VM.
- 2 GB swap, because Docker and the app need more memory than the VM has.
- `--restart unless-stopped`, so the container comes back after a crash and after a reboot, but stays stopped if I stop it on purpose.
- Non-root user `appuser` in the container, to limit what the app can do if it is compromised.
- Pinned versions in `requirements.txt`, so a rebuild gives the same result.

## What if the process hangs, or the VM fails

- If the process is alive but hung, Docker will not restart it. The health endpoint may also hang, so a restart needs an outside check or a manual restart. That is the difference between a health check and a restart: the check only reports, it does not fix.
- If the VM fails, the service is down. There is no second VM, no load balancer, and no failover. That is the difference between process restart and high availability: restart fixes one process on one machine, high availability needs more than one machine.

---

## Limitations

- Single VM and single container. No load balancer, no high availability, no auto-scaling.
- No HTTPS, no database, no persistent storage. This is a demo, not production.
- A health endpoint only reports that the app is responding. It does not restart a hung process or provide VM high availability on its own.

---

## Cleanup

```bash
docker stop hello-sre && docker rm hello-sre
docker rmi hello-sre:v1
```

Terminate the VM in the OCI console when done, to avoid further charges.
