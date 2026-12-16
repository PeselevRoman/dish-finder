# 04 SSM parameters (secrets and settings)

## What
Store the app's settings in Systems Manager Parameter Store, under the path `/dish-finder/`.

## Why
Secrets must never be in the repository or in a file on the server. `deploy.sh` reads every parameter under `/dish-finder/` and passes it to the containers as an environment variable named after the last part of the path. To change one of these settings later you change the parameter, then deploy. Only settings that `infra/docker-compose.yml` lists reach the containers: the ones in the table below, plus the optional overrides `AGENT_TIMEOUT_SECONDS`, `EMBED_TIMEOUT_SECONDS` and `INDEX_RETRY_BACKOFF_SECONDS`. A parameter the compose file does not list is ignored. A parameter name must be UPPER_CASE with underscores (like the environment variable); `deploy.sh` stops and names it otherwise.

## Steps
Systems Manager → **Parameter Store** → **Create parameter**, one per row, type **SecureString** (default KMS key):

| Name | Value |
|---|---|
| `/dish-finder/DATABASE_URL` | `postgresql://<user>:<password>@<RDS endpoint>:5432/dishfinder?sslmode=require` (build it after runbook 05; **keep `?sslmode=require`**: RDS PostgreSQL 15 and later refuses unencrypted connections; a password with `#`, `?`, `%` or `:` must be percent-encoded or chosen from letters and digits) |
| `/dish-finder/AWS_REGION` | `us-east-1` |
| `/dish-finder/BEDROCK_LLM_MODEL_ID` | the model or inference profile id from the Bedrock console (the one in your local `.env`); empty turns the agent off |
| `/dish-finder/LANGFUSE_PUBLIC_KEY` | optional |
| `/dish-finder/LANGFUSE_SECRET_KEY` | optional |
| `/dish-finder/LANGFUSE_HOST` | optional |

A parameter cannot be empty, so skip optional ones you do not use. Do not paste values into chat or the repo.

Type or paste each value exactly as it is: **no quotes** and no spaces or line breaks before or after it. A value saved as `"https://cloud.langfuse.com"` reaches the container with the quotes, and the Langfuse exporter then fails with `No connection adapters were found` (seen on the live site, 2026-12-12). `deploy.sh` may reject or strip a value that starts with a quote. A `DATABASE_URL` with trailing spaces fails with `invalid sslmode value`.

## Check
Parameter Store lists each name. After runbook 06, from the instance: `aws ssm get-parameters-by-path --path /dish-finder/ --query 'Parameters[].Name'` lists them (without `--with-decryption` you see names only).

## Cost
Standard parameters are free.

## Undo
Select the parameters → Delete.
