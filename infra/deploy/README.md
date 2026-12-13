# AWS EC2 + Docker Compose Deployment (API-Key Protected)

This directory pairs with `infra/terraform/` to deploy the full `sentiment-system` stack on a single AWS EC2 instance backed by an encrypted 30 GB EBS volume, exposing only Caddy (`80`/`443` with automatic HTTPS) protected by a service-level API key.

All internal services (`app:8000`, `postgres:5432`, `qdrant:6333`, `prometheus:9090`, `grafana:3000`) stay bound to `127.0.0.1` and are blocked by the AWS Security Group.

## 1. Local Prerequisites

1. **AWS CLI** (`aws --version`) authenticated via `aws configure` or `aws sso login` using a dedicated IAM user/role (never root credentials).
2. **Terraform** (`>= 1.6`):
   ```bash
   brew tap hashicorp/tap
   brew install hashicorp/tap/terraform
   ```
3. **SSH public key** (optional if using AWS SSM Session Manager): `~/.ssh/id_ed25519.pub`.

## 2. Provision EC2 + EBS with Terraform

```bash
cd infra/terraform
cp terraform.tfvars.example terraform.tfvars
# Edit terraform.tfvars: set allowed_ssh_cidrs to ["$(curl -s https://checkip.amazonaws.com)/32"]
# and choose instance_type (t3.micro for classic Free Tier, t3.small / t4g.small if you have credits).

terraform init
terraform plan
terraform apply
```

Note the outputs: `public_ip`, `site_address`, `service_url`, and `ssh_command`.
Wait ~1–2 minutes for `cloud-init` to finish installing Docker and configuring swap (`cloud-init status --wait` on the host).

## 3. Deploy the Stack on the EC2 Host

Copy or clone the repository into `/opt/sentiment-system` on the EC2 host (and copy `sentimentAI-data` alongside it when using cached research documents), then create `/opt/sentiment-system/.env`:

```dotenv
# Reverse proxy (required by compose.deploy.yaml)
SITE_ADDRESS=<site_address from terraform output, e.g. 1-2-3-4.sslip.io or your-name.duckdns.org>
SERVICE_API_KEY=<generate with: openssl rand -hex 32>
UI_BASIC_AUTH_USER=demo
# Generate bcrypt hash with: docker run --rm caddy:2.8-alpine caddy hash-password --plaintext '<password>'
UI_BASIC_AUTH_HASH=<bcrypt-hash>

# Initial smoke-test mode (LLM-agnostic, no Cyfronet key required yet):
APP_ENV=development
LLM_BACKEND=deterministic
EMBEDDING_BACKEND=mock
SENTIMENT_DATA_ROOT=./tests/fixtures

# When ready for real Cyfronet + cached corpus, switch to:
# APP_ENV=research
# SENTIMENT_DATA_ROOT=/opt/sentimentAI-data
# LLM_BACKEND=cyfronet
# CYFRONET_LLM_BASE_URL=https://llmlab.plgrid.pl/api/v1
# CYFRONET_LLM_MODEL=google/gemma-4-31B
# CYFRONET_LLM_API_KEY=<your-cyfronet-key>
# LLM_CONTEXT_WINDOW=8192
# CHUNKING_SCORING_TOKENIZER=/data/tokenizers/<model>/tokenizer.json
# CONTEXT_LLM_TOKENIZER=/data/tokenizers/<model>
# EMBEDDING_BACKEND=local
# EMBEDDING_MODEL=BAAI/bge-small-en-v1.5
```

Start the services from `/opt/sentiment-system`:

```bash
docker compose -f compose.yaml -f infra/deploy/compose.deploy.yaml up --build -d postgres qdrant app caddy
```

## 4. Verify the Protected Endpoint

```bash
# Without API key -> 401
curl -i https://<SITE_ADDRESS>/health

# With API key -> 200 {"status":"ok"}
curl --fail -H "X-API-Key: <SERVICE_API_KEY>" https://<SITE_ADDRESS>/health
```

## 5. Inspect Private Dashboards Locally (Optional, for Screenshots)

Because `app`, `qdrant`, and `grafana` are bound to `127.0.0.1` on the EC2 host, you can inspect them safely over an SSH tunnel without opening extra firewall ports:

```bash
ssh -L 8000:127.0.0.1:8000 -L 6333:127.0.0.1:6333 -L 3000:127.0.0.1:3000 ubuntu@<PUBLIC_IP>
```

Then open `http://localhost:8000/ui/`, `http://localhost:6333/dashboard`, or `http://localhost:3000`.

## 6. Deploying Updates (Git Pull & Optional GitHub Actions CD)

Keep `/opt/sentiment-system` as a Git clone tracking the repository (HTTPS read-only for public repos, or a read-only Deploy Key for private repos). Local `.env` and Docker volumes (`postgres_data`, `qdrant_data`, `caddy_data`, `hf_cache`) are untouched by Git updates.

### Manual one-command update

```bash
ssh ubuntu@<PUBLIC_IP> \
  "cd /opt/sentiment-system && git pull --ff-only && docker compose -f compose.yaml -f infra/deploy/compose.deploy.yaml up --build -d --no-deps --wait app"
```

To switch the host to `main` (or `develop`) after merging a PR:

```bash
ssh ubuntu@<PUBLIC_IP> \
  "cd /opt/sentiment-system && git fetch origin && git checkout -B main origin/main && docker compose -f compose.yaml -f infra/deploy/compose.deploy.yaml up --build -d --no-deps --wait app"
```

### Automated CD from GitHub Actions (Keyless OIDC + AWS SSM)

This repository includes `.github/workflows/deploy.yml`, which automatically deploys on `push` to `main` (and supports manual `workflow_dispatch` runs) **without opening port 22 (`SSH`) to GitHub runner IP ranges**:

1. In `infra/terraform/terraform.tfvars`, set `github_deploy_repo = "<owner>/<repo>"` (and `github_deploy_branches = ["main"]`), then run `terraform apply`.
2. Add two Repository Secrets in GitHub (*Settings → Secrets and variables → Actions*):
   - `AWS_DEPLOY_ROLE_ARN` — from `terraform output -raw github_deploy_role_arn`
   - `EC2_INSTANCE_ID` — from `terraform output -raw instance_id`
   - *(optional)* `AWS_REGION` — defaults to `eu-central-1`
3. Merge to `main` (or trigger **Actions → Deploy to EC2 → Run workflow**). The workflow assumes the scoped OIDC role and executes `git fetch` + `docker compose up --build -d --no-deps --wait app` via AWS Systems Manager (`AWS-RunShellScript`).

> Avoid opening SSH (`22/tcp`) to `0.0.0.0/0` for GitHub runners; the OIDC role only grants `ssm:SendCommand` to this single EC2 instance.

## 7. Teardown

```bash
cd infra/terraform
terraform destroy
```
