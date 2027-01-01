# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Overview

A Home Assistant custom integration (domain `trakt_tv`, distributed through HACS) that exposes Trakt data as sensors. Sensor attributes are shaped for the [Upcoming Media Card](https://github.com/custom-cards/upcoming-media-card).

## Standards

- Keep code clear for human
- Type hints required on all functions
- Use conventional commit for PR title and commits
- When you find a unrelated issue then open an issue in GitHub otherwise fix it
- Categorize GitHub issues with labels (`bug`, `enhancement`...), never with issue types

## Commands

```bash
pip install -r requirements.txt
make format
make check
make test
```
