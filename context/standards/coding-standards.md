# Coding Standards

**Languages**: Python (backend), TypeScript (frontend)

---

## File Organisation

```
backend/{service-name}/
├── main.py              # FastAPI app entry point
├── config.py            # Configuration classes
├── models.py            # Pydantic/SQLAlchemy models
├── routes/              # API route handlers
├── services/            # Business logic
├── schemas/             # Pydantic schemas
└── tests/               # Test directory

frontend/
├── app/                 # Next.js app router
├── components/          # Reusable components
├── hooks/               # Custom React hooks
├── lib/                # Utilities, API clients
├── types/               # TypeScript definitions
└── tests/               # Test directory
```

---

## Naming Conventions

| Case | Use For |
| :--- | :--- |
| `PascalCase` | Components, classes, types, interfaces |
| `kebab-case` | Directories, frontend files |
| `snake_case` | Python modules, functions, variables |
| `camelCase` | TypeScript variables, functions, hooks (`use*`), event handlers (`handle*`), props |
| `UPPERCASE` | Environment variables, constants |
| `is` / `has` / `can` / `should` | Boolean variables and predicates |

---

## Component Structure

- **Single responsibility**: Each module or component owns one clear responsibility; if it cannot be named concisely, split it.
- **Backend service boundaries**: Inject service dependencies into route handlers, keep business logic in service modules, and translate domain errors into HTTP responses at the API edge.
- **Frontend component order**: Declare hooks before conditionals, extract event handlers as named functions, and use early returns for loading/empty/error states.
- **Import order**: Standard library / framework imports → third-party packages → internal absolute-path imports → type-only imports.

---

## Error Handling & Safe Failure

**Principle**: Errors must fail closed, loudly, and recoverably — without leaking secrets, stack traces, or internal structure.

| Principle | What This Means |
| :--- | :--- |
| **Log richly, return boring** | Log full context for developers (stack trace, user ID, request ID), but return sanitised user-facing messages |
| **Catch at boundaries** | One error translator at API edge, not scattered `try/catch` everywhere |
| **Fail closed** | If auth fails, validation fails, or anything unexpected happens — deny access, don't fall through |
| **Make failure observable** | Every error gets logged with correlation ID for diagnosis |

- **Error responses must include**: machine-readable error code, sanitised user message, correlation ID, and timestamp.
- **Never return**: Stack traces, database errors, internal paths, or schema details.
- See [security-standards.md §Safe Failure](security-standards.md#safe-failure) for security-specific concerns.

---

## Security

See standards for security implementation:
- [tech-standards.md §Authentication Architecture](tech-standards.md#authentication-architecture) — Managed identity provider, workload identity, token flows
- [security-standards.md](security-standards.md) — Input validation, API security, data protection, safe failure principles

---

## Lean Code (Token-Efficient by Design)

Lean code and token-efficient code are the same thing: eliminate waste so both humans and LLMs can read, understand, and modify code with minimum effort.

- **Every line must earn its place**: No dead code, commented-out blocks, unused imports, speculative features (YAGNI), premature abstractions (three similar lines beat a premature helper), or forwarding-only wrappers.
- **Keep modules small and focused**: One responsibility per module, flat structure over deep nesting, small files.
- **Prefer established packages** (see Library-first in [tech-standards.md](tech-standards.md)): Use well-maintained libraries over custom implementations.
- **Minimise indirection**: Avoid patterns that exist only to satisfy a pattern (factories for one type, interfaces for one implementation); inline short functions used once.
- **Apply to documentation too** (see [doc-standards.md](doc-standards.md)): Comments explain *why*, never *what*; docstrings on public APIs only.

---

## Performance Patterns

- **Frontend**: Lazy-load non-critical routes/components and memoise genuinely expensive computations or callbacks.
- **Backend**: Run independent I/O operations concurrently rather than sequentially.

---

## Logging Standards

- **Format**: Structured JSON logging with consistent fields (`event`, `timestamp`, `correlationId`, and context such as `user_id` or `request_id`).
- **What to log**: See [security-standards.md §Logging & Monitoring as Security](security-standards.md#logging--monitoring-as-security) for required security events and prohibited fields (passwords, tokens, PII).
- **Tools**: See [tech-standards.md §Monitoring & Observability](tech-standards.md#monitoring--observability) for platform choices.

---

## Code Quality Requirements

- **TypeScript**: Enable strict compiler options (`strict`, `noImplicitAny`, `strictNullChecks`) and avoid unchecked `as Type` casts on external data.
- **Python**: Annotate all function parameters and return types; document public APIs with concise docstrings.
- **Linting & Formatting**: Auto-fix all linter and formatter issues (Biome for TypeScript, Ruff/Black/isort for Python) before committing.
- **Commit Protocol**: Follow [workspace-conventions.md §2 Git Commits & Pull Requests](../rules/workspace-conventions.md#2-git-commits--pull-requests) and [commit-message-template.md](../templates/commit-message-template.md).

---

## Framework-Specific Best Practices

### React / Next.js / TypeScript

- **Architecture**: Functional, declarative, component-driven; App Router with Server Components by default (`'use client'` only for events, browser APIs, state, or client libraries).
- **State Management**: Local (`useState`, `useReducer`), shared (`useContext`), global (Redux Toolkit `createSlice`).
- **Styling & UI**: Tailwind CSS (mobile-first, dark mode via CSS variables, WCAG contrast) and DaisyUI semantic classes (`btn`, `card`, `modal`) — never duplicate DaisyUI components or override with `!important`.
- **Quality**: Zod for validation ([security-standards.md §Input Validation](security-standards.md#input-validation)), Vitest + Testing Library, Error Boundaries with Sentry, semantic HTML with ARIA and keyboard navigation.

### SwiftUI / iOS

- **Architecture**: MVVM with SwiftUI; prefer `struct` over `class`; organise into `Features/`, `Core/`, `UI/`, `Resources/`.
- **Patterns**: `async/await` for concurrency, `@Published` / `@StateObject` for state, `Result` for errors, SwiftUI first with SF Symbols.
- **Quality**: Profile with Instruments, XCTest + XCUITest, dark mode + Dynamic Type, Keychain for secrets, certificate pinning.

### React Native for Web

- **Shared Code**: Shared UI in `packages/shared-ui/` using React Native primitives with platform-specific overrides (`.ios.tsx`, `.android.tsx`, `.web.tsx`), shared Redux store and TypeScript base config, and separate build pipelines.

---

## API Design Standards

### RESTful Principles

- **Resource-based URLs**: Use plural resource nouns and path IDs (`/portfolios/{id}`), never action verbs (`/getPortfolio`).
- **HTTP Verbs**: `GET` (idempotent read), `POST` (create), `PUT` (idempotent full replace), `PATCH` (partial update), `DELETE` (idempotent remove).
- **Status Codes**: `200`, `201`, `204` for success; `400`, `401`, `403`, `404`, `409`, `422` for client/validation errors; `500`, `503` for server errors.

### Pagination, Versioning & Envelopes

- **Pagination**: Support `page` + `limit` (offset) or `cursor` + `limit` (preferred for large datasets); return a `data` array and `pagination` metadata (`page`, `limit`, `total`, `hasNext`, `nextCursor`).
- **Versioning**: Prefer URL versioning (`/v1/...`) or `Accept` header versioning; maintain previous versions for 6 months after a new release.
- **Envelopes**: Return success payloads as `{ data, meta: { timestamp } }` and errors as `{ error: { code, message, correlationId, timestamp } }` (see [§Error Handling & Safe Failure](#error-handling--safe-failure)).

---

## Deployment Safety

### Python
<!-- applyTo: "**/*.py" -->
<!-- excludeAgent: "cloud-agent" -->
- **Shared Mutable State**: Flag mutable default arguments (e.g., `def fn(items=[])`), which persist across requests in web servers and leak user data or state.
- **Resource & Connection Exhaustion**: Flag database connections, files, or network sessions not opened within a `with` context manager.
- **Silent Failures**: Flag bare `except:` or `except Exception: pass` blocks that swallow critical production errors.
- **Asyncio Pitfalls**: Flag unclosed tasks, missing exception handling on `asyncio.create_task` (fire-and-forget without error tracking), and missing `await` on coroutines.

### TypeScript & React
<!-- applyTo: "**/*.{ts,tsx}" -->
<!-- excludeAgent: "cloud-agent" -->
- **Infinite Render Loops**: Flag `useEffect`, `useMemo`, or `useCallback` hooks with unstable object/array literals or missing dependencies that trigger infinite re-renders.
- **State Mutation**: Flag direct mutations of state or props (e.g., `state.items.push()`), which break React change detection and cause desynchronized UI state.
- **SSR & Hydration Breakages**: In Next.js App Router, flag browser APIs (`window`, `localStorage`, `document`) used in Server Components without `"use client"` or without `useEffect`/dynamic import guards.
- **Unsafe Type Casts on External Data**: Flag unchecked `as Type` assertions on unvalidated API responses or external payloads that could trigger runtime `TypeError: cannot read property of undefined`.
- **Resource Leaks**: Verify cleanup handlers exist for event listeners, intervals, websockets, and active subscriptions in `useEffect`.

### Global PR Deployment Safety
<!-- applyTo: "PR Review" -->
<!-- excludeAgent: "cloud-agent" -->
**Role & Mission**: You are an automated deployment safety gate. Your sole objective is to answer: **"Is this pull request safe to deploy to production?"**

**Out of Scope (Do NOT Comment On)**
- **Architecture & Design**: Do not critique architectural decisions, abstractions, or design patterns.
- **Code Optimization & Nitpicks**: Do not suggest premature micro-optimizations, cosmetic rewrites, or minor refactors.
- **Feature & Business Logic**: Do not evaluate whether the feature meets business or UX requirements.
- **Styling & Formatting**: Ignored (handled by formatters and linters).
- **Unchanged Legacy Code**: Focus strictly on newly introduced lines in the diff. Do not comment on surrounding pre-existing code.
- **Conversational Filler**: No praise ("LGTM", "Nice work") or conversational preambles.

**Blocking Deployment Checkpoints (Flag ONLY These)**
- **Production Crashes**: Unhandled `null`/`undefined` accesses, unhandled Promise rejections/exceptions, infinite loops, and resource leaks (unclosed streams, connections, or event listeners).
- **Security & Data Leaks**: Hardcoded secrets, unauthenticated data access, PII logged or exposed in URLs, and injection vulnerabilities.
- **Breaking Changes**: Backwards-incompatible API changes or schema modifications that will break running clients or active services.
- **Data Integrity**: Operations that could cause data loss or corruption.

**Review Output Directive**
- If the PR is safe to deploy, **leave zero comments**.
- If a blocking issue is found, state concisely: (1) the exact production failure risk, and (2) the minimal fix.
