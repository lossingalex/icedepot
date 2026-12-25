# aws-sign-in Specification

## Purpose

Defines how IceDepot finds the person's AWS sign-in, shows who is signed in, and limits its own work to the least-privilege IceDepot roles, without ever handling long-term keys.

## Requirements

### Requirement: Session from the boto3 chain
IceDepot SHALL get AWS credentials only from the boto3 default credential chain, including `aws login` sessions, and SHALL never ask for, show, log or store an access key, secret key or session token.

#### Scenario: aws login session
- **WHEN** the person has signed in with `aws login`
- **THEN** IceDepot uses that session without asking for anything

#### Scenario: Secrets never shown
- **WHEN** any page, command output or log is produced
- **THEN** it contains no access key, secret key or session token

#### Scenario: Unreadable settings
- **WHEN** IceDepot's `config.toml` is not valid, or `AWS_PROFILE` names a profile that does not exist
- **THEN** IceDepot reports "not signed in" with one plain sentence on the cause, on the home page and in `icedepot status`, and shows no stack trace

### Requirement: Who is signed in
IceDepot SHALL call `sts:GetCallerIdentity` and show the account ID and the signed-in identity's name on the health page and in `icedepot status`.

#### Scenario: Signed in
- **WHEN** a session is found
- **THEN** the health page shows the account ID and the identity name

#### Scenario: Not signed in
- **WHEN** no session is found
- **THEN** the home page says so and links to the sign-in page and to the setup page, and no AWS call fails with a stack trace

### Requirement: Work through the IceDepot roles
After sign-in, IceDepot SHALL assume `IceDepotUser` for every bucket operation, and SHALL assume `IceDepotAdmin` only for setup and delete features. Role credentials SHALL live only in the server process memory. Every S3 call SHALL name the signed-in account as the expected bucket owner (`ExpectedBucketOwner`), so a bucket with IceDepot's name in another account is refused by S3.

#### Scenario: Bucket in another account
- **WHEN** IceDepot makes any S3 call through `IceDepotUser`
- **THEN** the request carries the signed-in account ID as the expected bucket owner

#### Scenario: Everyday work
- **WHEN** IceDepot checks the bucket
- **THEN** the calls are made with `IceDepotUser` credentials, not the sign-in session's own

#### Scenario: Role missing
- **WHEN** the role cannot be assumed because the setup stack is not deployed
- **THEN** the home page says the setup is not done yet and links to the setup page

### Requirement: Root banner
When the signed-in identity is the account root user, IceDepot SHALL show a banner that recommends signing in as the everyday IAM user from the setup stack, and SHALL do no bucket work with the root session.

#### Scenario: Root session
- **WHEN** the person is signed in as root
- **THEN** the banner is shown and the bucket health check is not run

### Requirement: Sign-in duration shown
When the signed-in identity is an IAM user, IceDepot SHALL read that user's sign-in duration (`iam:GetLoginProfile` on itself, with the sign-in session, not the role) and show it on the health page and in `icedepot status`: the set duration in days or hours, or "12 hours (AWS's default)" when none is set. When it cannot be read (not an IAM user, no right, an error), nothing about it is shown and nothing fails.

#### Scenario: 90 days
- **WHEN** the IceDepot user's sign-in duration is 7776000 seconds
- **THEN** `icedepot status` and the health page say the sign-in lasts up to 90 days, with no advice

#### Scenario: Cannot be read
- **WHEN** `GetLoginProfile` is refused, or the identity is not an IAM user
- **THEN** nothing about the sign-in duration is shown and the rest of the page and of `icedepot status` is unchanged

#### Scenario: Read with the sign-in session
- **WHEN** IceDepot reads the sign-in duration
- **THEN** it calls `iam:GetLoginProfile` with the sign-in session for the user name in the caller ARN, and never shows a secret

### Requirement: Advice for a short sign-in
When the sign-in duration is shorter than 7 days, the health page and `icedepot status` SHALL say how to make it longer: update the `icedepot` stack with the latest template and `SignInDays` 90, or set it in the IAM console as `docs/aws-access.md` explains, then run `aws login` again. A short duration SHALL NOT be a health problem and SHALL NOT change the exit code of `icedepot status`.

#### Scenario: Not set
- **WHEN** the user's login profile has no sign-in duration
- **THEN** both say the sign-in lasts 12 hours (AWS's default) and how to make it longer, and `icedepot status` still exits with status 0 when the bucket is healthy

### Requirement: MFA shown
When the signed-in identity is an IAM user, IceDepot SHALL read whether that user has an MFA device (`iam:ListMFADevices` on itself, with the sign-in session, not the role) and say so on the health page, the setup page and in `icedepot status`. When it cannot be read, nothing is claimed about it. MFA that is not on SHALL NOT be a health problem.

#### Scenario: No device yet
- **WHEN** the IceDepot user has no MFA device
- **THEN** the health page says MFA is not on yet, that deleting needs it, and links to the setup steps, and `icedepot status` still exits with status 0 when the bucket is healthy

#### Scenario: Refused
- **WHEN** `ListMFADevices` is refused
- **THEN** nothing about MFA is shown on the health page, and nothing fails

### Requirement: Sign in from the app
The page `/sign-in` SHALL offer a button that runs the AWS CLI's `aws login` in the background, so that only AWS's own page opens in the browser. It SHALL show how far the sign-in is, also without JavaScript, and at the end who is signed in, in which account and region, or what to do next. It SHALL also show the `aws login` command, for a terminal.

#### Scenario: Signing in
- **WHEN** the person chooses a region, presses the button and signs in on AWS's page
- **THEN** the page says who is signed in, and the overview and the health page ask AWS again

#### Scenario: Signed in as root
- **WHEN** the person signs in as the root user
- **THEN** the page says that IceDepot never uses it, and offers to sign in again

#### Scenario: Two tabs
- **WHEN** the button is pressed while a sign-in is under way
- **THEN** no second one starts, and the page shows the first one

#### Scenario: No browser opened
- **WHEN** AWS's page did not open by itself
- **THEN** the page offers a link to it, and never to an address that is not a sign-in page of AWS

### Requirement: The sign-in stays with AWS
IceDepot SHALL NOT ask for, see, store or log a password, a code or a key of the sign-in, and SHALL NOT log what the AWS CLI prints.

#### Scenario: Failed sign-in
- **WHEN** the AWS CLI ends with an error
- **THEN** IceDepot logs only its exit code

### Requirement: Region chosen before the sign-in
Before the sign-in, the page SHALL offer the AWS regions IceDepot knows, with the one it uses already chosen, or none chosen when none is known. The region SHALL be given to the AWS CLI, so it does not ask for one. Only a code of that list SHALL reach the command, as an argument of its own and never through a shell. After a sign-in that worked, a region other than the one in use SHALL be saved in IceDepot's settings.

#### Scenario: Known region
- **WHEN** IceDepot's settings or the AWS settings name `eu-west-3`
- **THEN** that region is already chosen in the list

#### Scenario: Profile that does not exist yet
- **WHEN** `AWS_PROFILE` names a profile that is not in the AWS settings
- **THEN** the page opens as usual, and the sign-in creates the profile

#### Scenario: Something else than a region
- **WHEN** the form sends a value that is not in the list
- **THEN** nothing is started, and the page asks to choose a region of the list

### Requirement: Never waiting for an answer nobody can give
The AWS CLI SHALL run with nothing to type into, with its automatic prompts and its offer to set up AI tools turned off. A question IceDepot does not know SHALL get no answer, which ends the command. The sign-in SHALL end by itself after 11 minutes, when the person cancels it, and when IceDepot stops; the command SHALL then not be left running.

#### Scenario: Unknown question
- **WHEN** a newer AWS CLI asks something else
- **THEN** the command ends without an answer, and the page says that the sign-in did not work and how to sign in from a terminal

#### Scenario: Slow answer
- **WHEN** the AWS CLI takes a while to save after the person answered its question
- **THEN** the question is not asked again, and a cancel does not stop it within 5 seconds

#### Scenario: Browser page closed
- **WHEN** the person closes AWS's page and presses **Cancel**
- **THEN** the command is stopped, the sign-in of before stays, and the page offers to try again

### Requirement: Other sign-ins are not replaced silently
The page SHALL say who the AWS profile of this computer is signed in as. When the person signs in as someone else, IceDepot SHALL name both and replace the old sign-in only when the person says so. When the profile, or the environment, holds access keys, or the profile uses Identity Center, a role, a web identity or a credential process, IceDepot SHALL NOT start the sign-in, SHALL change nothing, and SHALL say how to use a profile of its own.

#### Scenario: Another user
- **WHEN** the profile is signed in as one user, the person signs in as another and presses **Keep the old sign-in**
- **THEN** the profile stays with the first user, and the page says that nothing was changed

#### Scenario: Access keys
- **WHEN** the profile holds an access key
- **THEN** no command is started, and the page says so without showing any of it

### Requirement: Runs beside an upload
Signing in SHALL NOT stop, pause or change an upload, a sync or an audit under way: they go on with the sign-in they started with.

#### Scenario: Upload under way
- **WHEN** the person signs in while files are uploaded
- **THEN** the upload goes on

### Requirement: AWS CLI missing or too old
When the AWS CLI is not found, or is older than 2.32, the page SHALL say so, with the version found, and SHALL show how to install or update it on this system (macOS, Windows or Linux) with links and commands of AWS only. When there are several, the first one that is new enough SHALL be used. IceDepot SHALL NOT install it itself. A program in the current folder, or one that only a shell could start, SHALL NOT be taken for the AWS CLI.

#### Scenario: Missing on macOS
- **WHEN** the AWS CLI is not installed on a Mac
- **THEN** the page links to AWS's installer for macOS, and to check again

#### Scenario: Too old
- **WHEN** the AWS CLI is version 2.31
- **THEN** the page names that version and the one needed, and no sign-in is started

### Requirement: The sign-in can renew itself
A sign-in is renewed only in the region where it was made. AWS CLI 2.39 and newer note that region. With an older one, IceDepot SHALL sign in through the region of the AWS settings, when they name one of the list, and SHALL still save the chosen region as the archive's. When the AWS profile names no region, IceDepot SHALL renew the sign-in in the archive's region.

#### Scenario: Other region in the profile
- **WHEN** the AWS CLI is version 2.38, the profile names `us-east-1` and the person chooses `eu-west-3`
- **THEN** the sign-in is made in `us-east-1`, where it will be renewed, and the archive's region is `eu-west-3`

#### Scenario: Older AWS CLI
- **WHEN** the sign-in does not say in which region it was made, and the profile has no region
- **THEN** IceDepot renews it in the region of its own settings

### Requirement: Sign out from the app
The page `/sign-out` SHALL say who this computer is signed in as and what signing out changes, and SHALL offer a button that runs the AWS CLI's `aws logout` for the profile IceDepot uses, and for no other. The menu, the health page and the sign-in page SHALL lead to it while somebody is signed in, also when AWS cannot be reached. IceDepot SHALL say "signed out" only after it checked that the sign-in is gone from this computer.

#### Scenario: Signing out
- **WHEN** the person presses **Sign out**
- **THEN** the sign-in of the profile is removed from this computer, the page says so, and the overview, the health page and the menu say that nobody is signed in

#### Scenario: Another profile
- **WHEN** another AWS profile of the computer is signed in as another user
- **THEN** it stays signed in

#### Scenario: Same user in two profiles
- **WHEN** another profile is signed in as the same user, so that both share one sign-in
- **THEN** the page names that profile before the person signs out

#### Scenario: Not removed
- **WHEN** the sign-in is still on the computer after `aws logout`
- **THEN** the page says that signing out did not work, and shows the command for a terminal

#### Scenario: AWS CLI missing
- **WHEN** the AWS CLI is not found or is too old
- **THEN** nothing is stopped or changed, and the page shows how to install it

### Requirement: Following a sign-out
The page SHALL show how far the sign-out is, also without JavaScript. It SHALL also show the `aws logout` command, for a terminal. A sign-in and a sign-out SHALL NOT run at the same time.

#### Scenario: Signing in meanwhile
- **WHEN** the button to sign in is pressed in another tab while the person is being signed out
- **THEN** no sign-in starts, and the page of the sign-out is shown

#### Scenario: Going back
- **WHEN** the person signs in again and then opens the address of the earlier sign-out, or signs out and opens that of the earlier sign-in
- **THEN** the page says who is signed in now, not what was so then

#### Scenario: Two tabs
- **WHEN** **Sign out** is pressed in two tabs
- **THEN** one sign-out runs, and both tabs show it

### Requirement: Keys in memory end with the sign-out
After a sign-out, IceDepot SHALL make no request to AWS with credentials it got before, also in work that already runs, and SHALL NOT let a renewal under way save the sign-in again. While the sign-in is being removed, no page SHALL sign in with it.

#### Scenario: Preview after signing out
- **WHEN** the person signs out and opens a photo whose preview is not on this computer
- **THEN** no request goes to the bucket, and the page says that nobody is signed in

#### Scenario: Restored file downloading
- **WHEN** a download of restored files is under way
- **THEN** it ends at most with the file it is reading, and can go on after a new sign-in

#### Scenario: Answer from before
- **WHEN** a question to AWS from before the sign-out is answered after it
- **THEN** no page and no menu shows the person as signed in again

### Requirement: Work under way at a sign-out
Before signing out, the page SHALL say which work under way it stops. An upload SHALL be stopped as with **Stop**: it ends the current file, writes its records and gives the archive lock back, and the uploads that wait SHALL wait for the person. The delete of a folder SHALL be stopped after the group of files under way. A sync, an audit and the delete of one file SHALL be waited for. Reading folders on this computer SHALL go on.

#### Scenario: Upload under way
- **WHEN** the person signs out while a folder is uploaded
- **THEN** the upload stops after the current file, the lock is given back, and only then is the sign-in removed

#### Scenario: Delete under way
- **WHEN** the person signs out while an archived file is being deleted
- **THEN** the sign-in is removed after the delete ended and gave the lock back

#### Scenario: Folder that waits
- **WHEN** a second folder waits for its upload
- **THEN** it does not start by itself, neither now nor after the next sign-in

#### Scenario: Delete of a folder under way
- **WHEN** the person signs out while a folder of 1,000 files is deleted
- **THEN** no further group of files is started, the files that are left stay recorded as archived, and the sign-in is removed after the lock was given back

### Requirement: Work that takes too long at a sign-out
When the work under way has not ended after 60 seconds, IceDepot SHALL give back every archive lock it holds, cut the work short and sign out. The next archive run SHALL write the records that a cut upload could not write.

#### Scenario: Very large file
- **WHEN** the current file is not finished after 60 seconds
- **THEN** the upload is cut short, the lock is given back, and the sign-in is removed

#### Scenario: Records of a cut upload
- **WHEN** files were archived before the upload was cut, and the person signs in and archives again
- **THEN** the manifest of the first run is written too, and an audit finds nothing missing

### Requirement: What AWS still knows
The page SHALL say, before and after signing out, that this removes the sign-in from this computer only, that AWS is not told, and that a copy made earlier would work until the sign-in ends. It SHALL show how an administrator of the account ends the session at AWS, and how to tell the sessions apart.

#### Scenario: Lost trust in a computer
- **WHEN** the person opens the part about AWS
- **THEN** it shows AWS's commands with the signed-in user filled in, and a link to AWS's page about sessions

### Requirement: Sign-ins IceDepot did not make
When the profile or the environment holds access keys, or the profile uses Identity Center, a role, a web identity or a credential process, the page SHALL offer no button, SHALL change nothing, and SHALL say which kind it is.

#### Scenario: Access keys
- **WHEN** the profile holds an access key
- **THEN** no command is started, and the page says so without showing any of it

### Requirement: A connection that ends at any moment
When the line to AWS ends or AWS does not answer in time at any step of the sign-in, or the answer is not one of AWS (such as the page of a hotel network), IceDepot SHALL report that AWS cannot be reached. No page SHALL answer with a bare error for it, and no command SHALL print a stack trace.

#### Scenario: Line lost while asking for the role
- **WHEN** the identity was read and the connection is closed while the role is asked for
- **THEN** the pages and `icedepot status` say that AWS cannot be reached

#### Scenario: Hotel network
- **WHEN** the network answers with its own web page instead of AWS
- **THEN** IceDepot says that AWS cannot be reached
