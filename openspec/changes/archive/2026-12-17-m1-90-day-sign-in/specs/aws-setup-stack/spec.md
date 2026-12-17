## ADDED Requirements

### Requirement: Sign-in duration step
The setup steps, on the setup page and in `icedepot setup aws`, SHALL include one step done as root in the AWS console after the stack is created and before signing out of root: in IAM, open **Users**, then the IceDepot user, choose **Edit** in the **Summary** section, set **Sign-in duration** to 90 days (with **Custom duration** if 90 days is not offered) and choose **Save changes**. The template SHALL NOT set the duration, because CloudFormation has no property for it.

#### Scenario: Step in the right place
- **WHEN** the person reads the setup steps
- **THEN** the sign-in duration step comes after the stack is created and before signing out of root, and names IAM, Users, Edit, Sign-in duration, 90 days and Save changes

#### Scenario: Same step on the command line
- **WHEN** the person runs `icedepot setup aws`
- **THEN** the printed steps include the sign-in duration step, and the command still makes no AWS call

### Requirement: Sign-in duration explained
The sign-in duration step SHALL say that `aws login` then keeps the person signed in for up to 90 days, that console sign-ins are not affected, that it applies only to sign-ins made after the change, that a copy of the sign-in file on another computer may give the same access until it ends (so a shorter duration suits a shared computer), and that skipping the step keeps 12-hour sign-ins.

#### Scenario: Risk and choice explained
- **WHEN** the person reads the sign-in duration step
- **THEN** it says console sign-ins are not affected, the duration applies to new sign-ins only, a copied sign-in file may give the same access until it ends, a shorter duration suits a shared computer, and skipping it keeps 12-hour sign-ins

## MODIFIED Requirements

### Requirement: Template download
The local setup page SHALL offer the bundled template as a file download, and SHALL show, with AWS's own button names, how to deploy it in the CloudFormation console: create the stack from an uploaded file, tick the box that allows IAM resources with custom names, set the IceDepot user's sign-in duration while still signed in as root, sign out of root, sign in as the new user, change the password, and turn on MFA.

#### Scenario: Download
- **WHEN** the person clicks "Download the setup template"
- **THEN** the browser saves `icedepot-setup.yaml`, identical to the bundled template

#### Scenario: Offline steps
- **WHEN** the person opens the setup page
- **THEN** it shows every console step in order, in plain words

### Requirement: Admin role needs MFA
`IceDepotAdmin` SHALL be assumable only by a caller whose session carries `aws:MultiFactorAuthPresent` equal to `true` and an `aws:MultiFactorAuthAge` below 43,200 seconds (12 hours): in practice an IAM user of the account signed in with MFA, through `aws login` or the console, in the last 12 hours. Sessions without MFA, or whose MFA sign-in is 12 hours old or older, SHALL NOT reach `IceDepotAdmin`. `IceDepotUser` SHALL stay assumable without MFA.

#### Scenario: Admin role trust policy
- **WHEN** the template's policies are read
- **THEN** the `IceDepotAdmin` trust policy allows `sts:AssumeRole` only with the conditions `aws:MultiFactorAuthPresent` equal to `true` (`Bool`, so a missing key is refused) and `aws:MultiFactorAuthAge` less than `43200` (`NumericLessThan`, so a missing key is refused)

#### Scenario: Session without MFA
- **WHEN** a session without MFA, for example from an access key, tries to assume `IceDepotAdmin`
- **THEN** AWS refuses it, and the same session can still assume `IceDepotUser`

#### Scenario: Identity Center session
- **WHEN** a session from `aws sso login` tries to assume `IceDepotAdmin`
- **THEN** AWS refuses it, and the same session can still assume `IceDepotUser`

#### Scenario: Old MFA sign-in
- **WHEN** an `aws login` session whose MFA sign-in was more than 12 hours ago tries to assume `IceDepotAdmin`
- **THEN** AWS refuses it, the same session can still assume `IceDepotUser`, and a new `aws login` with MFA reaches `IceDepotAdmin` again

#### Scenario: Everyday role does not need MFA
- **WHEN** the template's policies are read
- **THEN** the statements that allow `sts:AssumeRole` on `IceDepotUser` have no MFA condition

### Requirement: MFA step on the setup page
The setup page SHALL say that MFA is needed for the admin features (deleting from the archive and changing bucket settings), that the person signs in again with `aws login` after turning it on, and that the admin features need a sign-in with MFA in the last 12 hours, so the person runs `aws login` again before using them.

#### Scenario: MFA step
- **WHEN** the person reads the MFA step on the setup page
- **THEN** it says MFA is needed for deleting from the archive and changing bucket settings, to run `aws login` again after turning it on, and that admin needs a sign-in with MFA in the last 12 hours
