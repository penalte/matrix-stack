# Security policy

## Supported versions

Only the latest release receives security fixes. Upgrade both images together to keep them on the same version.

## Reporting a vulnerability

Report vulnerabilities in this project's images, configuration or scripts privately through [GitHub's private vulnerability reporting](https://github.com/penalte/matrix-stack/security/advisories/new). Do not open a public issue.

Include the affected version, your deployment layout, steps to reproduce and the impact you expect. Redact tokens, secrets and personal data from logs and configuration previews before sending them.

## Upstream components

A vulnerability in Synapse, Matrix Authentication Service, Element Web, Ketesa, Element Admin, LiveKit, lk-jwt-service or PostgreSQL belongs to that project. Report it under its own security policy. If it affects how this project configures or packages the component, also report it here.

## Deployment security

The [security model](docs/deployment.md#security-model) describes what each host holds, what the call tokens allow and how to rotate them.
