# 07 First deploy and the catalog data

## What
Create the schemas in RDS, copy the catalog (dishes, tags, vectors, photos) from your local database into RDS, then run the first deploy by hand and check it from the server.

## Why
The seed (Bedrock enrichment, Titan embeddings, Unsplash photos) is slow and costs money, and rerunning it could produce different data. Copying the local `catalog` schema gives the deployed site exactly what you tested. The vectors are already Titan V2, so nothing is re-embedded. The `catalog` dump includes its `alembic_version` table, so the deploy's migration step sees nothing to do for it; `profile` and `recommender` start empty and are migrated by the deploy.

## Steps
### A. Schemas in RDS (on the server)
1. Session Manager shell on the instance, `sudo -i`.
2. Install the PostgreSQL client: `dnf install -y postgresql16` (if the package is not found, `dnf search postgresql` and pick the client package).
3. Load your connection string without printing it: `export DATABASE_URL=$(aws ssm get-parameter --name /dish-finder/DATABASE_URL --with-decryption --query Parameter.Value --output text --region us-east-1)`
4. `psql "$DATABASE_URL" -f /opt/dish-finder/infra/postgres/init.sql` — it prints `CREATE SCHEMA` three times (or notices that they exist).

### B. Copy the catalog (from your machine)
1. Install the **Session Manager plugin** for the AWS CLI on your machine (AWS docs: "Install the Session Manager plugin"; ask Claude before it installs anything for you). Your AWS CLI needs credentials of a user allowed to use Session Manager on this instance.
2. Dump the local catalog (the password is the one in your local `.env`; type it when asked, do not paste it anywhere):
   `pg_dump -Fc --schema=catalog --no-owner --no-privileges -h localhost -U dishfinder dishfinder -f catalog.dump`
3. Open a tunnel to RDS through the instance (leave it running in one terminal):
   ```
   aws ssm start-session --region us-east-1 --target i-XXXX \
     --document-name AWS-StartPortForwardingSessionToRemoteHost \
     --parameters '{"host":["<RDS endpoint>"],"portNumber":["5432"],"localPortNumber":["5433"]}'
   ```
4. In a second terminal restore through the tunnel (RDS requires TLS; `--clean --if-exists` replaces the empty `catalog` schema from step A):
   `PGSSLMODE=require pg_restore --clean --if-exists --no-owner -h localhost -p 5433 -U dishfinder -d dishfinder catalog.dump`
   Use the RDS master password. A few "does not exist, skipping" notices are normal.
5. Close the tunnel (Ctrl+C) and delete `catalog.dump` from your machine.

### C. First deploy (on the server)
1. `bash /opt/dish-finder/infra/deploy/deploy.sh` — the first run builds the images (several minutes) and runs the migrations. It ends with `deploy ok`. If it fails, read the last lines: a failed migration or health check names the step.
2. Check the stack: `curl -s localhost:3000/healthz`, `curl -s localhost:3000/api/catalog/health`.
3. Check the data (the catalog container answers on its own port, 8000, inside the Docker network):
   ```
   docker exec $(docker ps -q --filter name=catalog) \
     python -c "import urllib.request,json;d=json.load(urllib.request.urlopen('http://localhost:8000/snapshot'));print(len(d['dishes']),d['embedding_model'],d['dimensions'])"
   ```

## Check
Step C.3 prints `1000 amazon.titan-embed-text-v2:0 1024`. `docker ps` shows four containers running (web, catalog, profile, recommender). In CloudWatch → Log groups → `dish-finder` you see log streams for each service.

## Cost
No new resource. Bedrock is not called by the deploy.

## Undo
Drop the schemas in RDS (`DROP SCHEMA catalog CASCADE;` etc.) to start over, or delete the database (runbook 05).
