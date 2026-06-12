# Duplicate Detection Test Repository

A small Python repository created to validate duplicate-code detection behavior in a controlled environment.

## Purpose

This repository exists to test whether a duplicate-code scanner can correctly distinguish between:
- exact duplicate functions,
- near-duplicate logic,
- and helper-based implementations that should not always be grouped as exact matches.

It was built as a validation target for the main Repo Dedupe Tool project.

## What this repository contains

The codebase includes a few intentionally simple modules with repeated logic:

- billing functions with duplicated total-calculation logic,
- shipping functions with duplicated fee-calculation logic,
- and a helper-based variant used to test near-duplicate classification.

## Expected detection behavior

A well-functioning duplicate scanner should identify:

- one exact duplicate cluster for the billing functions,
- one exact duplicate cluster for the shipping functions,
- and a weaker near-duplicate relationship between the helper-based billing function and the shared utility logic.

This makes the repository useful for verifying clustering quality, threshold handling, and duplicate classification rules.

## Why this repo is useful

Because the code is small and intentionally designed, it provides a fast way to confirm whether scanner changes actually improve results. It is especially useful for testing:
- minimum-line thresholds,
- exact-match normalization,
- near-duplicate clustering behavior,
- and false-positive control.

## Skills demonstrated by the test repo

- Test fixture design
- Controlled validation of static-analysis behavior
- Refactor verification
- Edge-case construction for duplicate detection workflows