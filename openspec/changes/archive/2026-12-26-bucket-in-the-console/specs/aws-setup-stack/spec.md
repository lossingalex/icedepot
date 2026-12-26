## ADDED Requirements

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

## MODIFIED Requirements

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
