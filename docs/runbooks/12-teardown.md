# 12 Tear-down (delete everything)

## What
Remove every resource so nothing bills any more.

## Why
After the interviews are over, a forgotten ALB or database keeps charging. Delete in this order: AWS refuses to delete something that another resource still uses.

## Steps
1. **GitHub:** disable the CD workflow (Actions → CD → ⋯ → Disable workflow) so a merge does not try to deploy.
2. **Load balancer:** EC2 → Load balancers → delete `dish-finder-alb`. Then Target groups → delete `dish-finder-web`.
3. **DNS:** delete the `dishfinder` record and the ACM validation CNAME from the DNS of `oz-ai.click`.
4. **Certificate:** Certificate Manager → delete the certificate (works once the ALB is gone).
5. **EC2:** terminate `dish-finder`; confirm in Volumes that its disk is gone. Check **Elastic IPs** is empty.
6. **RDS:** delete `dish-finder-db`. Decide about the final snapshot (keep one only if you may want the data; it bills for storage until deleted). Then RDS → Snapshots → delete leftover manual snapshots; RDS → Subnet groups → delete `dish-finder-db-subnets`.
7. **CloudWatch:** delete the log group `dish-finder`.
8. **SSM:** delete the `/dish-finder/*` parameters.
9. **IAM:** delete roles `dish-finder-ec2-role` (and its instance profile) and `dish-finder-github-deploy`; delete the GitHub OIDC identity provider if nothing else uses it.
10. **VPC:** delete the security groups `dish-finder-rds-sg`, `dish-finder-app-sg`, `dish-finder-alb-sg` (in that order), the route table `public-rt`, detach and delete the internet gateway, delete the four subnets, delete the VPC.
11. **Budget:** keep `dish-finder-monthly` for another month as a safety net, then delete it.

## Check
Billing → Cost Explorer (give it a day) shows no new charges for EC2, RDS, Elastic Load Balancing or CloudWatch. EC2, RDS, VPC and Load balancer consoles list nothing named `dish-finder`.

## Cost
Free.

## Undo
There is no undo for deleted data. The runbooks recreate the infrastructure; the catalog data comes from your local database (runbook 07).
