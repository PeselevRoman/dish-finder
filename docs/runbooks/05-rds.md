# 05 RDS PostgreSQL

## What
Create the PostgreSQL database the three services share (one schema each).

## Why
RDS is PostgreSQL that AWS runs and backs up for you, in a private subnet only the server can reach. It replaces the Postgres container used locally.

## Steps
1. RDS console → **Subnet groups** → **Create**: name `dish-finder-db-subnets`, description (required, anything short, such as `Private subnets for the database`), VPC `dish-finder-vpc`, zones us-east-1a and 1b, subnets `private-a` and `private-b`.
2. **Databases** → **Create database** → **Standard create** → PostgreSQL, version **16**, template **Free tier** if offered, otherwise **Dev/Test**.
3. Settings: identifier `dish-finder-db`; master username `dishfinder`; set a password (keep it for runbook 04, never in chat). Under **Credentials management** choose **Self managed**: the default managed-secret rotation breaks the `DATABASE_URL` stored in runbook 04. Use a password of letters and digits only, or percent-encode `#`, `?`, `%` and `:` in `DATABASE_URL`.
4. Instance: burstable class, the smallest (`db.t4g.micro`, or `db.t3.micro` if the first is not offered). Storage: General Purpose SSD, 20 GB, turn off storage autoscaling.
5. Connectivity: VPC `dish-finder-vpc`, subnet group `dish-finder-db-subnets`, **Public access: No**, security group `dish-finder-rds-sg`.
6. Additional configuration: initial database name `dishfinder`; backup retention 1 day; turn off Performance Insights and enhanced monitoring (they cost extra).
7. Create. Wait until the status is **Available** (about 10 minutes). Copy the **endpoint** and use it to finish `DATABASE_URL` in runbook 04.
8. The three schemas (`catalog`, `profile`, `recommender`) are created in runbook 07 from `infra/postgres/init.sql`.

## Check
Status Available; "Publicly accessible: No"; the security group is `dish-finder-rds-sg`.

## Cost
Billed per hour while running plus storage; a stopped instance bills only for storage. AWS **starts a stopped instance again after 7 days**, so a long pause needs a repeat stop (runbook 11).

## Undo
Select the database → Actions → Delete (decide about the final snapshot; a snapshot bills for storage until deleted).
