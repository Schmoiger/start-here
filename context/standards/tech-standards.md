# Technology Standards

---

## Overview

This document defines the preferred technology stack, platform choices, and architectural tool decisions. Projects follow these choices unless an ADR documents a compelling reason to deviate.

---

## Architecture Preferences

### Monorepo Structure

- **Workspace Management**: Root `package.json` `workspaces` array must list all Node.js packages explicitly (no wildcards such as `backend/*`), preventing accidental inclusion of incomplete or Python packages.

### Deployment Strategy

- **Backend**: Cloud Run Functions Gen 2 direct source deployment (preferred)
- **Frontend**: Firebase Hosting (preferred)
- **Mobile**: Native iOS (Swift), Android (Kotlin — future)

### Networking

- **Frontend**: Accepts public traffic
- **Backend**: Internal-only (Google Cloud VPC or equivalent)
- **Data Flow**: APIs → Backend → Frontend/Mobile → Users

---

## Preferred Technology Stack

### Backend Services

- **Platform**: Cloud Run Functions Gen 2 (Google Cloud)
- **Language & Runtime**: Python (managed with `uv` and a `.python-version` file per project; never bare `python` or `pip`)
- **Framework**: FastAPI
- **Databases**: Cloud SQL (PostgreSQL 18) with `pgvector` (future), BigQuery
- **Secrets**: Google Cloud Secret Manager (environment variables only; see [secrets.md](../rules/secrets.md))
- **Migrations**: Alembic (pre-deployment) or Supabase MCP (for Supabase-backed projects)

### Database Migrations

- **Supabase Projects**: Apply migrations directly to the cloud-hosted Supabase project via Supabase MCP (`supabase-operations.md`), using credentials in `secrets/supabase.json`. Do **not** use Docker-based local Supabase (`supabase start`, `supabase db push`) or direct `psql` connections.
- **Other PostgreSQL Projects (Alembic)**:
  - **Phase strategy**: Prototype (manual SQL / rebuild) → Development (Alembic tracking) → Pre-deployment (Alembic required).
  - **Invariants**: Never edit applied migrations; test `downgrade` before deploying `upgrade`; prefer DDL transactions; separate data migrations from schema migrations.

### Frontend Applications

- **Platform**: Firebase Hosting (with rewrite rules)
- **Language & Frameworks**: TypeScript, React (Next.js or Vite), TailwindCSS
- **State & Data Fetching**: Redux Toolkit, React Query
- **UI Components**: DaisyUI + custom components, TailwindCSS

### Authentication Architecture

- **Provider**: Firebase Authentication (Google Sign-In primary; upgrade to Identity Platform for multi-tenancy, SAML/OIDC federation, or blocking functions).
- **User Auth Flow**: Frontend signs in via Firebase Auth SDK → attaches short-lived ID token (1 hour default, auto-refreshed) to API requests → Backend verifies signature and expiry via Firebase Admin SDK and extracts claims.
- **Service-to-Service Auth**: GCP Workload Identity (OIDC tokens from metadata server with target service URL as audience). Prefer platform identity over shared secrets.

### Mobile Applications

- **Platforms & Languages**: iOS (Swift; primary target iPhone 16 / iOS 18.1, supported iOS 17.0+), Android (Kotlin — planned). See [tech-mobile-standards.md](tech-mobile-standards.md) for mobile-specific details.

### Monorepo Tools

| Concern | Tooling Choice |
| :--- | :--- |
| **Package Managers** | Yarn workspaces (Node.js/TypeScript — never `npm`), `uv` (Python — never `pip`/`poetry`), Swift Package Manager / Xcode (iOS) |
| **Build & Execution** | `tsx`, `tsc` (TypeScript); `uv run` (Python); Xcode (iOS) |
| **Linting & Formatting** | Biome (TypeScript/JavaScript), Ruff + mypy/pyright or Black + isort (Python), SwiftLint + SwiftFormat (Swift) |
| **Documentation** | Mermaid |

### Testing Tools

- **Unit Testing**: Vitest (Frontend TypeScript), Pytest (Backend Python), XCTest (iOS Swift)
- **API Integration**: FastAPI `TestClient` (Backend), Vitest + `fetch` (Frontend)
- **Component Integration**: Testing Library (`@testing-library/react`, `@testing-library/user-event` in `jsdom`)
- **UI E2E**: Puppeteer (`puppeteer-core` via Chrome DevTools Protocol with screenshot evidence; never full `puppeteer`, `playwright`, or `cypress`)

### Sys1 Decision Engine Adapters

The System-One (`Sys1`) harness decision engine lives under `context/scripts/decisions/` (provider adapters in `providers/`, co-located rubrics in `gates/*-rubric.yaml`).

- **SDK Dependencies** (managed in root `pyproject.toml` via `uv add`): `openai>=1.0.0` (`OpenRouterProvider`, `TypeSafeProvider`, `LocalProvider`), `httpx>=0.27.0` (bounded pre-flight probes), `pyyaml>=6.0` (`models.yaml` and `*-rubric.yaml`), plus `NoopProvider` (zero network I/O).
- **Configuration LUT**: Provider endpoints, `model-slug`, `api-key-env`, gate thresholds, and `Sys0` protected-path globs live under `tiers.decision` in `context/models.yaml` (mirrored by `DEFAULT_DECISION_LUT` in `context/scripts/decisions/config.py`).
- **Naming Conventions**: `snake_case` for Python modules/identifiers; `kebab-case` for config/rubric keys, rubric filenames (`*-rubric.yaml`), `.agent-targets` keys, CLI flags, and action values (`short-circuit`, `escalate-ide`, `advisory-warn`).

---

## Static Analysis & Code Quality

- **Pre-commit Enforcement**: Project `.pre-commit-config.yaml` (Python) and `.husky/pre-commit` with Biome (TypeScript/JavaScript).
- **Type Checking**: Strict mode enabled (`strict: true` in TypeScript `tsconfig.json`; `--strict` in mypy / strict pyright for Python).
- **Test Coverage**: Phase-based thresholds (90% prototype, 94% development, 97% pre-deployment); see [testing-standards.md](testing-standards.md).
- **Linting**: Zero tolerance — all auto-fixable issues resolved before commit.

---

## Preferred Repository Structure

```
{monorepo-root}/
├── artefacts/                  # System-wide outputs (specs, contracts, shared)
│   ├── product/                # Requirements, user stories
│   ├── architecture/           # System architecture, design decisions
│   ├── api/                    # OpenAPI specs, API contracts
│   ├── design/                 # UI/UX designs, component specs
│   ├── build/                  # Build artefacts, tasks, reviews
│   ├── test-results/           # System-wide test results, dashboard
│   └── shared/                 # Cross-service resources (handoffs, fixtures, mocks)
├── backend/                    # Backend services
│   ├── {service-name}/         # Example: API service (Python, FastAPI)
│   │   ├── artefacts/          # Service-specific outputs (tasks, bugs, test-results)
│   │   ├── src/
│   │   └── tests/
│   └── {service-name}/         # Example: Background worker (TypeScript)
├── context/                    # Shared context (standards, rules, agents, MCP)
│   ├── agents/                 # Agent definitions
│   ├── mcp/                    # Model Context Protocol configs
│   ├── rules/                  # Development rules
│   ├── standards/              # Development standards
│   └── templates/              # Document templates
├── frontend/                   # Web applications
│   ├── {app-name}/            # Example: Admin dashboard (Next.js)
│   │   ├── artefacts/          # App-specific outputs
│   │   └── src/
│   └── {app-name}/             # Example: User interface (Vite + React)
├── mobile/                     # Mobile applications
│   └── {app-name}/             # Example: iOS Swift application
│       └── artefacts/          # App-specific outputs
├── packages/                   # Shared packages
│   ├── {package-name}/        # Example: Authentication package
│   ├── {package-name}/        # Example: Design system components
│   └── {package-name}/        # Example: Shared TypeScript types
└── workflows/                  # CI/CD and other workflows
    ├── {workflow-name}/        # Example: Build workflows
    └── {workflow-name}/        # Example: Data processing pipelines
```

---

## Monitoring & Observability

- **Logging**: GCP Cloud Logging (structured JSON with correlation IDs; see [coding-standards.md §Logging Standards](coding-standards.md#logging-standards) and [security-standards.md §Logging & Monitoring as Security](security-standards.md#logging--monitoring-as-security)).
- **Metrics**: Cloud Monitoring (Backend & Infrastructure), Google Analytics 4 (Frontend), Firebase Analytics (Mobile).
- **Error Tracking**: Sentry (Frontend), GCP Error Reporting (Backend), Firebase Crashlytics (Mobile), PagerDuty / Opsgenie (alerting).
- **Feature Flags**:
  - **Prototype / Development**: Environment variables (simple on/off).
  - **Pre-deployment**: Firebase Remote Config (remote targeting).
  - **Cleanup Policy**: Remove flag code within 30 days of 100% rollout and track flag lifecycle in a ticket.

---

## Key Decision Records

- **Platform Choices**: Firebase (Auth, Hosting, Remote Config, Crashlytics), Google Cloud (Cloud Run Functions Gen 2, Cloud SQL, Secret Manager, Cloud Logging/Monitoring), Swift (native iOS).
- **Architecture Principles**: Guided by [LESS-Engineering-Principles.md](LESS-Engineering-Principles.md) — serverless-first, library-first, lean and token-efficient, mobile-first, offline-capable, privacy-by-design.

---

## Related Standards

- [workflow-standards.md](workflow-standards.md) — Development processes, quality gates, and pipelines
- [coding-standards.md](coding-standards.md) — Coding patterns, naming conventions, and logging format
- [testing-standards.md](testing-standards.md) — Testing methodology, TDD cycle, and coverage requirements
- [build-standards.md](build-standards.md) — CI/CD configuration and deployment pipelines
- [12-factor-principles.md](12-factor-principles.md) — 12-Factor SaaS application principles
- [security-standards.md](security-standards.md) — Security principles, auth boundaries, and secret handling
