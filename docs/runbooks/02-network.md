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
6. **Security groups** (VPC console → **Security groups** → **Create security group**). Create three, in this order, because each one points at the one before. (AWS does not allow names that start with `sg-`: it uses that prefix for the IDs it generates, so the names end in `-sg`.) In every form, open the **VPC** dropdown and choose `dish-finder-vpc`: it starts on your account's *default* VPC, and a group made there cannot be used by your instance or database.
   - `dish-finder-alb-sg` (description `Load balancer`): inbound rules **HTTP** and **HTTPS**, source **Anywhere-IPv4** (`0.0.0.0/0`).
   - `dish-finder-app-sg` (description `Web server`): inbound **Custom TCP**, port `3000`, source **Custom** → start typing `dish-finder-alb-sg` and pick the group (not an IP address). No SSH.
   - `dish-finder-rds-sg` (description `Database`): inbound **PostgreSQL** (5432), source **Custom** → pick `dish-finder-app-sg`.
   Leave outbound rules at the default (all). A group as the source means "anything wearing that label may connect", so the rule keeps working when addresses change.

## Check
Go through all five:

1. **Security groups** (VPC console → Security groups, open each → Inbound rules). Exactly these, and no other line:

   | Group | Inbound rules |
   |---|---|
   | `dish-finder-alb-sg` | HTTP 80 from `0.0.0.0/0`; HTTPS 443 from `0.0.0.0/0` |
   | `dish-finder-app-sg` | Custom TCP 3000 from `dish-finder-alb-sg` (no SSH) |
   | `dish-finder-rds-sg` | PostgreSQL 5432 from `dish-finder-app-sg` |

   A source that is another group appears as its `sg-…` ID, not its name; compare the ID with the group list.
2. **VPC:** the VPC ID of all three groups is the ID of `dish-finder-vpc`, not the default VPC (turn on the VPC ID column with the gear icon).
3. **Outbound:** each group has one rule, All traffic to `0.0.0.0/0` (the default).
4. **Resource map:** VPC console → Your VPCs → `dish-finder-vpc` → **Resource map** tab shows 4 subnets (two in each of two zones), 2 route tables (`public-rt` linked to `public-a` and `public-b`; the default one linked to the two private subnets) and one gateway, `dish-finder-igw`, connected only to `public-rt`. `public-rt` has two routes: `10.0.0.0/16 → local` and `0.0.0.0/0 → igw-…`.
5. **Public IP:** VPC → Subnets → `public-a` and `public-b` → Details: **Auto-assign public IPv4 address** is **Yes**; for the two private subnets it is **No**.

## Cost
VPC, subnets, route tables, security groups and the internet gateway are free.

## Undo
Delete in reverse: security groups, route table, detach and delete the internet gateway, subnets, VPC (see `12-teardown.md`).
