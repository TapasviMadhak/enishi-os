# Security Policy

## Reporting a Vulnerability

Enishi OS is an open-source project maintained in my free time, and security issues — especially anything affecting privileged helpers like `/usr/local/bin/desktop-admin` or `/etc/sudoers.d/50-desktop-admin` — are taken seriously.

If you discover a security vulnerability, please **do not** open a public GitHub issue with exploit details. Instead:

1. Use **GitHub Private Vulnerability Reporting** on the repository's **Security → Advisories** tab (`https://github.com/TapasviMadhak/enishi-os/security/advisories/new`), or
2. Reach out directly via [tapasvimadhak.works](https://tapasvimadhak.works).

Please include:
- A clear description of the issue and affected files/components
- Steps to reproduce or a minimal proof of concept
- Any suggested fix or mitigation (if you have one)

## Scope

In scope for Enishi OS:
- Privileged scripts and sudoers rules under `desktop/system/`
- Desktop applications and helper scripts under `desktop/home/`
- Installer and ISO build scripts under `install.sh`, `desktop/enishi-setup`, and `iso/`

For vulnerabilities in upstream packages (Linux kernel, Hyprland, CachyOS packages, Wine/Proton, GTK, etc.), please report them to the respective upstream project.

## Supported Versions

Security fixes are applied to the `main` branch and included in the latest ISO release.
