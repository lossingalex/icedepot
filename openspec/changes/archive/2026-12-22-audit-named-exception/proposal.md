# Proposal

## Why

A new advisory for Pillow (CVE-2026-137940, GHSA-rr9w-vmjp-9cg9) fails the dependency audit on every pull request, and Pillow has no fixed version. It is a crash in the ImageMath module when it divides pixels by -1. IceDepot never imports that module. Older Pillow versions have many more known problems.

## What Changes

- The audit lets this one advisory through. The maintainer allowed it on 2026-12-22. The exception is removed as soon as a fixed Pillow is out.
- The spec says when an exception is allowed at all.

## Capabilities

### Modified Capabilities

- `quality-checks`: a named exception to the dependency audit.

## Impact

- `.github/workflows/ci.yml` only. Every other advisory still fails CI.
