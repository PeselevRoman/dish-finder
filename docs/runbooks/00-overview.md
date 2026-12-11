# Deploying Dish Finder to AWS: overview

You do every AWS and GitHub step yourself. Each runbook says what you are doing and why, the exact steps, how to check it worked, what it costs and how to undo it. Ask Claude to do a step instead whenever you like. Never paste a secret into chat.

Design: `docs/superpowers/specs/2026-12-10-m7-deploy-design.md`. Region: **us-east-1** (the Haiku model is a US inference profile). Host name: **dishfinder.oz-ai.click**.

```
Browser --HTTPS--> ALB (ACM certificate) --HTTP 3000--> EC2 (Docker Compose: web, catalog, profile, recommender)
                                                          |
                                                          v  port 5432
                                                  RDS PostgreSQL (private subnet)
GitHub Actions --SSM Run Command--> deploy.sh on EC2
```

## Order

| # | Runbook | You create |
|---|---|---|
| 01 | Budget alarm (optional) | A monthly budget with email alerts. Not required by the course; a free safety net |
| 02 | Network | VPC, subnets, security groups |
| 03 | IAM roles | EC2 role, GitHub deploy role |
| 04 | SSM parameters | The secrets and settings the app reads |
| 05 | RDS | The PostgreSQL database |
| 06 | EC2 | The server |
| 07 | First deploy and data | The first run, and the catalog data restore |
| 08 | ACM, ALB, DNS | HTTPS and the host name |
| 09 | GitHub CD | Merge to `main` deploys |
| 10 | Smoke test | Proof the live site works |
| 11 | Park and wake | How to stop paying between demos |
| 12 | Tear-down | How to delete everything |

## What it costs

Prices change. Fill the right-hand column from the AWS pricing calculator (calculator.aws) before you create each resource, and write the date. Nothing here is a quote.

| Resource | Bills while | Price you checked (date) |
|---|---|---|
| ALB | it exists, even when idle | |
| EC2 `t3.small` | running (a stopped instance bills only for its disk) | |
| EBS disk (20 GB) | it exists | |
| RDS `db.t4g.micro` | running; a stopped one bills only for storage | |
| RDS storage (20 GB) | it exists | |
| Public IPv4 addresses (the instance, the ALB) | they exist | |
| Route 53 hosted zone (only if you use it) | it exists | |
| CloudWatch Logs | data stored (7-day retention keeps it tiny) | |
| Bedrock | each call (about $0.003 per agent call, about $0.0015 per free-text parse) | |

My monthly ceiling: ______ (only needed if you create the optional budget in runbook 01).

## Words you will meet

- **VPC**: your private network inside AWS.
- **Subnet**: a slice of the VPC in one availability zone (a data centre). Public subnets have a route to the internet; private ones do not.
- **Security group**: a firewall attached to a resource, listing who may connect on which port.
- **IAM role**: a set of permissions a service (EC2, GitHub Actions) can use without a password.
- **SSM**: Systems Manager. Parameter Store keeps secrets; Session Manager gives a shell without SSH; Run Command runs a script on the server.
- **ALB**: Application Load Balancer, the public front door; it holds the HTTPS certificate.
- **ACM**: Certificate Manager, issues the free HTTPS certificate.
- **RDS**: AWS-managed PostgreSQL.
