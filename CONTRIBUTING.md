# Contributing

Thanks for helping improve PENALTE Matrix Stack. This guide covers reporting problems and proposing changes.

## Reporting problems

- **Security issues:** follow the [security policy](SECURITY.md). Do not open a public issue.
- **Bugs:** open an issue with the bug report form. Include the image versions, how you deploy them, and the relevant container logs.
- **Upstream bugs:** report problems in Synapse, MAS, Element, LiveKit or lk-jwt-service to that project, unless they come from how these images configure or package it.

Before you share logs or files from `config-effective/`, remove tokens, passwords, keys and personal data.

## Proposing changes

Open an issue before a large change, so we can agree on the approach first. Small fixes can go straight to a pull request.

1. Fork the repository and create a branch from `main`.
2. Make the change. Keep each pull request to one topic.
3. Run the checks in [Development](docs/development.md#test): the template check and the smoke test against images you built locally.
4. Update the documentation and add an entry under **Unreleased** in [CHANGELOG.md](CHANGELOG.md) for anything users notice.
5. Open the pull request and describe what changed and how you tested it.

## Conventions

- **Python** uses the standard library and PyYAML only, which both images already include. Startup code validates settings and stops with a message that names the setting to fix.
- **Shell scripts** use `set -euo pipefail` and pass ShellCheck at warning level.
- **Dockerfiles** pin every base image and download by digest or checksum.
- **Component versions** follow the [ESS Community component set](https://github.com/element-hq/ess-helm). Version bumps outside it need a reason in the pull request.
- **Documentation** is short and task-focused. Use `example.org` names in examples.
- **Commit messages** start with a short imperative summary, such as "Add TURN TLS support to matrix-rtc".

## License

By contributing, you agree that your contributions are licensed under [AGPL-3.0-only](LICENSE), the project's license.
