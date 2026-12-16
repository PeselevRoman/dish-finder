# 09 GitHub CD (a merge to main deploys)

## What
Tell GitHub which AWS role and which server to use, and run the deploy workflow once by hand, then by merging.

## Why
`.github/workflows/cd.yml` logs in to AWS with the role from runbook 03 (no stored keys: GitHub proves who it is with a short-lived token), then asks Systems Manager to run `deploy.sh` on the server. The `production` environment limits which branch may deploy.

## Steps
1. GitHub → the repository → **Settings** → **Environments** → **New environment** `production`. Under **Deployment branches and tags** choose **Selected branches** → add `main`.
2. In that environment add three **secrets** (not variables):
   - `AWS_DEPLOY_ROLE_ARN` = the ARN of `dish-finder-github-deploy` (IAM → Roles → copy ARN).
   - `AWS_REGION` = `us-east-1`
   - `EC2_INSTANCE_ID` = `i-…` from runbook 06.
3. Check the `dish-finder-deploy` policy has the real instance id (runbook 03, B4).
4. Actions → workflow **CD** → **Run workflow** (branch `main`). The log of the step "Run deploy script on EC2 via SSM" shows the deploy output and ends with `Deploy status: Success`. If it says `AccessDenied`, the role trust (`sub` = `repo:PeselevRoman@97097372/dish-finder@1475139256:environment:production`, with the owner and repository ids; see runbook 03) or policy is wrong. If the run waits forever on "Waiting for approval", the environment has a required reviewer: approve it or remove the rule. Many repeated `Assuming role with OIDC` lines mean the role trust refuses GitHub's token: cancel the run and read the real `sub` in CloudTrail (runbook 03, step 3). The run is slow only in that case.
5. Merge a harmless change to `main` and watch CD start by itself.

## Check
The workflow is green and `https://dishfinder.oz-ai.click/api/recommender/health` still answers after the deploy. Known limit: a failed health check after start leaves the new containers running (no automatic rollback); a failed build or migration leaves the old containers running.

## Cost
Free (GitHub Actions minutes for a public repository, SSM Run Command, OIDC).

## Undo
Delete the three secrets and the environment; remove the `ssm:SendCommand` policy from the role.
