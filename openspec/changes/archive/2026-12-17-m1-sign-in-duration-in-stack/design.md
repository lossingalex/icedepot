# Design

## Context

`m1-90-day-sign-in` set aside a custom resource ("more code and IAM rights in the stack for one setting, and the Lambda runtime's boto3 may not know the new parameter yet") and chose a root console step. Since then it was checked that `UpdateLoginProfile` sets `MaxSigninSessionDuration` without root, once per user, and that `GetLoginProfile` returns it. The maintainer asked to make it automatic, with the console steps as fallback.

## Decisions

### Custom resource with an inline function
The stack already has one inline Python function (the restore email), so a second one adds no new kind of resource. The function lives in the template (`ZipFile`), is tested like the restore function (loaded from the template and run in tests), and needs no build step. It writes its own response to CloudFormation with `urllib` (a JSON `PUT` to the presigned `ResponseURL`), so it does not depend on the `cfnresponse` helper.

The custom resource has `ServiceTimeout: 300`, so a function that never answers fails the stack in 5 minutes, not 1 hour.

### Parameters added after validation
`iam.update_login_profile(UserName=...)` is a valid call even for an old boto3 (all other parameters are optional, and when both duration parameters are left out the current setting is unchanged). A `before-call.iam.UpdateLoginProfile` handler adds `MaxSigninSessionDuration` (or `ResetMaxSigninSessionDuration`) to the request body after boto3 has checked the parameters and before botocore signs it. botocore still picks the endpoint and signs the request (SigV4), so no hand-made signing code is needed, and it works the same whether the runtime's boto3 knows the parameter or not. The restore function already uses an event handler the same way (`before-sign` for `If-None-Match`). Leaving out `Password` and `PasswordResetRequired` keeps the password as it is.

### When it runs
- Create: sets days x 86,400 seconds. Physical ID `icedepot-sign-in-duration-<user>`.
- Update (only when `Days` or `UserName` changes, since CloudFormation sends no update otherwise): sets the new value. A new user name gives a new physical ID, so CloudFormation then deletes the old resource.
- Delete (stack deleted, or `SignInDays` changed to 0): clears the value with `ResetMaxSigninSessionDuration`, one try; any error (for example the user is already gone) is ignored.
- An older stack updated with the new template gets the resource for the first time, so it runs Create.

A stack update that does not touch the resource does not set the value again. If someone changes it in the console later, the console value stays until `SignInDays` changes. The app shows the real value either way.

### Retries for new resources
Right after creation, IAM may not show the new login profile or the function's new role rights yet. The function retries `NoSuchEntity`, `EntityTemporarilyUnmodifiable`, `AccessDenied` and `Throttling` up to 6 times, 10 seconds apart, within a 120-second function timeout.

### Never blocks the setup
The setting is a convenience; the archive bucket and roles are what matter. If the call still fails, the function logs the error code (never a secret: the event holds only the user name and days) and reports success with `Result` "Not set (<code>). Set it in the IAM console." The stack output `SignInDuration` shows that text, and `icedepot status` shows the real value with the fix. A failure to answer at all still fails the stack through `ServiceTimeout`.

### `SignInDays` as a string with a pattern
A `Number` parameter accepts 1.5. `String` with `AllowedPattern` `^([0-9]|[1-8][0-9]|90)$` allows only whole days from 0 to 90. Condition `SetSignInDuration` is `SignInDays` not equal to `"0"`; the function role, function, custom resource and output exist only then.

### Rights
The function role trusts `lambda.amazonaws.com` and allows only `iam:UpdateLoginProfile` on the IceDepot user's ARN (`!GetAtt EverydayUser.Arn`), plus `AWSLambdaBasicExecutionRole` for its log, as the restore function does. The everyday user's own rights do not change: it still cannot change its own login profile, so a stolen session cannot extend itself.

### Reading it in the app
`connect()` keeps the sign-in session (the boto3 session from the default chain) on the `Connection`, hidden like the role session, so other code never prints it. `sign_in.read_duration(connection)` calls `iam:GetLoginProfile` with that session, for the user name in the caller ARN (`...:user/<name>`). The everyday user's policy already allows `iam:GetLoginProfile` on itself (`${aws:username}`), which the role session could not match. Any other identity (assumed role, federated, root) or any error gives "unknown", and nothing is shown. The answer holds no password.

`Overview` gets the result. "Short" means not set (12 hours) or under 7 days: the person would sign in more than once a week. Shorter values set on purpose (a shared computer) still get one plain line with the fix, never a Problem or a non-zero exit code.

## Risks

- `UpdateLoginProfile` with the new parameters might not be available in every partition or region yet; the stack then finishes with "Not set" and the app shows the fallback steps.
- moto runs no custom resource functions without Docker, so the moto deploy test uses `SignInDays` 0; the function itself is tested by loading it from the template against a fake IAM endpoint. The real-account check is the maintainer's.
