# Cloud Docker worker and Redis setup

This guide keeps the API on Render and runs the existing Docker/RQ worker on a dedicated Ubuntu VM in Azure for Students. It uses the existing Upstash Redis-compatible TCP endpoint so the Render API and VM share the same queue securely. Azure student credit is finite: the VM consumes credit and is not zero-cost. Use this only after checking eligibility, remaining credit and expiry, reviewing a region-specific cost estimate, and explicitly approving that credit use. It is for staging and evaluation, not a production availability promise.

```mermaid
graph LR
  Vercel --> RenderAPI[Render API]
  RenderAPI -->|TLS REDIS_URL| Upstash[(Upstash Redis)]
  Upstash -->|TLS REDIS_URL| Azure[Azure Ubuntu VM: RQ worker + egress proxy]
  Azure -->|Docker socket, host-local only| Runner[Isolated execution container]
  Runner -->|network none or internal job network| Proxy[Allowlisted Nango proxy]
  Proxy --> Nango --> Providers
```

## Important limits and security

- Docker Engine itself does not issue an application API key. The Azure VM uses an SSH key pair: provide only the public key when creating the VM and keep the private key on your computer.
- Upstash's `REDIS_URL` is a secret connection string. RQ requires the Redis TCP protocol; copy the **TCP** connection URL (`rediss://...`) from Upstash, not its HTTPS REST URL or REST token.
- The Docker worker mounts `/var/run/docker.sock`. Access to that socket is effectively host-root access, so dedicate this VM to Sturdy and never publish the socket or port `2375` to the internet. The workflow runner remains isolated from arbitrary networking; do not remove its Docker resource limits, `--network=none`, or the provider proxy boundary.
- Do not open inbound ports `6379` (Redis) or `8080` (egress proxy). The VM only needs inbound SSH restricted to your own IP; outbound connections are needed for Redis TLS, Supabase HTTPS, Nango HTTPS, and image downloads.
- Azure for Students provides a finite credit allowance under its offer terms. The VM, managed disk, public IP, and outbound data transfer can consume credit; check all applicable line items in the Azure Pricing Calculator for the chosen region and expected runtime. When credit expires or is exhausted, Azure may disable the subscription and its resources. Do not upgrade to pay-as-you-go or add a payment method. Upstash Free also has usage/storage limits; check its current pricing page. This is not a production SLA.
- Never paste secrets into chat, Git, screenshots, issue logs, or `NEXT_PUBLIC_*` variables. Do not display the contents of `backend/.env`.

## 1. Verify the existing shared Redis database

The shared Upstash TLS Redis endpoint is already configured for the Render API. Reuse that database; do not create a second queue database.

1. Sign in at [Upstash Console](https://console.upstash.com/) and open the database currently used by Sturdy's Render API.
2. Confirm it is on the intended Free plan and inspect its region, usage, and current limits. Do not add a payment method or upgrade under the `$0/month` budget.
3. Open its **Connect** panel and confirm a **TCP** connection URL is available with `rediss://` TLS. Treat the URL as a secret; do not copy it into chat or logs. The exact same URL must be configured privately on the Azure VM when it is provisioned.

The current Upstash Free limits are listed on [Upstash Redis pricing](https://upstash.com/pricing/redis) and can change. If the quota is exceeded, queue operations can fail; monitor usage and leave billing disabled.

## 2. Verify Azure student credit and approve an estimate before creating a VM

Do not create a VM until all checks below are complete and you explicitly approve the estimated credit use.

1. Sign in to the [Azure portal](https://portal.azure.com/) and confirm the selected subscription is **Azure for Students**, not Azure for Students Starter or a pay-as-you-go subscription. Do not change the offer or add a payment method.
2. Open the [Azure Sponsorships portal](https://www.microsoftazuresponsorships.com/) with the same account. Record the remaining credit and its expiration date. Also inspect the usage breakdown for existing resources. If you cannot confirm the offer, balance, or expiry, stop here.
3. Choose a candidate Azure region close to the Render API and confirm a suitable Ubuntu VM size is available for your subscription in that region. The worker, egress proxy, and at least one sandbox container must fit concurrently; do not assume a size or free allowance without checking availability and the estimate.
4. Use the [Azure Pricing Calculator](https://azure.microsoft.com/pricing/calculator/) to estimate the selected Linux VM for its expected hours of operation, managed OS/data disk, public IPv4, and outbound network transfer. Confirm the estimate uses the correct region and currency and does not rely on pay-as-you-go conversion. Write down the estimated monthly/total credit consumption and the amount of credit that would remain.
5. Share only the subscription offer name, region, VM size, remaining-credit/expiry figures, and estimate—not subscription credentials or keys. Provisioning stays blocked until you explicitly approve consuming that estimated student credit. If the estimate is unacceptable, stop without creating resources.

## 3. Create the Azure Linux VM and SSH access

After the credit and estimate gate is approved:

1. In Azure portal, open **Virtual machines** → **Create** → **Azure virtual machine**. Select the verified Azure for Students subscription and a resource group dedicated to Sturdy. Choose Ubuntu Server LTS and the region and VM size from the approved estimate.
2. Under administrator account, choose **SSH public key** authentication. Use a dedicated key pair; upload only the public key. If you generate the key on Windows, do not overwrite an existing key:

   ```powershell
   New-Item -ItemType Directory -Force "$env:USERPROFILE\.ssh"
   ssh-keygen -t ed25519 -C "sturdy-cloud-worker" -f "$env:USERPROFILE\.ssh\sturdy-cloud-worker"
   ```

3. Under **Inbound port rules**, allow **SSH (22)** only, and restrict its source to your current public IP (`/32`) using the network security group rule. Do not open Redis (`6379`), Docker (`2375`), or proxy (`8080`) ports. The worker does not need public HTTP/HTTPS ingress.
4. Review the final estimate and subscription one more time on the Azure **Review + create** page. Create only after it still matches the approved region, size, disk, and credit budget. If Azure indicates pay-as-you-go or a charge outside the approved credit, cancel.
5. Keep the private key file on your Windows computer; do not upload, commit, or send it. Connect from PowerShell using the username and public IP shown by Azure:

   ```powershell
   ssh -i "$env:USERPROFILE\.ssh\sturdy-cloud-worker" <ADMIN_USERNAME>@<PUBLIC_IP>
   ```

   Replace `<PUBLIC_IP>` with the VM's address and use the exact administrator username you selected.

## 4. Install Docker Engine on the VM

Follow Docker's current [Ubuntu Engine installation guide](https://docs.docker.com/engine/install/ubuntu/) and install the Docker Compose plugin. Verify on the VM:

```sh
sudo systemctl enable --now docker
sudo docker version
sudo docker compose version
```

Use `sudo docker` rather than adding an SSH user to the `docker` group; Docker access is root-equivalent. The host Docker socket must remain local to the VM.

## 5. Configure the worker's private environment

1. Deploy the repository revision that contains `backend/docker-compose.cloud-worker.yml` to the VM. The repository is public, so cloning it does not require a GitHub token. In the VM:

   ```sh
   sudo git clone --branch main --depth 1 https://github.com/darshitp091/sturdy-workflow-platform.git /opt/sturdy
   cd /opt/sturdy/backend
   sudo cp .env.example .env
   sudo chmod 600 .env
   sudo nano .env
   ```

   If `/opt/sturdy` already exists, update that checkout instead of cloning over it. The environment file is private to the VM and ignored by Git.

2. Set these values in `/opt/sturdy/backend/.env`:

   ```dotenv
   SUPABASE_URL=<the Sturdy Supabase project URL>
   SUPABASE_SERVICE_ROLE_KEY=<the existing server-only service-role/secret key>
   REDIS_URL=<the Upstash TCP TLS URL copied in step 1>
   EXECUTION_SANDBOX_IMAGE=sturdy-runner:local
   EXECUTION_TIMEOUT_SECONDS=60
   EXECUTION_EGRESS_ENABLED=false
   ```

   Use the existing Sturdy Supabase project URL and server-only key already held in the trusted backend configuration. If you need to retrieve the key, use Supabase Dashboard → **Project Settings** → **API Keys** and select the server-side `service_role`/secret key—not the publishable/anon key. This key is highly privileged; do not put it in Vercel or share it.

3. For the first queue test, leave `EXECUTION_EGRESS_ENABLED=false`. Provider actions will remain unavailable until the signing key and Nango server key are configured on both sides. Do not paste the example placeholders above literally.

## 6. Verify Render and the VM use the same Redis URL

1. In Render Dashboard, open **sturdy-api** → **Environment** and confirm `REDIS_URL` is present. It was configured for the API previously; do not overwrite it unless a private comparison shows it differs from the intended existing Upstash TCP TLS endpoint.
2. After creating the VM, enter that same URL privately in its `.env` and compare the endpoint/database selection without displaying the credential. The API and worker must share the queue; do not use separate Redis databases or the Upstash REST URL.
3. In `/opt/sturdy/backend`, build the sandbox image and start the cloud worker stack:

   ```sh
   sudo docker build --pull -t sturdy-runner:local -f worker/Dockerfile .
   sudo docker compose -f docker-compose.cloud-worker.yml config --quiet
   sudo docker compose -f docker-compose.cloud-worker.yml up -d --build
   sudo docker compose -f docker-compose.cloud-worker.yml ps
   ```

   The cloud Compose file does not run a Redis container; it requires `REDIS_URL` and never publishes the egress proxy or Docker daemon. The local Compose stack remains separate and can continue using its local Redis container.

4. Check the worker logs and registered queues without printing environment variables:

   ```sh
   sudo docker compose -f docker-compose.cloud-worker.yml logs --tail=100 worker
   sudo docker compose -f docker-compose.cloud-worker.yml exec worker python -c 'from app.config import get_settings; from redis import Redis; from rq import Worker; c=Redis.from_url(get_settings().redis_url); c.ping(); print([(w.name, w.queue_names()) for w in Worker.all(connection=c)])'
   ```

   The worker must list `workflow-executions` (and `sentry-triage`). The Render API now checks that a worker is listening to the workflow queue before accepting a run.

## 7. Run a safe end-to-end test

1. Sign in to Sturdy and create/save a small manual-trigger → Set a value workflow.
2. Run the **saved version**. In the history page, confirm the execution reaches `succeeded` and both steps have successful outcomes. The VM's worker logs should show the job, and its sandbox container should be removed after completion.
3. Confirm an invalid or unsupported node fails safely. Do not test by adding arbitrary URLs or code; the runner intentionally does not support them.
4. If a run fails, inspect Render API logs, worker logs, Upstash usage, and VM Docker status without copying credentials into a report. On the VM, `sudo docker ps -a` should not show completed `sturdy-run-*` containers.

## 8. Enable the already-allowlisted provider egress only after the basic run passes

Provider actions are an optional second step. Keep them disabled until a test Nango connection and the proxy are ready.

1. Generate a high-entropy signing secret on the VM with `openssl rand -hex 32`. Add that same value privately as `EGRESS_PROXY_SIGNING_KEY` in the VM `.env` and Render's `sturdy-api` environment. Do not send it through chat.
2. Add the Nango **Environment API key** as `NANGO_API_KEY` in the VM `.env` for the egress proxy. Do not put this key in Vercel or the sandbox workflow definition.
3. Set `EXECUTION_EGRESS_ENABLED=true` on both the VM and Render API, and set Render's `EXECUTION_DOCKER_NETWORK=sturdy-jobs`. Keep the cloud Compose network name unchanged. Restart the Compose stack and wait for the Render redeploy.
4. Test only a supported Google Sheets or Slack operation using a development account. Confirm that the operation succeeds through the proxy and that arbitrary destinations remain denied. If any of the shared settings are missing or differ, keep egress disabled.

## Credential placement summary

| Value | Where it comes from | Where it belongs |
|---|---|---|
| `REDIS_URL` | Upstash database → Connect → TCP | Render `sturdy-api` Environment and VM `/opt/sturdy/backend/.env` |
| SSH private key | Generated on your Windows computer | Windows `.ssh` directory only |
| SSH public key | Matching `.pub` file | Azure VM creation form |
| `SUPABASE_SERVICE_ROLE_KEY` | Existing Sturdy server key in Supabase/backend configuration | VM `.env` only for this worker; never browser/Vercel |
| `NANGO_API_KEY` | Nango Environment Settings → API Keys | VM `.env` for the egress proxy; server-side only |
| `EGRESS_PROXY_SIGNING_KEY` | Generate with `openssl rand -hex 32` | Same private value in Render API Environment and VM `.env` |

There is no Docker API key to create. A Docker Hub registry token is not needed for this setup when using the public base images and building locally on the VM.

## External setup gates

- The Render API needs a deployment containing the current queue changes before its worker check is reliable. The cloud worker stack and these docs must also be present in the GitHub revision cloned by the Azure VM.
- No cloud resource or VM is created by these repository changes. Azure provisioning remains gated on verified Azure for Students eligibility, remaining credit, expiry, an approved region/size-specific VM/disk/network estimate, and explicit approval to consume that credit. Never upgrade to pay-as-you-go or add a payment method.
- Azure student credit is finite and does not provide production uptime; resources can be disabled when the offer expires or credit is exhausted. Upstash may throttle or reject queue operations at its free limits. Treat this as a test environment, not reliable production execution. A production worker needs an approved, monitored hosting budget and durable queue service.

References: [Azure for Students credit and expiry](https://learn.microsoft.com/en-us/azure/cost-management-billing/manage/azurestudents-subscription-disabled), [Azure for Students offer FAQ](https://learn.microsoft.com/en-us/azure/education-hub/azure-dev-tools-teaching/program-faq), [Azure Linux VM quickstart](https://learn.microsoft.com/en-us/azure/virtual-machines/linux/quick-create-portal), [Azure Pricing Calculator](https://azure.microsoft.com/pricing/calculator/), [Azure SSH from Windows](https://learn.microsoft.com/en-us/azure/virtual-machines/linux/ssh-from-windows), [Upstash Redis TCP setup](https://upstash.com/docs/redis/overall/getstarted), [Upstash Redis pricing](https://upstash.com/pricing/redis), [Upstash Redis compatibility](https://upstash.com/docs/redis/overall/compatibility), [Docker Engine on Ubuntu](https://docs.docker.com/engine/install/ubuntu/).