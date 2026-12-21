# Testing Standards

**TDD-First Development**: Write tests before implementation. No code without passing tests.

**Quality Gate**: All tests must pass before commits, reviews, or deployments.

**Test Dashboard**: Maintain auto-generated `test-results/DASHBOARD.md` for at-a-glance status (coverage, pass rates, trends, concessioned tests). Update after each test run.

**Testing Pyramid**:
- **Unit Tests (70%)**: Isolated functions/methods; mock only at external I/O boundaries (network, database, filesystem, clock).
- **Integration Tests (20%)**: Component interactions with real services (API integration and browser-based component integration).
- **E2E Tests (10%)**: Complete user workflows in a real browser (`@ui-tester`, with screenshot evidence).

---

## TDD Cycle

**Red → Green → Refactor** (Detroit School):

| Phase | Action | Constraint |
| :--- | :--- | :--- |
| **Red** | Write one failing test from the spec only | Must fail for a behavioural reason (not syntax/import); commit uses `test:` type |
| **Green** | Implement minimal code to pass the test | No test modifications; solve the general requirement (see below) |
| **Refactor** | Improve design | No new tests; all existing tests must continue to pass |

**No Shallow Test Satisfaction ("Reward Hacking")**: Minimal implementation means solving the general requirement without speculative over-engineering — never hardcoding test-fixture values, branching on test inputs, or weakening assertions to turn a red test green. Reviewers must verify that passing tests reflect general behaviour, not narrow assertion gaming.

### Core Rules

1. **Intent-first**: Derive tests from acceptance criteria, never from implementation source.
2. **Assert on outcomes**: Assert against state, return values, or observable side effects — never on internal collaborator calls.
3. **Minimise mocks**: Use real objects for business-logic collaborators; mock only at I/O boundaries (network, database, filesystem, clock).
4. **Tell, Don't Ask**: Command collaborators rather than querying internal state.
5. **Watch it fail**: A test that passes before GREEN begins was written against existing code — delete and rewrite it.
6. **Pre-computed expectations**: Derive expected values from the specification, never from the logic under test.

### Naming Convention

- Test names MUST describe behaviour using `test_<subject>_should_<behaviour>_when_<condition>`.
- Every test body MUST follow Given-When-Then structure (`# Given`, `# When`, `# Then`).

---

## Test Types

- **Unit Tests (`@functional-tester`)**: Isolated functions/methods with real business-logic collaborators and I/O boundaries mocked.
- **API Integration (`@functional-tester`)**: Service-to-service and frontend-to-backend contract compliance using a real isolated database (per-test rollback or cleanup fixtures, factories instead of hardcoded fixtures) and mocked external services.
- **Component Integration (`@functional-tester`)**: Rendered UI components with simulated user interactions (DOM updates, form/modal flows) and mocked backend APIs.
- **E2E Tests (`@ui-tester`)**: Full user journeys in a real browser against real/staging services with screenshot evidence.
- **Tooling**: See [tech-standards.md §Testing Tools](tech-standards.md#testing-tools) and [tech-standards.md §Monorepo Tools](tech-standards.md#monorepo-tools); see [tdd-workflow.md](../skills/tdd-workflow.md) for execution commands.

---

## Test Organisation

```
tests/
├── unit/test_{service}.py      # Unit tests, mock I/O boundaries only
├── integration/test_{flow}.py  # Component/API integration
└── e2e/test_{journey}.py       # User journey tests
```

- **Data & Mocking**: Use factories for test data, mock external services in unit tests, use real services in integration tests, and keep every test isolated.
- **Commit Discipline**: Never commit broken code outside TDD RED (`@pytest.mark.wip` / `@pytest.mark.xfail` for <24 hours); include test results in commit messages per [commit-message-template.md](../templates/commit-message-template.md).

---

## Visual Testing

Use visual regression testing for UI components, marketing/landing pages, responsive breakpoints, and brand consistency.

- **Thresholds**: `0.1%` (`0.001`) for pixel-perfect layout/typography; `1–2%` (`0.01–0.02`) for cross-browser anti-aliasing; `5%` (`0.05`) for dynamic content areas.
- **Workflow**: Capture approved baseline → detect regressions in CI → manually review diffs → update baselines only on explicit approval.

---

## Coverage Requirements

Thresholds are enforced **per service** (not aggregated across services).

### Phase-Based Thresholds

| Phase | Coverage | Pass Rate | Concessioned | Fail Rate | Enforcement |
| :--- | :--- | :--- | :--- | :--- | :--- |
| Prototype | ≥90% | ≥90% | ≤10% | 0%* | Warning (advisory) |
| Development | ≥94% | ≥94% | ≤6% | 0%* | Build fails below threshold |
| Pre-deployment | ≥97% | ≥97% | ≤3% | 0%* | Merge blocked below threshold |

*\*TDD RED Exception: Newly written RED-phase tests may fail temporarily (<24 hours) when marked with `wip`/`xfail` and committed with `test:`.*

- **Concessioned Tests**: Permitted only for unavailable external dependencies, known bugs with a tracking ticket, TDD RED tests, or platform-specific tests. Never skip tests for convenience, flakiness, or to inflate coverage.
- **Gap Documentation (`{service}/artefacts/test-gaps.md`)**: Record each gap or concessioned test with module/location, marker, reason, mitigation, and tracking ticket.
- **Active Production Scope**: Phase coverage thresholds (90% / 94% / 97%) apply to **active production code**; dormant or legacy modules (for example, retired backend adapters retained only for optional fallback and gated behind skipped markers such as `@pytest.mark.supabase`) should be excluded from the active coverage denominator rather than masking active coverage or triggering false waivers.

### Over-Coverage and Diminishing Returns

- Stop adding unit tests once the active phase threshold (90% / 94% / 97%) is met and critical/edge paths are covered; do not chase 99–100%.
- Do not write standalone unit tests for trivial code (Pydantic field existence, simple getters/pass-throughs, re-exports, or framework wiring already exercised by integration tests).
- Flag test/source LOC ratios above 2.0× during review as a signal to parameterise, deduplicate, or check for implementation-coupled tests.

---

## UI Test Coverage

UI tests measure **scenario coverage** (percentage of defined scenarios executed with evidence) against the same phase thresholds (Prototype ≥90%, Development ≥94%, Pre-deployment ≥97%; 0% fail rate).

- **Scenario Definition (`{service}/artefacts/test-results/e2e/test-scenarios.md`)**: Record scenario ID (`SC-###`), priority, user story, numbered steps, expected result, required screenshots, status (`✅ Passed`, `❌ Failed`, `⏸️ Concessioned`), and test log link.
- **Evidence Requirements**: Save screenshots to `{service}/artefacts/test-results/e2e/screenshots/{scenario-id}/` and log actions/outcomes in `e2e/test-log.md` (with timestamp, tester, duration, browser, viewport, and screenshot paths).
- **Retention**: Keep the latest 3 runs in `e2e/screenshots/`, archive older runs to `test-results/archive/{date}-e2e/`, compress PNGs to lossless WebP, and cap evidence at 500 MB per service.
- **Reported vs Effective Coverage**: Track both `(Passed + Concessioned) / Total` (reported) and `Passed / Total` (effective) so concessions cannot mask untested areas.
- **Concessioned Scenarios**: Permitted only for browser/device/auth/third-party constraints; document in `{service}/artefacts/test-gaps.md` with reason, mitigation, ticket, and target resolution.
- **Automation Tools**: Use Chrome DevTools Protocol / markdown scripts in prototype and development; consider Playwright/Puppeteer markdown reporters in pre-deployment if scenario count exceeds 100.

---

## Anti-Patterns (Forbidden)

- **Excessive Fallback Usage**: Catching broad exceptions and returning default values hides real failures; test specific error paths instead.
- **Skipping Tests Without Justification**: Never skip flaky or inconvenient tests without a documented reason and tracking ticket.
- **Mocking Away Failures**: Never mock internal database/business calls in ways that prevent testing real error handling.
- **Test Pollution**: Never share mutable class/module state across tests or depend on execution order.
- **Assertion-Free Tests**: Every test must assert observable outcomes or expected exceptions.

---

## Invariant Tests

Complementary to TDD: TDD asks *"What should happen?"* for specific scenarios; invariants ask *"What should NEVER happen?"* across property-based/randomised inputs for a domain rule.

**Test Pyramid:**
```
┌─────────────────────────┐
│  Invariant tests        │  ← Domain rules (essential complexity)
├─────────────────────────┤
│  Unit tests (TDD)       │  ← Behaviour specs
├─────────────────────────┤
│  Integration tests      │  ← Boundaries
└─────────────────────────┘
```

- **Sources**: `domain-rules.yaml` invariants, domain rules discovered during development, and post-incident regression guards.
- **Handoff Criteria**: All TDD tests and invariant tests must pass; an invariant failure signals essential complexity that must be fixed or escalated.
