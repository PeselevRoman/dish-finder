# 02 Network (VPC, subnets, security groups)

## What
Create one VPC with two public subnets (for the load balancer and the server) and two private subnets (for the database), and three security groups.

## Why
- The database must not be reachable from the internet, so it lives in private subnets.
- An ALB must span two availability zones, and an RDS subnet group needs two zones too, so we create two of each.
- Security groups chain together: internet → load balancer → server → database. Each only accepts traffic from the one before it.
- No NAT gateway: it costs about as much as the ALB. The server sits in a public subnet with a public IP so it can reach Bedrock, GitHub and Unsplash.

## Steps
1. VPC console (region us-east-1) → **Create VPC** → **VPC only**. Name `dish-finder-vpc`, IPv4 CIDR `10.0.0.0/16`.
2. **Subnets** → create four in `dish-finder-vpc`:

   | Name | Zone | CIDR |
   |---|---|---|
   | `public-a` | us-east-1a | `10.0.1.0/24` |
   | `public-b` | us-east-1b | `10.0.2.0/24` |
   | `private-a` | us-east-1a | `10.0.11.0/24` |
   | `private-b` | us-east-1b | `10.0.12.0/24` |
3. For `public-a` and `public-b`: Actions → **Edit subnet settings** → enable **auto-assign public IPv4 address**.
4. **Internet gateways** → create `dish-finder-igw` → attach it to `dish-finder-vpc`.
5. **Route table** (VPC console → left menu **Route tables**). A route is a line inside a route table, so create the table first:
   1. **Create route table** → name `public-rt`, VPC `dish-finder-vpc` → Create.
   2. Click the new table's ID (`rtb-…`) → tab **Routes** → **Edit routes** → **Add route**: destination `0.0.0.0/0`, target **Internet Gateway** → `dish-finder-igw` → **Save changes**. (If the gateway is not in the list, step 4 is unfinished: it must exist and show **Attached** to `dish-finder-vpc`.)
   3. Same table → tab **Subnet associations** → **Edit subnet associations** → tick `public-a` and `public-b` only → **Save associations**.
   Leave the private subnets and the VPC's default (main) table alone: that table has no internet route, which is what keeps RDS private.
6. **Security groups** → create three in the VPC:
   - `sg-alb`: inbound HTTP 80 and HTTPS 443 from `0.0.0.0/0`.
   - `sg-app`: inbound custom TCP **3000** from source `sg-alb` (choose the group, not an IP). No SSH (we use Session Manager).
   - `sg-rds`: inbound PostgreSQL **5432** from source `sg-app`.
   Leave outbound at the default (all).

## Check
Four subnets show the right zone and CIDR; `public-rt` has two routes (`10.0.0.0/16 → local` and `0.0.0.0/0 → igw-…`) and two subnet associations; `sg-rds` lists only `sg-app` as a source.

## Cost
VPC, subnets, route tables, security groups and the internet gateway are free.

## Undo
Delete in reverse: security groups, route table, detach and delete the internet gateway, subnets, VPC (see `12-teardown.md`).
