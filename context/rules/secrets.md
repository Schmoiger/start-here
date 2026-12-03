---
description: Secrets location constraints and forbidden handling patterns
globs: ["**/*.py", "**/*.ts", "**/*.js"]
alwaysApply: false
---

# Secrets Invariants

**Applies to**: All code handling credentials, API keys, or sensitive data

---

## 1. Location Matrix

Secrets MUST be placed in the designated locations:

| Secret Type | Location | Format |
|-------------|----------|--------|
| API credentials | `/secrets/*.json`, environment variable, or gitignored local `.env` | JSON file or `KEY=value` |
| Database passwords | Environment variable or gitignored local `.env` | `SUPABASE_DB_PASSWORD` |
| Service accounts | `/secrets/*.json` | JSON file |
| Local workstation keys | Gitignored root `.env` (seeded from `.env.template`, loaded via `direnv` or Python `.env` loader) | `KEY=value` (untracked) |

Committed `.env.template` files MUST contain only empty placeholder values (for example `OPENROUTER_API_KEY=""`) and MUST NOT contain real credentials.

---

## 2. Forbidden Actions

- **NEVER** track or stage `.env` files (or `*.env`) with git (`git add -f .env` or committed `.env`)
- **NEVER** create `.env` files with credentials outside gitignored local workstation paths
- **NEVER** populate `.env.template` (or `.env.example`) with real credentials or API keys
- **NEVER** hardcode secrets in source code
- **NEVER** copy secrets to multiple locations
- **NEVER** commit secrets to git (already in `.gitignore`)
