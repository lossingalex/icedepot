## ADDED Requirements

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

## MODIFIED Requirements

### Requirement: Template download
The local setup page SHALL offer the bundled template as a file download, and SHALL show, with AWS's own button names, how to deploy it in the CloudFormation console: create the stack from an uploaded file, choose the sign-in duration in the form, tick the box that allows IAM resources with custom names, sign out of root, sign in as the new user, change the password, and turn on MFA.

#### Scenario: Download
- **WHEN** the person clicks "Download the setup template"
- **THEN** the browser saves `icedepot-setup.yaml`, identical to the bundled template

#### Scenario: Offline steps
- **WHEN** the person opens the setup page
- **THEN** it shows every console step in order, in plain words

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
