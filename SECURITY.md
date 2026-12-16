# Security policy

## Reporting a vulnerability

Please report security problems **privately**, through GitHub's private vulnerability reporting:
[Report a vulnerability](https://github.com/lossingalex/icedepot/security/advisories/new).

- **Never open a public issue** for a security problem.
- **Never include AWS secrets**, access keys, session tokens or real bucket names in a report. Redact paths that contain personal names.

You should get a first answer within 7 days. Once a fix is released, the advisory is published with credit to the reporter, unless you prefer to stay anonymous.

## Supported versions

IceDepot is pre-alpha. Only the latest release receives security fixes.

| Version | Supported |
|---|---|
| Latest release | Yes |
| Older releases | No |

## Scope

Of special interest: anything that could delete or overwrite archived files, touch local files, leak AWS credentials, or make the local web interface reachable by other machines or websites.
