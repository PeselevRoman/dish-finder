# 11 Park and wake

## What
Switch the site off cheaply between demos and bring it back, and (for a long break) remove the load balancer too.

## Why
Most resources bill every hour they exist. The server and the database can be stopped (you then pay only for their disks and storage); the load balancer cannot be stopped, only deleted. Parking keeps a two-month project cheap.

## Steps
### Park (after a demo)
1. EC2 → select `dish-finder` → Instance state → **Stop instance**.
2. RDS → select `dish-finder-db` → Actions → **Stop temporarily**.
3. What still bills: the ALB, both disks/storage, the public IPv4 address of the ALB. Look at `00-overview.md` for your numbers.
4. **AWS restarts a stopped RDS database after 7 days.** Put a reminder in your calendar for day 6, and stop it again. If you miss it, the RDS console status ("Available") tells you; the budget alert (runbook 01, optional) does too if you set it up.

### Wake (before a demo, allow 10 minutes)
1. RDS → Start; wait for status **Available** (several minutes).
2. EC2 → Start. The containers start by themselves (`restart: unless-stopped`); the public IP changes, which does not matter because the ALB finds the instance by its id.
3. EC2 → Target groups → `dish-finder-web` → wait until the instance is **healthy**.
4. Run the smoke test with `--wait 300` (runbook 10).
5. A merge to `main` while the site was parked makes its CD run fail (the server was stopped). Rerun CD after the wake: Actions → CD → Run workflow.

### Long break (weeks): delete the load balancer
1. Write down these settings (they are what you need to recreate it): name `dish-finder-alb`; internet-facing; subnets `public-a`, `public-b`; security group `dish-finder-alb-sg`; listener 443 → target group `dish-finder-web` with the ACM certificate for `dishfinder.oz-ai.click`; listener 80 → redirect to 443; DNS record `dishfinder` → the ALB.
2. Delete the load balancer (EC2 → Load balancers → Actions → Delete). Keep the target group and the certificate (both are free). Delete the DNS record, or leave it (it will just not resolve).
3. To bring it back, repeat runbook 08 part B (step 2 onwards) and C, using the saved settings, then wake the server and database.
4. Stop RDS and EC2 as usual. For a break of more than a few weeks consider runbook 12 and rebuilding later: the runbooks make that a repeatable afternoon.

### Optional: limit who can reach the site between demos
EC2 → Security groups → `dish-finder-alb-sg` → Edit inbound rules: change the source of ports 80 and 443 from `0.0.0.0/0` to **My IP**. Anyone else gets a timeout. To open it again, set the source back to `0.0.0.0/0`. This protects the Bedrock budget when the site is up but you are not demoing.

## Check
After parking: EC2 shows `stopped`, RDS shows `stopped`. After waking: the smoke test passes.

## Cost
Parked: disks, RDS storage, the ALB and its public address still bill. After deleting the ALB: disks and storage only.

## Undo
Wake up (above).
