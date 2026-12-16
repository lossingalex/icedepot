# Design

## Context

The parts of `docs/SPEC.md` this change touches, as they stand today:

- **Section 9:** one CloudFormation stack creates the bucket, its rules, the restore notification, a Budget, and two roles, `IceDepotUser` and `IceDepotAdmin`. The roles are "assumable by identities in the same account". Deploying needs administrator rights once. The template lives at `aws/icedepot-setup.yaml`, and the app can deploy it (`icedepot setup aws`) or the user can deploy it in the console.
- **Section 10.1:**
  - v0.1 sign-in is "use my AWS session": the boto3 credential chain after `aws login`, `aws sso login` or environment variables.
  - Identity Center sign-in built into the app comes in v0.4. Long-term access keys never.
  - After sign-in the app assumes `IceDepotUser`, and `IceDepotAdmin` only for delete and setup.
  - The root user cannot assume roles, so a root session gets a banner.
- **Section 3:** the primary user is "technically comfortable, with an AWS account".

What is missing is a path for someone who has only a root login and no AWS CLI. Today such a person would have to create an IAM user by hand, or use root every day, which is unsafe and leaves the roles unused.

Facts checked in the installed botocore (1.45.1):

- botocore has a `signin` service client with `CreateOAuth2Token`, and a `LoginProvider` that reads an `aws login` session from the token cache named by `login_session` in the profile.
- It refreshes that session with a DPoP-signed `CreateOAuth2Token` call, which needs the CRT extra.

So refreshing a browser sign-in is already supported by boto3. The first step, which opens AWS's sign-in page and receives the code, lives in the AWS CLI.

## Goals / Non-Goals

**Goals:**
- A non-technical person goes from a fresh AWS account to a working IceDepot:
  - root is used once, to approve the stack;
  - no IAM user is created by hand;
  - no access key is shown, copied or stored;
  - the everyday sign-in happens on AWS's own page in the browser.
- Say where the template lives and how it reaches people, both while the repository is private and after.
- Keep everything in sections 9 and 10 that already fits.

**Non-Goals:**
- Writing the template, the sign-in code or the health check. That is batch 2.
- Identity Center inside the app. It stays in v0.4: the stack cannot create Identity Center users, so it cannot be the zero-manual-step path.
- Publishing the template publicly now. That happens on the day the repository goes public.

## Decisions

**1. The stack creates the everyday sign-in identity: one IAM user with a console password.**
- **User name:** a `UserName` parameter, default `icedepot`, which the person can change in the setup form. The rest of this document says `icedepot` for that user.
- **How the password works:**
  - The template takes a `ConsolePassword` parameter (NoEcho, at least 14 characters), which the person types into the CloudFormation form on AWS's own page. Each person chooses their own, so no password is shared between users. There is no default, and nothing is generated.
  - For now the user is created with `PasswordResetRequired: true`, so AWS asks for a new password at the first sign-in. **Open question for Alex:** keep or drop this. See "Open question" below.
  - IceDepot never sees either password.
- **What the user is allowed to do:** sign in from the browser, change its own password, manage its own MFA device, and assume `IceDepotUser` and `IceDepotAdmin`. Nothing else.
- **Role trust narrows:** each role trusts that user, plus the account for people who already have their own IAM users or Identity Center. Role rights are unchanged.
- **Alternatives considered:**
  - (a) An IAM user without a password, which the person then enables in the console. Rejected: it is a manual IAM step, and the goal is none.
  - (b) An Identity Center user. Rejected: CloudFormation cannot create Identity Center users.
  - (c) Using root every day. Rejected: it is unsafe, and root cannot assume roles.
- **Cost of this choice:** the stack needs `CAPABILITY_NAMED_IAM`, so the person ticks AWS's "I acknowledge that AWS CloudFormation might create IAM resources with custom names" box. The setup page tells them to expect it.

**2. Everyday sign-in: AWS's browser sign-in, the same flow as `aws login`.**
- The person signs in as `icedepot` on AWS's sign-in page. IceDepot gets short-lived credentials, boto3 refreshes them, and the app then assumes `IceDepotUser`.
- **Preferred:** IceDepot opens the browser sign-in itself, so no AWS CLI is needed.
- **Check first in batch 2:** whether AWS allows a third-party app to use this sign-in flow and which client it must register as. It uses the signin service's OAuth 2.0 with PKCE and DPoP.
- **Fallback if it is not allowed:** the setup page asks the person to install the AWS CLI and run `aws login` once. boto3 already reads that session.
- Either way no access key exists.
- **Permissions to confirm in batch 2:** the IAM user needs the signin permissions for this flow; AWS's managed policy for local-development sign-in is the candidate.
- The open question goes into section 17 with that build default.

**3. Root is for approving the stack only.**
- The setup page tells the person to sign in to the AWS console as root once, deploy the stack, then sign out of root and use `icedepot` from then on.
- The root banner from section 10.1 stays, for people who skip this.
- `icedepot setup aws` (the app deploys the bundled template with `CreateStack`) stays as an option for people who already have an admin session. It is not the main path, because it would mean signing in as root through the app.

**4. Where the template lives and how it reaches people.**
- **Location:** the template moves into the package, at `src/icedepot/aws/icedepot-setup.yaml` instead of `aws/icedepot-setup.yaml`. That way the installed app can offer it and `icedepot setup aws` can deploy it. The wheel check from m0-local-app covers it.
- **While the repository is private:**
  - the local IceDepot page has a "Download the setup template" button served by the local server;
  - the person opens CloudFormation → Create stack → "Upload a template file";
  - the setup page shows these steps with the exact button names.
- **After going public:**
  - a "Launch stack" link opens the CloudFormation console with the template and a stack name filled in;
  - CloudFormation reads a template URL only from S3, so a GitHub link does not work;
  - the maintainer hosts a public copy in a separate templates bucket;
  - the README and the setup page both show the link.
- The local download stays as the offline path.

**5. The public templates bucket (`docs/going-public.md`).**
- A small bucket in the maintainer's account, used only for templates. Block Public Access is relaxed only as far as this bucket's policy needs.
- A bucket policy allows `s3:GetObject` on the template prefix only. Listing stays off.
- Each release uploads `icedepot-setup-<version>.yaml`. Files are never overwritten, so a link in an old README keeps pointing at the template it was tested with.
- The step says plainly: never make an archive bucket or any object in it public.
- This bucket is the maintainer's. The person using IceDepot never needs one.

## Open question

**Force a password change at the first sign-in?** Alex is deciding.
- **For keeping it:** CloudFormation keeps the typed value with the stack. It is masked and never shown by the console or the API, but it stays there for the life of the stack. A forced change means the password in real use was never in a CloudFormation form.
- **For dropping it:** the person already chose the password themselves, so it is not a shared or default one. Dropping it removes one screen from the first sign-in. Anyone who can read the stack's hidden values is already an administrator of the account.
- Until Alex decides, the plan keeps the forced change.

## Risks / Trade-offs

- [AWS may not allow a third-party app to run the browser sign-in] → Batch 2 checks this first. The fallback (`aws login` from the AWS CLI) needs one install and one command, but still no keys.
- [An IAM user with a password is less modern than Identity Center] → It is created by the stack, has a password the person chose, very small rights and self-managed MFA. Identity Center stays as the v0.4 option, and role trust still allows it.
- [The password passes through a CloudFormation parameter] → NoEcho hides it in the console and the API. Whether AWS also forces a change at the first sign-in is the open question above.
- [The "create IAM resources" box may worry people] → The setup page explains what is created and why, in plain words.
- [A public bucket in the maintainer's account] → It is a separate bucket with template files only, read-only, no listing, and a written step that never touches archive buckets.
