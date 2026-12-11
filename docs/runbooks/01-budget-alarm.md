# 01 Budget alarm (optional)

The lecturer said a budget is not required, so you can skip this runbook and start at 02. It is still the only thing that warns you before a forgotten resource turns into a bill, and it is free, so it is worth five minutes.

## What
Create a monthly AWS Budget that emails you when spending reaches 50% and 100% of your ceiling, and when the forecast says you will pass it.

## Why
AWS bills by the hour for things you forget about. The ALB and RDS cost money even when nobody uses the site. An alert is the only thing that tells you before the bill does. Do this before you create anything else.

## Steps
1. Sign in to the AWS console as the account owner (or an admin user). Top right, check the region says **N. Virginia (us-east-1)**.
2. Open **Billing and Cost Management** → **Budgets** → **Create budget**.
3. Choose **Customize (advanced)** → **Cost budget**. Name: `dish-finder-monthly`. Period: Monthly. Recurring. Budgeted amount: your ceiling from `00-overview.md`.
4. Add three alerts: Actual cost at 50%, Actual cost at 100%, Forecasted cost at 100%. Add your email to each.
5. Create the budget.
6. Optional but useful: Billing → **Billing preferences** → turn on **Receive Billing Alerts** and PDF invoice by email.

## Check
The budget is listed with status "OK" and your three alerts. Confirm the subscription email if AWS sends one.

## Cost
Free (the first two budgets are free).

## Undo
Budgets → select it → Delete.
