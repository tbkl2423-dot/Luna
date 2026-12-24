# Security Policy

## Supported Versions

Security fixes are applied to the latest release of Sona (`1.0.x`).

## Reporting a Vulnerability

Please **do not** open a public GitHub issue for security vulnerabilities involving authentication handling, credential storage, installer integrity, or remote endpoints.

Instead, report vulnerabilities privately through GitHub's **Security → Advisories → Report a vulnerability** flow on the repository (or contact the maintainers privately) with:

- Affected Sona version and Windows build
- Clear reproduction steps or proof of concept
- Potential impact and suggested remediation (if known)

Never include real Google cookies, session tokens, private webhook URLs, or personal account data in reports or logs.

## Security & Integrity Notes

- **Credentials:** Account credentials are stored via OS secure storage (`flutter_secure_storage`) and are never sent to third-party endpoints.
- **Updates:** In-app updates download installers strictly over HTTPS from configured GitHub Releases URLs, verify PE headers and file size, and validate SHA-256 digests when present.
- **Feedback:** In-app feedback transmits only the selected category, message text, optional contact field, app version, and OS label — never cookies, tokens, account data, or listening history.
