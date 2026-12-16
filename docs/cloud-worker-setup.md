# Cloud Docker worker and Redis setup

This guide keeps the API on Render and runs the existing Docker/RQ worker on a dedicated Ubuntu Amazon EC2 instance. It reuses the existing Upstash Redis-compatible TLS TCP endpoint so the Render API and worker share the same queue. AWS credits apply only to eligible charges and only until exhausted or expired; a displayed balance does not prove that EC2, storage, networking, or every related charge is covered. Verify the credit details and estimate the complete regional cost before creating anything. This is for staging and evaluation, not a production availability promise.

```mermaid
graph LR
  Vercel --> RenderAPI[Render API]
  RenderAPI -->|TLS REDIS_URL| Upstash[(Upstash Redis)]
  Upstash -->|TLS REDIS_URL| EC2[AWS EC2 Ubuntu: RQ worker + egress proxy]
  EC2 -->|Docker socket, host-local only| Runner[Isolated execution container]
  Runner -->|network none or internal job network| Proxy[Allowlisted Nango proxy]
  Proxy --> Nango --> Providers
```

## Important limits and security

- Docker Engine itself does not issue an application API key. EC2 uses an SSH key pair: AWS stores the public key on the instance, while you keep the downloaded private key on your computer. Do not create AWS access keys for the worker; it does not need to call AWS APIs.
- Upstash's `REDIS_URL` is a secret connection string. RQ requires the Redis TCP protocol; copy the **TCP** connection URL (`rediss://...`) from Upstash, not its HTTPS REST URL or REST token.
- The Docker worker mounts `/var/run/docker.sock`. Access to that socket is effectively host-root access, so dedicate this instance to Sturdy and never publish the socket or port `2375` to the internet. The workflow runner remains isolated from arbitrary networking; do not remove its Docker resource limits, `--network=none`, or the provider proxy boundary. EC2 security groups control instance traffic but do not replace the Docker network and proxy restrictions.
- Do not open inbound ports `6379` (Redis) or `8080` (egress proxy). The VM only needs inbound SSH restricted to your own IP; outbound connections are needed for Redis TLS, Supabase HTTPS, Nango HTTPS, and image downloads.
- AWS credits are not automatically a lifetime or hard spending cap. In AWS Console open **Billing and Cost Management → Credits** (or **AWS Settings → Billing**, depending on the account experience), inspect each credit's remaining balance, expiration, status, and **eligible services**, and confirm EC2 and the related services are covered. If the expiry or eligibility is unclear, ask AWS Support before proceeding. Estimate EC2 compute, EBS volumes/snapshots, public IPv4, and data transfer in the selected region. Create an AWS Budget with email alerts before launch, but do not treat alerts as a hard cap or real-time spending block. Do not add a payment method or enable paid services beyond the credit amount you explicitly approve. Upstash Free also has usage/storage limits; check its current pricing page. This is not a production SLA.
- Never paste secrets into chat, Git, screenshots, issue logs, or `NEXT_PUBLIC_*` variables. Do not display the contents of `backend/.env`.

## 1. Verify the existing shared Redis database

The shared Upstash TLS Redis endpoint is already configured for the Render API. Reuse that database; do not create a second queue database.

1. Sign in at [Upstash Console](https://console.upstash.com/) and open the database currently used by Sturdy's Render API.
2. Confirm it is on the intended Free plan and inspect its region, usage, and current limits. Do not add a payment method or upgrade under the `$0/month` budget.
3. Open its **Connect** panel and confirm a **TCP** connection URL is available with `rediss://` TLS. Treat the URL as a secret; do not copy it into chat or logs. The exact same URL must be configured privately on the EC2 instance when it is provisioned.

The current Upstash Free limits are listed on [Upstash Redis pricing](https://upstash.com/pricing/redis) and can change. If the quota is exceeded, queue operations can fail; monitor usage and leave billing disabled.

## 2. Verify AWS credits and approve an estimate before creating an instance

Do not launch an EC2 instance until all checks below are complete and you explicitly approve the estimated credit use.

1. Sign in to the [AWS Console](https://console.aws.amazon.com/) and open **Billing and Cost Management → Credits** (or **AWS Settings → Billing → credits**). Record the credit description/source, remaining balance, status, expiration date, and eligible-services list. The reported `$120` balance and absence of an expiry displayed in one view are not enough to conclude that the credit is lifetime or EC2-eligible.
2. Check existing AWS usage and confirm the account is in good standing. Do not switch account plans, accept a paid support plan, add a payment method, or create any resources during this check. If the credit entry does not show whether Amazon EC2, EBS, VPC/public IPv4, and data transfer are eligible, ask AWS Support and pause.
3. Check the Render API's region, then choose a nearby AWS region. In the EC2 launch wizard, confirm an official Canonical Ubuntu Server LTS AMI and an instance type are available in that region. As an initial test target, compare types with at least 2 vCPU and 4 GiB RAM; the worker, proxy, Docker daemon, and sandbox need to run together. This is a capacity target, not a promise that a specific type is free or eligible.
4. Use the [AWS Pricing Calculator](https://calculator.aws/) and the EC2 launch summary to estimate the expected running hours, instance type, encrypted 20-GiB gp3 root volume, public IPv4, snapshots (if any), and outbound data transfer. Do not add a NAT Gateway, load balancer, Elastic IP, or other paid network service for this single-instance setup. Note that a public IPv4 address is billed separately under current AWS pricing; verify its current regional rate and whether your credit covers it.
5. In **AWS Budgets**, create an account-wide cost budget with email alerts at conservative actual/forecast thresholds. Budgets notify you; they do not stop the instance or guarantee that spending stays below the threshold. Write down the estimated monthly cost and how much credit would remain if all relevant charges are eligible.
6. Share only the credit source/eligible-services result, expiry shown (or “not displayed”), region, instance type, runtime, disk size, and estimate. Do not share account IDs, payment data, access keys, or credentials. Provisioning remains blocked until you explicitly approve the estimated credit consumption; if the estimate or credit terms are unclear, stop without creating resources.

## 3. Launch an EC2 instance from an Ubuntu AMI

An **EC2 instance** is the virtual machine. An **AMI** (Amazon Machine Image) is the boot image/template used to create it. For the first worker, choose the official Ubuntu AMI supplied by Canonical in the EC2 wizard; do not create a custom AMI first. A custom AMI is an optional image made from a configured instance and is unnecessary for a single worker. Never bake `.env` files, API keys, Redis URLs, SSH private keys, or other secrets into an AMI or its snapshots. Do not create an AMI from the configured worker unless you have first removed secrets and verified that neither the image nor retained snapshots contain them.

After the credit, estimate, and explicit approval gates are complete:

1. In AWS Console, select the approved region and open **EC2 → Instances → Launch instances**. Name it `sturdy-cloud-worker` and choose **Ubuntu Server 24.04 LTS, 64-bit (x86)** from **Application and OS Images (Amazon Machine Image)**, verifying the publisher is Canonical. If that exact image is unavailable in the approved region, choose another current Canonical Ubuntu LTS x86_64 image and recheck the estimate. Do not choose an Ubuntu Pro or Marketplace image unless its extra pricing is included in the estimate.
2. Choose only the approved instance type. Use one encrypted 20-GiB gp3 root EBS volume; this is estimated at about $1.92/month in Singapore and leaves room for Ubuntu, Docker images, and the Sturdy worker. Avoid additional volumes and snapshots until needed.
3. Under **Key pair (login)**, create a dedicated key pair in this region and download its private `.pem` file, or import a public key you already control. Keep the private key on your Windows computer in a protected folder; AWS cannot show it again. Never paste it into chat or upload it to the instance.
4. Under **Network settings**, use a security group dedicated to this worker. Permit inbound SSH (`TCP 22`) from **My IP** only (`/32`). Do not permit inbound ports `6379`, `2375`, `8080`, `80`, or `443`; this worker has no public web listener. Leave outbound access sufficient for TLS Redis, Supabase HTTPS, Nango (only when later enabled), and image downloads. The Docker proxy and sandbox network policies remain the enforcement boundary for provider operations.
5. Do not attach an IAM role with broad permissions. The worker currently does not call AWS APIs. Do not create access keys. (Systems Manager Session Manager can be considered later, but it requires a correctly scoped instance role and additional setup.)
6. Review the region, AMI, architecture, instance, storage, key pair, security group, and estimated charges. Launch only if the summary matches the approved estimate and the credit eligibility has been confirmed. Do not accept a prompt to upgrade plans or attach payment credentials.
7. Once the instance passes EC2 status checks, copy its public IPv4 address and connect from PowerShell using the private key and Ubuntu's default username:

   ```powershell
   ssh -i "$env:USERPROFILE\.ssh\sturdy-aws-worker.pem" ubuntu@<PUBLIC_IPV4>
   ```

   Replace `<PUBLIC_IPV4>` with the address shown in EC2. If your ISP changes your IP, update the SSH security-group source to your new IP; do not change it to `0.0.0.0/0`.

## 4. Install Docker Engine on the EC2 instance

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

   If `/opt/sturdy` already exists, update that checkout instead of cloning over it. The environment file is private to the EC2 instance and ignored by Git.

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

## 6. Verify Render and EC2 use the same Redis URL

1. In Render Dashboard, open **sturdy-api** → **Environment** and confirm `REDIS_URL` is present. It was configured for the API previously; do not overwrite it unless a private comparison shows it differs from the intended existing Upstash TCP TLS endpoint.
2. After launching EC2, enter that same URL privately in its `.env` and compare the endpoint/database selection without displaying the credential. The API and worker must share the queue; do not use separate Redis databases or the Upstash REST URL.
3. In `/opt/sturdy/backend`, build the sandbox image and start the cloud worker stack:

   ```sh
   sudo docker build --pull -t sturdy-runner:local -f worker/Dockerfile worker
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
2. Run the **saved version**. In the history page, confirm the execution reaches `succeeded` and both steps have successful outcomes. The EC2 worker logs should show the job, and its sandbox container should be removed after completion.
3. Confirm an invalid or unsupported node fails safely. Do not test by adding arbitrary URLs or code; the runner intentionally does not support them.
4. If a run fails, inspect Render API logs, worker logs, Upstash usage, and EC2 Docker status without copying credentials into a report. On the instance, `sudo docker ps -a` should not show completed `sturdy-run-*` containers.

## 8. Enable the already-allowlisted provider egress only after the basic run passes

Provider actions are an optional second step. Keep them disabled until a test Nango connection and the proxy are ready.

1. Generate a high-entropy signing secret on the VM with `openssl rand -hex 32`. Add that same value privately as `EGRESS_PROXY_SIGNING_KEY` in the VM `.env` and Render's `sturdy-api` environment. Do not send it through chat.
2. Add the Nango **Environment API key** as `NANGO_API_KEY` in the VM `.env` for the egress proxy. Do not put this key in Vercel or the sandbox workflow definition.
3. Set `EXECUTION_EGRESS_ENABLED=true` on both the VM and Render API, and set Render's `EXECUTION_DOCKER_NETWORK=sturdy-jobs`. Keep the cloud Compose network name unchanged. Restart the Compose stack and wait for the Render redeploy.
4. Test only a supported Google Sheets or Slack operation using a development account. Confirm that the operation succeeds through the proxy and that arbitrary destinations remain denied. If any of the shared settings are missing or differ, keep egress disabled.

## 9. Monitor usage and shut down safely

1. Review AWS Budgets notifications and the Billing **Credits** and **Bills** pages regularly. Cost and credit data can be delayed; an alert is not a guaranteed stop mechanism.
2. When testing is paused, stop the EC2 instance from the console. This stops compute charges, but the EBS root volume remains and can continue consuming eligible credits or create uncovered charges. An auto-assigned public IPv4 address may change when the instance stops; do not allocate an Elastic IP for this worker.
3. If the test environment is no longer needed, verify that no workflow data or logs must be retained, then terminate the instance. Review **Volumes**, **Snapshots**, and **Elastic IPs** and delete only Sturdy resources that are no longer needed; never delete unrelated AWS resources. Confirm the final bill/credit usage afterward.

## Credential placement summary

| Value | Where it comes from | Where it belongs |
|---|---|---|
| `REDIS_URL` | Upstash database → Connect → TCP | Render `sturdy-api` Environment and VM `/opt/sturdy/backend/.env` |
| SSH private key | Generated on your Windows computer | Windows `.ssh` directory only |
| SSH public key | Matching public key | EC2 key-pair setup/import |
| `SUPABASE_SERVICE_ROLE_KEY` | Existing Sturdy server key in Supabase/backend configuration | VM `.env` only for this worker; never browser/Vercel |
| `NANGO_API_KEY` | Nango Environment Settings → API Keys | VM `.env` for the egress proxy; server-side only |
| `EGRESS_PROXY_SIGNING_KEY` | Generate with `openssl rand -hex 32` | Same private value in Render API Environment and VM `.env` |

There is no Docker API key to create. A Docker Hub registry token is not needed for this setup when using the public base images and building locally on the VM.

## External setup gates

- The Render API queue-readiness change and cloud worker stack are present in the deployed source revision. The current evaluation EC2 instance is running in Singapore; its worker and egress-proxy Compose services are up, Supabase REST and proxy health return HTTP 200, Redis `PING` succeeds, the worker listens to `workflow-executions` and `sentry-triage`, and the Docker job network is internal. A worker restart with empty queues recovered and re-registered successfully. Provider egress remains disabled. The bootstrap parameter and temporary IAM permission used during setup have been removed; the instance has no inbound security-group rules and is managed through Systems Manager.
- An authenticated Sturdy workflow success and failure path have not yet been verified; this requires a signed-in workspace session. Keep production workflow runs and provider egress gated until those tests pass. The AWS-specific runbook edits are local and uncommitted; the running VM does not depend on them. Credit alerts are not a spending cap; review the bill and credit balance regularly.
- AWS credits may be exhausted, expire, or exclude a service/charge; any uncovered amount may be billed to the account. Stopping EC2 stops compute billing but EBS storage can continue to incur charges; public IPv4 charges depend on the address state and current AWS pricing. Upstash may throttle or reject queue operations at its free limits. Treat this as a test environment, not reliable production execution. A production worker needs an approved, monitored hosting budget and durable queue service.

References: [AWS credit details](https://docs.aws.amazon.com/accounts/latest/reference/view-redeem-credits.html), [Applying AWS credits](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/useconsolidatedbilling-credits.html), [AWS EC2 pricing](https://aws.amazon.com/ec2/pricing/on-demand), [AWS VPC public IPv4 pricing](https://aws.amazon.com/vpc/pricing), [AWS Pricing Calculator](https://calculator.aws/), [AWS Budgets](https://aws.amazon.com/aws-cost-management/aws-budgets/pricing), [EC2 launch guide](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/EC2_GetStarted.html), [Ubuntu AMIs on EC2](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/AMIs.html), [EC2 key pairs](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ec2-key-pairs.html), [EC2 security group SSH rules](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/security-group-rules-reference.html), [Create an AMI](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/creating-an-ami-ebs.html), [Docker Engine on Ubuntu](https://docs.docker.com/engine/install/ubuntu/), [Upstash Redis TCP setup](https://upstash.com/docs/redis/overall/getstarted), [Upstash Redis pricing](https://upstash.com/pricing/redis), [Upstash Redis compatibility](https://upstash.com/docs/redis/overall/compatibility).