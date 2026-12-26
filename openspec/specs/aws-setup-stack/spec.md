# aws-setup-stack Specification

## Purpose

Defines the one-click AWS setup: the CloudFormation template IceDepot ships, what it creates in the person's own account, and how a person gets and deploys it without creating anything by hand.

## Requirements

### Requirement: Bundled setup template
IceDepot SHALL ship one CloudFormation template, `src/icedepot/aws/icedepot-setup.yaml`, inside the package. The template SHALL pass `cfn-lint` with no errors.

#### Scenario: Template in the wheel
- **WHEN** the package is built
- **THEN** the wheel contains `icedepot/aws/icedepot-setup.yaml`

#### Scenario: Template is valid
- **WHEN** the checks run
- **THEN** `cfn-lint` reports no errors for the template

### Requirement: Archive bucket settings
The template SHALL create one bucket named `icedepot-<account-id>-<region>`. The bucket SHALL have all four Block Public Access settings on, default encryption SSE-S3, object ownership "bucket owner enforced" and versioning on.

#### Scenario: Bucket created
- **WHEN** the stack is deployed
- **THEN** the bucket exists with that name and all of these settings

### Requirement: Lifecycle rules
The bucket SHALL have lifecycle rules that abort incomplete multipart uploads after 7 days, expire noncurrent versions after 180 days under `data/` and after 30 days elsewhere, and remove expired delete markers.

#### Scenario: Rules present
- **WHEN** the stack is deployed
- **THEN** the bucket has exactly these lifecycle rules

### Requirement: Restore notification
The template SHALL send `s3:ObjectRestore:Completed` events under `data/` to a small inline Python Lambda function that may list, read and write under `_restores/` and publish to one SNS topic, with no access to `data/`, and SHALL subscribe the owner email to that topic.

#### Scenario: Notification wiring
- **WHEN** the stack is deployed
- **THEN** the bucket notifies the function on restore completion under `data/`, the function has only those rights, and the owner email is subscribed to the topic

#### Scenario: One email per basket
- **WHEN** the last file of a restore basket finishes restoring, even if two events arrive at once
- **THEN** exactly one summary is published for that basket, guarded by writing `<basket-id>.sent` only if it is absent

#### Scenario: Sent baskets are skipped
- **WHEN** a restore event arrives and a basket already has its "sent" marker
- **THEN** the function skips that basket without reading its basket file or writing a marker

#### Scenario: Files ready when asked
- **WHEN** a basket's other files already have markers written by IceDepot and the event for its last file arrives
- **THEN** the summary is published

#### Scenario: Never reads archived files
- **WHEN** the function handles any event
- **THEN** it makes no request under `data/`, and its role allows none

### Requirement: Least-privilege roles
The template SHALL create `IceDepotUser` (List, Get, Head, Put and RestoreObject on the bucket; no `DeleteObject` on `data/`) and `IceDepotAdmin` (user rights plus delete and bucket configuration), both assumable by the everyday IAM user and other identities in the account. Both SHALL list the account's bucket names (`s3:ListAllMyBuckets`). Every other S3 permission of both roles and of the restore function SHALL hold only for a bucket in the stack's own account (`aws:ResourceAccount`).

#### Scenario: Only this account's bucket
- **WHEN** the template's policies are read
- **THEN** every statement that allows an `s3:` action carries the condition `aws:ResourceAccount` equal to the stack's account ID, except the one statement per role that allows only `s3:ListAllMyBuckets` on `*` (AWS accepts no other resource for it)

#### Scenario: Everyday role cannot delete originals
- **WHEN** the template's policies are read
- **THEN** no statement of `IceDepotUser` allows `s3:DeleteObject` or `s3:DeleteObjectVersion` on `data/`

#### Scenario: Console bucket list
- **WHEN** the template's role policies are read
- **THEN** each role has one statement, named `ListBucketNames`, that allows only `s3:ListAllMyBuckets` on `*`, so the S3 console's "General purpose buckets" page works after switching role

### Requirement: Everyday IAM user
The template SHALL create one IAM user named by the `UserName` parameter (default `icedepot`), with a console password from the NoEcho `ConsolePassword` parameter (at least 14 characters, no default) and `PasswordResetRequired: true`. The user SHALL have no access keys and SHALL only be allowed to sign in, change its own password, manage its own MFA device, choose how old its MFA sign-in may be for `IceDepotAdmin`, see the names in the archive bucket, and assume the two IceDepot roles.

#### Scenario: Forced password change
- **WHEN** the person signs in to the AWS console for the first time as that user
- **THEN** AWS asks for a new password

#### Scenario: Nothing else allowed
- **WHEN** the template's policies for the user are read
- **THEN** they allow only sign-in, own password and MFA management, reading its own tags and setting the tag `icedepot-delete-sign-in`, listing the archive bucket and the names of the account's buckets, and `sts:AssumeRole` on `IceDepotUser` and `IceDepotAdmin`, and the template creates no access key

#### Scenario: Password never in outputs
- **WHEN** the stack outputs are listed
- **THEN** no output contains the password

### Requirement: Everyday user sign-in and MFA rights
The everyday IAM user SHALL get its sign-in rights from AWS's managed `SignInLocalDevelopmentAccess` policy, which `aws login` uses. It SHALL be allowed to create a virtual MFA device under any name, delete a virtual MFA device, enable, deactivate and resync MFA devices on its own user only, and list MFA devices. Every change to an MFA device SHALL need a recent MFA sign-in (next requirement); listing SHALL NOT.

#### Scenario: Sign-in and MFA rights
- **WHEN** the template is read
- **THEN** the user has the managed `SignInLocalDevelopmentAccess` policy, `iam:CreateVirtualMFADevice` on `mfa/*`, and `iam:DeactivateMFADevice` on its own user

#### Scenario: Listing still works
- **WHEN** the template's policies for the user are read
- **THEN** `iam:ListMFADevices` on its own user and `iam:ListVirtualMFADevices` are allowed with no MFA condition

### Requirement: Cost alert
The template SHALL create a monthly AWS Budget for the account's costs, with an email alert to the owner email at the amount given by a parameter (default 5 US dollars).

#### Scenario: Budget created
- **WHEN** the stack is deployed with the defaults
- **THEN** a monthly budget of 5 US dollars with an email alert to the owner exists

### Requirement: Template download
The local setup page SHALL offer the bundled template as a file download, and SHALL show, with AWS's own button names, how to deploy it in the CloudFormation console: create the stack from an uploaded file, choose the sign-in duration in the form, tick the box that allows IAM resources with custom names, sign out of root, sign in as the new user, change the password, and turn on MFA.

#### Scenario: Download
- **WHEN** the person clicks "Download the setup template"
- **THEN** the browser saves `icedepot-setup.yaml`, identical to the bundled template

#### Scenario: Offline steps
- **WHEN** the person opens the setup page
- **THEN** it shows every console step in order, in plain words

### Requirement: Template from the command line
`icedepot setup aws` SHALL save the bundled template to a file (by default `icedepot-setup.yaml` in the current folder, never overwriting an existing file) and print the same console steps as the setup page. It SHALL NOT deploy the stack itself and SHALL NOT ask for the console password, which the person types only into AWS's own CloudFormation page.

#### Scenario: Save the template
- **WHEN** the person runs `icedepot setup aws` in a folder without `icedepot-setup.yaml`
- **THEN** the file is written, identical to the bundled template, and the console steps are printed

#### Scenario: Never overwrite
- **WHEN** a different file named `icedepot-setup.yaml` already exists in that folder
- **THEN** the command writes nothing (not the template and not `config.toml`), says so, and exits with status 1

#### Scenario: Template already saved
- **WHEN** that file already holds exactly the bundled template
- **THEN** the command leaves it as it is, says it is already saved, saves `--region` if given, and exits with status 0

#### Scenario: No password asked
- **WHEN** the command runs
- **THEN** it asks for no password or other secret and makes no AWS call

### Requirement: Admin role needs MFA
`IceDepotAdmin` SHALL be assumable only by a caller whose session carries `aws:MultiFactorAuthPresent` equal to `true` and an `aws:MultiFactorAuthAge` below 86,400 seconds (1 day): in practice an IAM user of the account signed in with MFA, through `aws login` or the console, in the last day. Sessions without MFA, or whose MFA sign-in is older than that (or than the time the user chose), SHALL NOT reach `IceDepotAdmin`. `IceDepotUser` SHALL stay assumable without MFA.

#### Scenario: Admin role trust policy
- **WHEN** the template's policies are read
- **THEN** the `IceDepotAdmin` trust policy allows `sts:AssumeRole` only with the conditions `aws:MultiFactorAuthPresent` equal to `true` (`Bool`, so a missing key is refused) and `aws:MultiFactorAuthAge` less than `86400` (`NumericLessThan`, so a missing key is refused), or, for the everyday user with a known value of the tag, less than that number of days; the statement for `session` still needs `aws:MultiFactorAuthPresent`

#### Scenario: Session without MFA
- **WHEN** a session without MFA, for example from an access key, tries to assume `IceDepotAdmin`
- **THEN** AWS refuses it, and the same session can still assume `IceDepotUser`

#### Scenario: Identity Center session
- **WHEN** a session from `aws sso login` tries to assume `IceDepotAdmin`
- **THEN** AWS refuses it, and the same session can still assume `IceDepotUser`

#### Scenario: Old MFA sign-in
- **WHEN** an `aws login` session whose MFA sign-in was longer ago than the limit tries to assume `IceDepotAdmin`
- **THEN** AWS refuses it, the same session can still assume `IceDepotUser`, and a new `aws login` with MFA reaches `IceDepotAdmin` again

#### Scenario: Everyday role does not need MFA
- **WHEN** the template's policies are read
- **THEN** the statements that allow `sts:AssumeRole` on `IceDepotUser` have no MFA condition

### Requirement: MFA step on the setup page
The setup steps SHALL say that MFA is needed for the admin features (deleting from the archive and changing bucket settings), that the person runs `aws login` again after turning it on, and that the admin features need a sign-in with MFA in the last 24 hours, so the person runs `aws login` again before using them, and that a longer time can be chosen in Settings.

#### Scenario: MFA step
- **WHEN** the person reads the MFA step on the setup page
- **THEN** it says MFA is needed for deleting from the archive and changing bucket settings, to run `aws login` again after turning it on, and that admin needs a sign-in with MFA in the last 24 hours

### Requirement: Sign-in duration step
The setup steps, on the setup page and in `icedepot setup aws`, SHALL name the `SignInDays` field in the step that fills in the stack form, with its default of 90 days and that 0 leaves AWS's default of 12 hours. The setup steps SHALL NOT include a console step done as root for the sign-in duration, because the stack sets it.

#### Scenario: Step in the right place
- **WHEN** the person reads the setup steps
- **THEN** the form step names `SignInDays`, 90 days and 0 for 12 hours, and no step asks to open IAM Users as root to set the sign-in duration

#### Scenario: Same step on the command line
- **WHEN** the person runs `icedepot setup aws`
- **THEN** the printed steps include the `SignInDays` field, and the command still makes no AWS call

### Requirement: Sign-in duration explained
The form step SHALL say that `aws login` then keeps the person signed in for up to the chosen number of days, that console sign-ins are not affected, that it applies only to sign-ins made after it is set, that a copy of the sign-in file on another computer may give the same access until it ends (so a shorter duration suits a shared computer), and that 0 keeps 12-hour sign-ins.

#### Scenario: Risk and choice explained
- **WHEN** the person reads the form step
- **THEN** it says console sign-ins are not affected, the duration applies to new sign-ins only, a copied sign-in file may give the same access until it ends, a shorter duration suits a shared computer, and 0 keeps 12-hour sign-ins

### Requirement: Stack sets the sign-in duration
The template SHALL have a `SignInDays` parameter: whole days from 0 to 90, default 90. When it is not 0, the stack SHALL set the everyday IAM user's sign-in duration for `aws login` (`MaxSigninSessionDuration` on its login profile) to `SignInDays` x 86,400 seconds, through a custom resource backed by an inline Lambda function that calls `iam:UpdateLoginProfile` without a password.

#### Scenario: Default deploy
- **WHEN** the stack is created with the defaults
- **THEN** the function sends `UpdateLoginProfile` for the IceDepot user with `MaxSigninSessionDuration` 7776000 and no password, and the stack output `SignInDuration` says "90 days"

#### Scenario: Turned off
- **WHEN** `SignInDays` is 0
- **THEN** the template creates no function, role, custom resource or `SignInDuration` output, and the sign-in duration is left as AWS has it

#### Scenario: Only whole days
- **WHEN** the template is read
- **THEN** `SignInDays` accepts only the whole numbers 0 to 90

### Requirement: When the sign-in duration is set
The function SHALL set the duration when the stack is created, when a stack update adds the resource, and when `SignInDays` or the user name changes. When the resource is removed (`SignInDays` changed to 0, or the stack deleted), it SHALL clear the setting (`ResetMaxSigninSessionDuration`), ignoring any error.

#### Scenario: Turned off later
- **WHEN** a stack created with `SignInDays` 90 is updated with `SignInDays` 0
- **THEN** the function clears the setting, so AWS's default of 12 hours applies to new sign-ins

#### Scenario: Older setup updated
- **WHEN** a stack created from an older template is updated with this template and the default `SignInDays`
- **THEN** the custom resource is created and sets 90 days

### Requirement: Sign-in duration function works with an older boto3
The function SHALL add `MaxSigninSessionDuration` or `ResetMaxSigninSessionDuration` to the `UpdateLoginProfile` request after boto3 checks the parameters and before botocore signs it, so the call works even when the Lambda runtime's boto3 does not know these parameters.

#### Scenario: Parameter on the wire
- **WHEN** the function sets 90 days
- **THEN** the signed request body sent to IAM holds `Action=UpdateLoginProfile`, the user name and `MaxSigninSessionDuration=7776000`, and no `Password`

### Requirement: Sign-in duration never blocks the setup
If `UpdateLoginProfile` fails after a few retries, the function SHALL still report success to CloudFormation, with a result that says the duration is not set, names the error code and points to the IAM console, so the rest of the setup is kept. The function SHALL retry `NoSuchEntity`, `EntityTemporarilyUnmodifiable`, `AccessDenied` and `Throttling`, because new IAM users and roles take a moment to appear.

#### Scenario: New user not visible yet
- **WHEN** the first call fails with `NoSuchEntity` and the next one works
- **THEN** the duration is set and the result says "90 days"

#### Scenario: Call refused
- **WHEN** every call fails, for example with `ValidationError`
- **THEN** CloudFormation gets a success response whose result starts with "Not set" and names the error code, and the stack is created

### Requirement: Custom resource always answered
The function SHALL always send a response to CloudFormation, and the custom resource SHALL set a `ServiceTimeout` of at most 5 minutes, so a function that never answers fails the stack quickly.

#### Scenario: Timeout set
- **WHEN** the template is read
- **THEN** the custom resource has a `ServiceTimeout` of 300 seconds or less

### Requirement: Sign-in duration function rights
The function's role SHALL allow only `iam:UpdateLoginProfile` on the everyday IAM user, plus AWS's basic Lambda logging policy. The everyday user SHALL still not be allowed to change its own login profile.

#### Scenario: Rights read from the template
- **WHEN** the template's policies are read
- **THEN** the function role allows `iam:UpdateLoginProfile` on the everyday user's ARN and nothing else, and the everyday user has no `iam:UpdateLoginProfile`

### Requirement: Archived files cannot be replaced
The template SHALL give the archive bucket a bucket policy with one Deny statement, for every principal (`*`), on `s3:PutObject` for `data/*` and `_manifests/*`, when `s3:ObjectCreationOperation` is true and the request carries no `If-None-Match` header (`Null` on `s3:if-none-match` is true). The policy SHALL grant nothing, so the bucket stays private with all four Block Public Access settings on. Neither IceDepot role SHALL be allowed to change or delete the bucket policy.

#### Scenario: Plain overwrite refused
- **WHEN** any principal sends `PutObject` for a key under `data/` or `_manifests/` without `If-None-Match`
- **THEN** the policy refuses it, whether or not an object is already at the key

#### Scenario: Conditional upload allowed
- **WHEN** IceDepot sends `PutObject` or `CompleteMultipartUpload` under `data/` with `If-None-Match: *`
- **THEN** the policy does not refuse it, and S3 refuses it only if an object is already at the key

#### Scenario: Multipart parts allowed
- **WHEN** IceDepot sends `CreateMultipartUpload` or `UploadPart` under `data/`, which carry no `If-None-Match`
- **THEN** the policy does not refuse them, because `s3:ObjectCreationOperation` is false for them

#### Scenario: Copy into the archive refused
- **WHEN** any principal sends `CopyObject` to a key under `data/` without `If-None-Match`
- **THEN** the policy refuses it

#### Scenario: Bucket files still replaceable
- **WHEN** IceDepot replaces `README.txt` or `icedepot.json` with `If-Match`, or writes under `_thumbs/`, `_catalog/` or `_restores/`
- **THEN** the policy does not refuse it

#### Scenario: Older stack updated
- **WHEN** a stack created from an older template is updated with this template
- **THEN** the bucket policy is added and the bucket is kept

### Requirement: Roles read the bucket policy
Both IceDepot roles SHALL be allowed `s3:GetBucketPolicy` on the archive bucket, in their own account only, so the health check can read it.

#### Scenario: Health check right
- **WHEN** the template's role policies are read
- **THEN** `IceDepotUser` and `IceDepotAdmin` both allow `s3:GetBucketPolicy` on the bucket, with the `aws:ResourceAccount` condition, and neither allows `s3:PutBucketPolicy` or `s3:DeleteBucketPolicy`

### Requirement: Role session length
`IceDepotUser` SHALL allow sessions of up to 12 hours (`MaxSessionDuration` 43200), so a share link can last up to 12 hours on its own session. `IceDepotAdmin` SHALL keep a maximum of 1 hour. IceDepot SHALL ask for 1-hour sessions of `IceDepotUser` for all its other work.

#### Scenario: Session lengths
- **WHEN** the template's roles are read
- **THEN** `IceDepotUser` has `MaxSessionDuration` 43200 and `IceDepotAdmin` 3600

### Requirement: Ready markers
For each restore event the function SHALL write the marker `_restores/<basket-id>/ready/<SHA-256 hex of the key>` in every basket without a `.sent` file whose basket file lists the key, and SHALL publish one summary for a basket once every key it lists has a marker.

#### Scenario: Marker per restored file
- **WHEN** one file of a two-file basket is restored
- **THEN** that basket has one marker and no summary is published

### Requirement: Restore summary
The summary SHALL have the subject "IceDepot: your restored files are ready" and SHALL say how many files the basket holds and, when the basket file gives it, their total size. It SHALL say to open IceDepot and go to Restore, and SHALL name the first five files (key without `data/`) and how many more there are.

#### Scenario: Summary content
- **WHEN** a basket of 2 files, 3.4 GB and 7 days is ready
- **THEN** the email says "All 2 files of restore basket <id> are ready to download (3.4 GB).", gives the download-before date, and names both files

### Requirement: Download-before date
When the basket file gives the number of days, the summary SHALL say for how many days AWS keeps the restored copies and the date (UTC) before which to download them, estimated as the first marker's date plus the days, rounded up to the next midnight UTC.

#### Scenario: Date from the first marker
- **WHEN** the first marker was written on 2026-12-17 at 15:30 UTC and the basket asks for 7 days
- **THEN** the summary says to download them before about 2026-12-25 (UTC)

### Requirement: Inline code size
The function's inline code SHALL stay within CloudFormation's limit for inline code.

#### Scenario: Inline code size
- **WHEN** the template is read
- **THEN** the function's inline code is at most 4,096 characters, CloudFormation's limit

### Requirement: MFA device changes need a recent MFA sign-in
The everyday IAM user SHALL be allowed to create, delete, enable, deactivate and resync MFA devices only in a session whose `aws:MultiFactorAuthPresent` is `true` and whose `aws:MultiFactorAuthAge` is below 900 seconds (15 minutes). The template SHALL also deny these five actions explicitly when either condition fails or its key is missing, so a stolen sign-in cannot add an MFA device of its own and then reach `IceDepotAdmin`.

#### Scenario: Allow statements carry the conditions
- **WHEN** the template's policies for the user are read
- **THEN** every Allow statement with `iam:CreateVirtualMFADevice`, `iam:DeleteVirtualMFADevice`, `iam:EnableMFADevice`, `iam:DeactivateMFADevice` or `iam:ResyncMFADevice` has the conditions `aws:MultiFactorAuthPresent` equal to `true` (`Bool`) and `aws:MultiFactorAuthAge` less than `900` (`NumericLessThan`)

#### Scenario: Explicit deny without a recent MFA sign-in
- **WHEN** the template's policies for the user are read
- **THEN** one Deny statement refuses the five actions with `BoolIfExists` `aws:MultiFactorAuthPresent` `false`, and another with `NumericGreaterThanEqualsIfExists` `aws:MultiFactorAuthAge` `900`

#### Scenario: Stolen sign-in
- **WHEN** an `aws login` sign-in made without MFA, or with MFA more than 15 minutes ago, tries to create, enable, deactivate, resync or delete an MFA device
- **THEN** AWS refuses it

### Requirement: Root assigns the first MFA device
The setup steps, on the setup page and in `icedepot setup aws`, SHALL have the MFA step done as root, after the stack is created and before the step that signs out of root, because the IceDepot user cannot add its first MFA device itself. The step SHALL say that the IceDepot user can change its own MFA devices only within 15 minutes of a sign-in with MFA, and that MFA turned on later is assigned by root the same way.

#### Scenario: MFA step done as root
- **WHEN** the person reads the setup steps
- **THEN** the MFA step comes after the stack is created and before signing out of root, and names IAM, Users, Security credentials and Assign MFA device

#### Scenario: Later changes
- **WHEN** the person reads the MFA step
- **THEN** it says the IceDepot user can change its MFA devices only within 15 minutes of a sign-in with MFA, and that root assigns MFA turned on later

### Requirement: Setup as four phases
The setup page SHALL group the setup steps, all of them and in order, into four phases: create the stack, confirm the email, turn on MFA, and sign in on this computer. Each phase SHALL say whether it is done. Phases SHALL be folded, except the first one that is not done. The page SHALL offer to check again, and the button that leads to the sign-in page.

#### Scenario: Where to go on
- **WHEN** the stack is found and the email is not confirmed yet
- **THEN** the first phase is marked as found and folded, and the second one is open

### Requirement: Honest detection
The page SHALL say "Found" only for what IceDepot checked itself: the stack, MFA on the signed-in user, and the sign-in. The person SHALL be able to mark any other phase as done, and to take that back; the mark is kept in the local settings. What IceDepot looked for and did not find SHALL win over a mark.

#### Scenario: The email
- **WHEN** the person presses "I did this" for the email
- **THEN** the phase says it was marked as done, also after IceDepot starts again

#### Scenario: Mark on another account
- **WHEN** the person marked the stack as created, and then signs in to an account without it
- **THEN** the phase says the stack is not found yet

### Requirement: Free plan warning
The setup page and `icedepot setup aws` SHALL warn, before the setup steps, that AWS closes an account on its free plan after 6 months, or sooner when its credits are used up, and deletes everything in it 90 days later, the archive included. They SHALL say where the root user sees that an account is on this plan, to upgrade such an account before archiving anything, and that accounts created before 15 July 2025 have no free plan. They SHALL give the address of AWS's page about its plans.

#### Scenario: Account on the free plan
- **WHEN** a person whose account is on the free plan opens the setup page
- **THEN** the warning above the first step says how to see it, and to upgrade before archiving

#### Scenario: On the command line
- **WHEN** the person runs `icedepot setup aws`
- **THEN** the warning is printed before the steps, and the command still makes no AWS call

### Requirement: Which AWS sign-up to use
The setup page and `icedepot setup aws` SHALL tell a person without an AWS account, before the setup steps and until the setup is done, to use the sign-up that AWS calls "Sign up for AWS (advanced)" and to choose the paid plan there, and that the setup does not work in an account made with AWS's newer, shorter sign-up. They SHALL give the address of AWS's steps for it.

#### Scenario: No account yet
- **WHEN** a person without an AWS account opens the setup page
- **THEN** it names the sign-up to use, and links to AWS's steps

### Requirement: Changing the delete sign-in needs a recent MFA sign-in
The everyday IAM user SHALL be allowed to set, on itself only, the tag `icedepot-delete-sign-in`, with the values `1`, `3`, `7`, `14`, `30` and `session` only and no other tag in the same call, and only in a session signed in with MFA less than 900 seconds (15 minutes) ago.

#### Scenario: Older sign-in
- **WHEN** a sign-in made with MFA more than 15 minutes ago, or without MFA, sets the tag
- **THEN** AWS refuses it, also when another policy of the user would allow it

#### Scenario: Another tag or value
- **WHEN** a recent sign-in with MFA sets another tag, another value, or the tag of another user
- **THEN** AWS refuses it

### Requirement: No other way to change the delete sign-in
The template SHALL deny the everyday IAM user `iam:TagUser` and `iam:UntagUser` explicitly when `aws:MultiFactorAuthPresent` is not `true` or `aws:MultiFactorAuthAge` is 900 or more, also when the key is missing. Reading its own tags (`iam:ListUserTags`) SHALL need no MFA.

#### Scenario: Another policy allows more
- **WHEN** another policy of the user allows `iam:TagUser` on everything, and the MFA sign-in is an hour old
- **THEN** AWS still refuses to change the tag

### Requirement: Longer time for the admin role
For the everyday user only, the tag `icedepot-delete-sign-in` on that user SHALL replace the day of `IceDepotAdmin` by 3, 7, 14 or 30 days (values `3`, `7`, `14`, `30`) or by no limit of age (value `session`). MFA SHALL be needed in every case. No tag, or any other value, SHALL leave 1 day. The trust policy SHALL stay within AWS's 2,048 characters with the longest user name.

#### Scenario: Seven days
- **WHEN** the tag is `7` and the user signed in with MFA 6 days ago
- **THEN** AWS allows the switch to `IceDepotAdmin`, and refuses it after 7 days

#### Scenario: Unknown value
- **WHEN** the tag is `365`, or another user of the account has the tag
- **THEN** the limit is 1 day

### Requirement: The bucket in the S3 console without a role
The everyday IAM user SHALL be allowed to list the names of the account's buckets (`s3:ListAllMyBuckets`), and to list the archive bucket and read its region (`s3:ListBucket`, `s3:GetBucketLocation`, only for a bucket in the stack's own account), so the S3 console shows the bucket, its folders and its files without switching role. It SHALL have no other S3 right of its own: no file can be opened, uploaded, restored or deleted. It SHALL have no S3 right that `IceDepotUser` does not have.

#### Scenario: Look at the bucket
- **WHEN** the person signs in to the console as the IceDepot user and opens the bucket
- **THEN** its folders and files are listed with their sizes and dates

#### Scenario: Names only
- **WHEN** the template's policies for the user are read
- **THEN** their only `s3:` actions are `s3:ListAllMyBuckets`, `s3:ListBucket` and `s3:GetBucketLocation`

#### Scenario: Copied sign-in
- **WHEN** somebody uses a copy of the user's sign-in
- **THEN** they see nothing more than before, because it could already switch to `IceDepotUser`

### Requirement: Setup form filled in by the browser
The form step to create the setup stack, on the setup page and in `icedepot setup aws`, SHALL say to look at the user name and the password again before going on, because a browser or a password manager can fill them in by itself.

#### Scenario: New setup
- **WHEN** the person reads the form step
- **THEN** it says to look at the user name and the password again before going on

### Requirement: User name kept in an update
The steps to update the stack SHALL have a step just before the submit that says the user name must still be the one the person signs in to IceDepot with, that a browser or a password manager can put another one there, and that with another name AWS makes a new user and the person's own stops working. The submit step SHALL say what AWS's last page must show next to the user name.

#### Scenario: Update
- **WHEN** the person follows the steps to update the stack, in Settings or in `icedepot delete-sign-in`
- **THEN** the step just before the submit says to check that the user name is still theirs, and why, and the submit step says to look at it once more on AWS's last page

### Requirement: Setup page with a stack that is there
When the stack is found or marked as done, the setup page SHALL say to update it and not to create it again, with the warning about the user name and a link to the update steps of the guide. `icedepot setup aws` SHALL say the same in one line, with the link.

#### Scenario: Stack found
- **WHEN** the person opens the setup page and the stack is found
- **THEN** its first part says to update it and not to create it again, and to keep the user name

### Requirement: Putting the user name back
The guide SHALL say how to see that an update changed the user name and how to put it back, and that a new password or MFA device for the old user does not help.

#### Scenario: Name already changed
- **WHEN** AWS refuses the person's password or code after an update
- **THEN** the guide says how to check the user name of the stack and gives the steps to put it back

### Requirement: Way to the repair where the person is stuck
The update steps in Settings, the sign-in page while it waits and after a sign-in that did not work, the message for a user without the setup, and the setup page when the stack is not found SHALL link to the part of the guide that puts the user name back.

#### Scenario: AWS refuses the sign-in
- **WHEN** the sign-in page waits for AWS's page, nobody signed in, or the sign-in did not work
- **THEN** it links to the part of the guide

#### Scenario: Setup not found
- **WHEN** the person is signed in as a user who may not use the setup
- **THEN** the overview and `icedepot status` give the link, and the setup page also says not to create the stack again if IceDepot worked in this account before

### Requirement: Sign-in without rights explained
When AWS does not renew a sign-in because the user has no right to sign in this way any more, IceDepot SHALL say so in plain words instead of naming the error, with the link to the part of the guide on the overview.

#### Scenario: Rights taken away by an update
- **WHEN** an update of the stack took the rights of the signed-in user away and the sign-in cannot be renewed
- **THEN** the overview says that AWS does not let this user sign in to IceDepot any more, and links to the guide

### Requirement: Note under the user name box
The `UserName` parameter of the template SHALL have a description that says to look at the name before going on, because a browser may fill in another one, and to keep the name in an update, because with another one AWS makes a new user and the person's own stops working.

#### Scenario: AWS's form
- **WHEN** the person fills in AWS's form, to create or to update the stack
- **THEN** the note is part of what AWS shows for the user name
