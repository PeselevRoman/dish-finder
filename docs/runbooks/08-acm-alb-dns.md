# 08 HTTPS: certificate, load balancer, DNS

## What
Get a free certificate for `dishfinder.oz-ai.click`, put an Application Load Balancer in front of the server, and point the host name at it.

## Why
Browsers need HTTPS. The ALB holds the certificate (ACM certificates cannot be installed on your own server), forwards traffic to the web container on port 3000, and redirects plain HTTP to HTTPS. ACM must verify you own the domain, which it does through a DNS record you add.

## Steps
### A. Certificate
1. **Certificate Manager** (us-east-1; the ALB must be in the same region) → **Request** → public certificate → domain `dishfinder.oz-ai.click` → **DNS validation** → Request.
2. Open the certificate: it shows a **CNAME name** and **CNAME value**. Add that record in the DNS of `oz-ai.click`:
   - **If the domain's DNS is in Route 53:** press **Create records in Route 53** on the certificate page.
   - **If the DNS is at the registrar (or another provider):** open its DNS panel and add a CNAME record with that name and value. Many panels append the domain automatically: if the name already ends with `oz-ai.click.` do not add it twice, and drop the trailing dot if the panel rejects it.
3. Wait until the status is **Issued** (usually a few minutes, up to an hour).

### B. Target group and load balancer
1. EC2 → **Target groups** → Create: type **Instances**, name `dish-finder-web`, HTTP **3000**, VPC `dish-finder-vpc`; health check path `/healthz`. Next → register the `dish-finder` instance on port 3000 → Create.
2. EC2 → **Load balancers** → Create **Application Load Balancer**: name `dish-finder-alb`, internet-facing, IPv4; VPC `dish-finder-vpc`, mappings `us-east-1a` → `public-a` and `us-east-1b` → `public-b`; security group `dish-finder-alb-sg` (remove the default one).
3. Listeners: **HTTPS 443** → forward to `dish-finder-web`, certificate = your ACM certificate. Then add **HTTP 80** → action **Redirect** to HTTPS 443.
4. Wait until the state is **Active**, then open the target group: the instance should become **healthy** (it can take a minute). If it stays unhealthy, check that `dish-finder-app-sg` allows 3000 from `dish-finder-alb-sg` and that `curl localhost:3000/healthz` works on the server.

### C. The host name
- **Route 53:** in the hosted zone create an **A record** `dishfinder` → Alias → Application Load Balancer → us-east-1 → `dish-finder-alb`.
- **Registrar DNS:** add a **CNAME** record `dishfinder` → the ALB's DNS name (shown on the load balancer page, like `dish-finder-alb-123.us-east-1.elb.amazonaws.com`).

## Check
- `curl -I https://dishfinder.oz-ai.click/healthz` returns `200` (DNS can take a few minutes to spread).
- `curl -I http://dishfinder.oz-ai.click/` returns `301` to `https://`.
- Open https://dishfinder.oz-ai.click in a browser: the padlock is closed and the app loads; `/api/catalog/health` returns OK.

## Cost
The ALB bills per hour while it exists, plus a small usage charge. ACM public certificates are free. Route 53 (if used) bills a small monthly fee per hosted zone. Write the ALB price in `00-overview.md`.

## Undo
Delete the load balancer, the target group, the DNS records, and finally the certificate (it cannot be deleted while the ALB uses it).
