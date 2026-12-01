# MESC Hacker 1.2.20

Install from the repository root with `uv sync --locked`, then start
`uv run --locked mesc-hacker --viewer-only`.

See the maintained [root README](../README.md) for control mode, optional isolated
binary-reader setup, testing and local Windows builds. No bundled wheel or
prebuilt EXE is required for source installation.

This directory remains an independent uv project for existing Windows build
scripts. Its GUI package is installed as an editable dependency by the root
project, so both source layouts use the same code.