# Security Policy

## Supported versions

| Version | Supported |
|---|---|
| Latest `0.1.x` | Yes |
| Older versions | No |

## Reporting a vulnerability

Please use GitHub's private vulnerability reporting for this repository. Do not open a public issue for suspected command execution, path traversal, credential exposure, parser denial of service, or dependency vulnerabilities.

Include affected version, operating system, minimal reproduction, impact, and any proposed mitigation. You should receive acknowledgement within seven days.

## Threat model

SchemaHandshake treats repositories, Python, SQL, JSON snapshots, paths, and database metadata as untrusted.

Security invariants:

- scanned Python is parsed and never imported or evaluated;
- input SQL is parsed and never executed;
- the core workflow performs no network requests;
- file counts and sizes are bounded;
- output writes use temporary files and atomic replacement;
- live PostgreSQL capture accepts only PostgreSQL URLs and starts a read-only transaction;
- database URLs and credentials are not serialized to snapshots, reports, or history.

SchemaHandshake is not a sandbox for third-party Python or SQL engines. If a parser vulnerability is suspected, stop scanning the malicious input and report it privately.

