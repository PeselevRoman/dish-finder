# 07 First deploy and the catalog data

## What
Create the schemas in RDS, copy the catalog (dishes, tags, vectors, photos) from your local database into RDS, then run the first deploy by hand and check it from the server.

## Why
The seed (Bedrock enrichment, Titan embeddings, Unsplash photos) is slow and costs money, and rerunning it could produce different data. Copying the local `catalog` schema gives the deployed site exactly what you tested. The vectors are already Titan V2, so nothing is re-embedded. The `catalog` dump includes its `alembic_version` table, so the deploy's migration step sees nothing to do for it; `profile` and `recommender` start empty and are migrated by the deploy.

## Steps
### A. Schemas in RDS (on the server)
1. Session Manager shell on the instance, `sudo -i`.
2. Install the PostgreSQL client: `apt-get install -y postgresql-client` (it includes `psql`, `pg_dump` and `pg_restore`).
3. Load your connection string without printing it: `export DATABASE_URL=$(aws ssm get-parameter --name /dish-finder/DATABASE_URL --with-decryption --query Parameter.Value --output text --region us-east-1)`
4. `psql "$DATABASE_URL" -f /opt/dish-finder/infra/postgres/init.sql` — it prints `CREATE SCHEMA` three times (or notices that they exist).

### B. Copy the catalog (through a short-lived S3 bucket)
RDS is in a private subnet, so your machine cannot reach it directly. Instead of a tunnel (which needs the AWS CLI, the Session Manager plugin and access keys on your machine), the dump travels through a private S3 bucket and the server restores it from inside the VPC.
1. On your machine, dump the local catalog. If `pg_dump` asks for a password you do not have, dump from inside the running Postgres container, which trusts local connections: `docker exec <container> pg_dump -Fc --schema=catalog --no-owner --no-privileges -U dishfinder dishfinder > catalog.dump` (no `-t`/`-i`; a terminal would corrupt the binary output). Otherwise: `pg_dump -Fc --schema=catalog --no-owner --no-privileges -h localhost -U dishfinder dishfinder -f catalog.dump`. Check the file is not empty (`ls -l catalog.dump`).
2. **S3** console (us-east-1) → **Create bucket**: a unique name such as `dish-finder-dump-<your random digits>`, keep **Block all public access** on. Open the bucket → **Upload** → add `catalog.dump`.
3. **IAM** → Roles → `dish-finder-ec2-role` → Add permissions → **Create inline policy** → JSON (put your bucket name in place of `BUCKET`), name it `dish-finder-dump-read`:
   ```
   {"Version":"2012-10-17","Statement":[{"Effect":"Allow","Action":"s3:GetObject","Resource":"arn:aws:s3:::BUCKET/catalog.dump"}]}
   ```
4. On the server (root shell, with `DATABASE_URL` loaded as in part A):
   ```
   aws s3 cp s3://BUCKET/catalog.dump /root/catalog.dump --region us-east-1
   pg_restore --clean --if-exists --no-owner -d "$DATABASE_URL" /root/catalog.dump
   ```
   `--clean --if-exists` replaces the empty `catalog` schema from part A. A few "does not exist, skipping" notices are normal; real errors say `error:`.
5. Clean up: `rm /root/catalog.dump` on the server and `catalog.dump` on your machine; in S3 delete the object and then the bucket; in IAM delete the `dish-finder-dump-read` inline policy.

### C. First deploy (on the server)
The M7 code must be on `main` before this step: `deploy.sh` resets the server to `origin/main`, and until that merge `main` still has the M0 placeholder script, which fails with `ParameterNotFound`.

1. `bash /opt/dish-finder/infra/deploy/deploy.sh` — the first run builds the images (several minutes) and runs the migrations. It ends with `deploy ok`. If it fails, read the last lines: a failed migration or health check names the step. A failed health check after start leaves the new containers running (there is no automatic rollback); a failed build or migration leaves the old containers running.
2. Check the stack: `curl -s localhost:3000/healthz`, `curl -s localhost:3000/api/catalog/health`.
3. Check the data (the catalog container answers on its own port, 8000, inside the Docker network):
   ```
   docker exec $(docker ps -q --filter name=catalog) \
     python -c "import urllib.request,json;d=json.load(urllib.request.urlopen('http://localhost:8000/snapshot'));print(len(d['dishes']),d['embedding_model'],d['dimensions'])"
   ```

## Check
Step C.3 prints `1000 amazon.titan-embed-text-v2:0 1024`. `docker ps` shows four containers running (web, catalog, profile, recommender). In CloudWatch → Log groups → `dish-finder` you see log streams for each service. On the server use `docker ps` and `docker logs <name>`: `docker compose ps` and `docker compose logs` need `DATABASE_URL` and `AWS_REGION` exported first, because the compose file requires them.

## Cost
No new resource. Bedrock is not called by the deploy.

## First-run errors (seen 2026-12-12)
- `invalid sslmode value "require   "`: trailing spaces in `DATABASE_URL`. Re-save the parameter with no spaces (runbook 04).
- `password authentication failed`: the password in `DATABASE_URL` does not match RDS, or has `#`, `?`, `%` or `:` that is not percent-encoded (runbook 05).
- `database "dishfinder" does not exist`: the database was not created. Connect to the `postgres` database and run `CREATE DATABASE dishfinder;` (runbook 05).
- The app answers 503 `UNAVAILABLE` for a bad `DATABASE_URL`, not a password error: database errors are treated as an outage. Check the URL first when you see 503.

## Undo
Drop the schemas in RDS (`DROP SCHEMA catalog CASCADE;` etc.) to start over, or delete the database (runbook 05).
