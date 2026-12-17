# Design

## Context

`aws login` keeps its session in the AWS CLI's cache (`~/.aws/login/cache/`). boto3 reads it and renews it every 15 minutes, until the session's end: 12 hours by default, up to 90 days with the IAM user's **Sign-in duration** (`MaxSigninSessionDuration`, 3,600 to 7,776,000 seconds). IceDepot always works through `IceDepotUser`; `IceDepotAdmin` is for delete and bucket settings and today needs only `aws:MultiFactorAuthPresent`.

## Decisions

### Console step, not CloudFormation
`AWS::IAM::User` `LoginProfile` has no duration property, and cfn-lint 1.63 rejects unknown properties. Other ways were set aside:
- A Lambda-backed custom resource calling `iam:UpdateLoginProfile`: more code and IAM rights in the stack for one setting, and the Lambda runtime's boto3 may not know the new parameter yet.
- The app calling `UpdateLoginProfile`: the app never changes IAM, and the everyday user cannot change its own login profile (giving it that right would let a stolen session extend itself).
So the person sets it as root in the console, right after the stack is created, before signing out of root. The first `aws login` then already gets 90 days. When CloudFormation gains the property, a later change can move it into the stack.

Console names, from AWS's IAM guide ("Sign-in duration", checked 2026-12-17): IAM, **Users**, the user, **Edit** in the **Summary** section, **Sign-in duration** (a preset, or **Custom duration** up to 90 days), **Save changes**. Not yet tried on a real account.

### 12 hours of MFA age for admin
`aws:MultiFactorAuthAge` is the number of seconds since the session's MFA sign-in. The condition is `NumericLessThan` `43200` beside the existing `Bool` `aws:MultiFactorAuthPresent` `true`. A session without the key fails a `Numeric` condition, like it fails `Bool`, so sessions without MFA stay refused. 12 hours matches the default `aws login` session and the console's longest session, so a console sign-in with MFA can always switch to `IceDepotAdmin` while it lasts. The number lives once in `setup_guide.py` as hours and the template test checks the two agree.

### Risk said where the choice is made
The step says that the session is a file in the home folder and that a copy on another computer may give the same access for up to 90 days, so on a shared computer a shorter duration (or skipping the step) is better.

## Risks

- `aws login` sessions might carry no `aws:MultiFactorAuthAge`, or might reset it at each 15-minute renewal. The first refuses admin to every `aws login` session; the second makes the limit a no-op (same as today). Both need a real-account test (10.1); no admin screen uses the role yet.
- AWS console names may differ slightly from the guide.
