# Security

## What this app is allowed to do

It asks for **Screen Recording** (to grab the screen) and talks to the goggles over **USB**. It opens no
network connections. On the goggles it enables the manufacturer's service mode (root over ADB), relaxes
SELinux while streaming, and copies a receiver to `/vendor/natartos` – all through the core of this repository (`orchestrator/`).
The README describes this in full.

## Reporting a vulnerability

Please do not open a public issue for a security problem. Use GitHub's **private vulnerability reporting**
on this repository (Security → Report a vulnerability). You can expect a first answer within a week.

Problems in how the goggles are driven (service mode, receiver, bridge) belong to
[Shramko Goggles Link](https://github.com/AndriiShramko/shramko-goggles-link/security); please report them
there.

## Supported versions

Only the latest version on the default branch.

## Verifying a build

`scripts/build_app.sh` checks every receiver file against `goggles-mods/dist/SHA256SUMS.txt`, before and after
copying it into the app, and stops on a mismatch.
