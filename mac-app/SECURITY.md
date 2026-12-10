# Security

## What this app is allowed to do

It asks for **Screen Recording** (to grab the screen) and talks to the goggles over **USB**. It opens no
network connections. On the goggles it enables the manufacturer's service mode (root over ADB), relaxes
SELinux while streaming, and copies a receiver to `/vendor/natartos` – all through unmodified upstream code.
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

`scripts/build_app.sh` checks every shipped upstream file against `upstream.sha256` and every receiver file
against upstream's own `SHA256SUMS.txt`, and stops on a mismatch.
