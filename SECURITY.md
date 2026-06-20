# Security Policy

## Supported Release

The current `main` branch is the supported development release. Security fixes are applied there before a versioned release process exists.

## Reporting A Vulnerability

Do not open a public issue for a suspected vulnerability. Use GitHub private vulnerability reporting when it is enabled for the repository. Until that repository setting is enabled, contact the repository owner privately through GitHub.

Do not expose the development dashboard to a network. It is intentionally loopback-only. Internet-facing deployment requires the documented Linux-host configuration, HTTPS, GitHub OAuth, an allowlist, and secrets outside the repository.
