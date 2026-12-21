---
description: Secrets location constraints and forbidden handling patterns
globs: ["**/*.py", "**/*.ts", "**/*.js"]
alwaysApply: false
---

# Secrets Invariants

**Applies to**: All code handling credentials, API keys, or sensitive data

---

## 1. Location Matrix

Secrets MUST follow 12-factor environment injection and be placed in the designated locations:

| Secret Type | Location | Format |
|-------------|----------|--------|
| Local workstation secrets (API keys, DB URIs) | Gitignored root `.env` exclusively (seeded from empty `.env.template`, loaded via `direnv`, `pydantic-settings`, or `Zod`) | `KEY=value` (untracked) |
| Cloud runtime secrets (API keys, DB passwords/URIs) | Cloud Secret Manager exclusively, injected into containers as environment variables (e.g. Cloud Run `--set-secrets`) | Managed secret → env var |
| Cloud service identity | Platform Workload Identity / IAM (attached service accounts or OIDC federation) | Ephemeral identity tokens (no key files) |

Static service-account JSON key files (`/secrets/*.json`, `secrets/` files, and `load-secrets.sh` wrappers) are **forbidden** in new designs. Committed `.env.template` files MUST contain only empty placeholder values (for example `OPENROUTER_API_KEY=""` or `DATABASE_URL=""`) and MUST NOT contain real credentials.

---

## 2. Forbidden Actions

- **NEVER** track or stage `.env` files (or `*.env`) with git (`git add -f .env` or committed `.env`)
- **NEVER** create `.env` files with credentials outside gitignored local workstation paths
- **NEVER** populate `.env.template` (or `.env.example`) with real credentials or API keys
- **NEVER** store static service-account JSON keys (`/secrets/*.json`) or `secrets/` credential files in new designs
- **NEVER** hardcode secrets or embedded database passwords in source code, config, or scripts
- **NEVER** copy secrets to multiple locations
- **NEVER** commit secrets to git (already in `.gitignore`)
