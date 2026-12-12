# 03 IAM roles

## What
Two roles: one the EC2 server uses, and one GitHub Actions uses to trigger a deploy.

## Why
Roles let AWS services act without storing passwords or access keys on the server or in GitHub. Each role gets only what it needs (least privilege). Replace `ACCOUNT_ID` below with your 12-digit account number (top right menu in the console).

## Steps
### A. EC2 instance role `dish-finder-ec2-role`
1. IAM → **Roles** → **Create role** → AWS service → **EC2**.
2. Attach the managed policy **AmazonSSMManagedInstanceCore** (lets Session Manager and Run Command work).
3. Name `dish-finder-ec2-role`, create it. Then open it → **Add permissions** → **Create inline policy** → JSON, name `dish-finder-app`:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "ReadAppParameters",
      "Effect": "Allow",
      "Action": ["ssm:GetParameter", "ssm:GetParameters", "ssm:GetParametersByPath"],
      "Resource": "arn:aws:ssm:us-east-1:ACCOUNT_ID:parameter/dish-finder/*"
    },
    {
      "Sid": "WriteLogs",
      "Effect": "Allow",
      "Action": ["logs:CreateLogStream", "logs:PutLogEvents"],
      "Resource": "arn:aws:logs:us-east-1:ACCOUNT_ID:log-group:dish-finder:*"
    },
    {
      "Sid": "CallBedrockModels",
      "Effect": "Allow",
      "Action": "bedrock:InvokeModel",
      "Resource": [
        "arn:aws:bedrock:us-east-1::foundation-model/amazon.titan-embed-text-v2:0",
        "arn:aws:bedrock:us-east-1:ACCOUNT_ID:inference-profile/us.anthropic.claude-haiku-4-5-20251001-v1:0",
        "arn:aws:bedrock:*::foundation-model/anthropic.claude-haiku-4-5-20251001-v1:0"
      ]
    }
  ]
}
```
   If you use a different Haiku model id in `BEDROCK_LLM_MODEL_ID`, use that id in the last two resources.
   Secrets stored with the default AWS key (`aws/ssm`) need no extra KMS permission.

### B. GitHub deploy role `dish-finder-github-deploy`
1. IAM → **Identity providers** → **Add provider** → OpenID Connect. Provider URL `https://token.actions.githubusercontent.com`, audience `sts.amazonaws.com`. (Skip if it already exists.)
2. IAM → **Roles** → **Create role** → **Web identity** → that provider, audience `sts.amazonaws.com`. Create it as `dish-finder-github-deploy`, no permissions yet.
3. Open the role → **Trust relationships** → **Edit** and use:

```json
{
  "Version": "2012-10-17",
  "Statement": [{
    "Effect": "Allow",
    "Principal": {"Federated": "arn:aws:iam::ACCOUNT_ID:oidc-provider/token.actions.githubusercontent.com"},
    "Action": "sts:AssumeRoleWithWebIdentity",
    "Condition": {
      "StringEquals": {
        "token.actions.githubusercontent.com:aud": "sts.amazonaws.com",
        "token.actions.githubusercontent.com:sub": "repo:PeselevRoman@97097372/dish-finder@1475139256:environment:production"
      }
    }
  }]
}
```
   The `sub` ties the role to this repository's `production` environment (runbook 09 limits that environment to the `main` branch).
   GitHub now puts the numeric owner id (`97097372`) and repository id (`1475139256`) in the `sub`, so the plain `repo:PeselevRoman/dish-finder:…` form is rejected with `Not authorized to perform sts:AssumeRoleWithWebIdentity`. The ids are stable (they survive a rename). If the error appears anyway, read the real `sub` in CloudTrail → Event history → event name `AssumeRoleWithWebIdentity` → `userIdentity.userName`, and copy it into the policy.
4. Add an inline policy: the role's **Permissions** tab → **Add permissions** → **Create inline policy** → switch **Visual** to **JSON**, paste the JSON below, replace `ACCOUNT_ID`, and for `INSTANCE_ID` use the dummy `i-00000000000000000` for now (the editor wants a well-formed ID; the server does not exist yet). **Next** → name `dish-finder-deploy` → **Create policy**. After runbook 06, open the policy again → **Edit** and put the real instance ID in place of the dummy; until then a deploy from GitHub cannot reach the server.

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": "ssm:SendCommand",
      "Resource": [
        "arn:aws:ec2:us-east-1:ACCOUNT_ID:instance/INSTANCE_ID",
        "arn:aws:ssm:us-east-1::document/AWS-RunShellScript"
      ]
    },
    {
      "Effect": "Allow",
      "Action": ["ssm:GetCommandInvocation", "ssm:ListCommandInvocations"],
      "Resource": "*"
    }
  ]
}
```

## Check
In IAM → Roles both roles exist. Policy simulator or the later steps prove them: runbook 06 (the instance shows up in Session Manager) and runbook 09 (the deploy runs).

## Cost
Free.

## Undo
Delete both roles and the identity provider (if nothing else uses it).
