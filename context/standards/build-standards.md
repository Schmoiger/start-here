# Build & Deployment Standards

---

## Overview

This document outlines the standards for preparing projects for CI/CD deployment within the monorepo using a hybrid, template-based architecture powered by Google Cloud Build.

---

## Core Concepts

- **Centralised Build Templates**: Define build, test, and deployment logic in reusable templates under `workflows/gcp-build/templates/`.
- **Decentralised Application Manifests**: Each application declares its deployment parameters (`template` and `substitutions`) in `scripts/build.yaml`.
- **Dynamic Dispatcher**: Root `cloudbuild.yaml` detects changed applications on push, validates required substitutions (fail-fast), prevents parallel resource conflicts, and triggers the matching build template.

---

## CI/CD Configuration

### Application Manifest (`scripts/build.yaml`)

- MUST live in the application's `scripts/` directory.
- MUST specify a `template` under `workflows/gcp-build/templates/` and provide all required `substitutions`.

### Deployment Region

- **Standard Region**: `europe-west2` (London)
- **LLM Models**: `europe-west1` (Belgium)

### Secrets Manager Integration

Secrets MUST be managed in GCP Secret Manager (never hardcoded):
- The Cloud Build service account requires the `Secret Manager Secret Accessor` role.
- Templates inject secrets at build time via `secretEnv`.

---

## Service Identity & Authentication

### Workload Identity

All backend services MUST use **Workload Identity** for authentication — each Cloud Run service runs with a dedicated attached service account and receives credentials via the GCP metadata server without JSON key files.

| Service | Service Account |
| :--- | :--- |
| `llm-orchestrator` | `llm-orchestrator@PROJECT_ID.iam.gserviceaccount.com` |
| `chat-api` | `chat-api@PROJECT_ID.iam.gserviceaccount.com` |
| `data-api` | `data-api@PROJECT_ID.iam.gserviceaccount.com` |
| `pii-scrubber` | `pii-scrubber@PROJECT_ID.iam.gserviceaccount.com` |

### Ingress Settings

Backend services MUST NOT be publicly accessible (`--ingress internal-and-cloud-load-balancing`, `--no-allow-unauthenticated`).

- **Allowed traffic**: Same-project Cloud Run / Cloud Functions / App Engine / GKE, Cloud Load Balancers, and **Firebase Hosting rewrites**.
- **Blocked traffic**: Direct public internet access (`allUsers` IAM binding prohibited).

---

## Frontend-to-Backend Routing (Firebase Hosting Rewrites)

Frontend applications on Firebase Hosting reach backend Cloud Run services via Firebase Hosting rewrites, eliminating CORS and keeping backends internal-only.

### Architecture

```mermaid
flowchart TB
    subgraph Firebase["Firebase Hosting"]
        Static["Static Assets<br/>(React/Next.js)"]
        Rewrite["/api/** Rewrite"]
    end

    subgraph CloudRun["Cloud Run (Internal Ingress)"]
        Backend["chat-api / data-api"]
    end

    Browser["Browser"] --> Firebase
    Rewrite -->|"Internal Google Network"| Backend
```


### Configuration & Checklist

- **Backend**: Prefix all API routes with `/api` and configure `internal-and-cloud-load-balancing` ingress with no `allUsers` IAM binding.
- **Firebase Hosting (`firebase.json`)**: Rewrite `/api/**` to the target Cloud Run `serviceId` and `region` (`europe-west2`), with a fallback `**` rewrite to `/index.html`.
- **Frontend**: Use relative `/api` in production (and `http://localhost:<port>/api` in local development).

| Aspect | Direct Cloud Run | Firebase Hosting Rewrite |
| :--- | :--- | :--- |
| **CORS** | Required (cross-origin) | Not needed (same origin) |
| **Backend ingress** | Must allow public | Internal only |
| **IAM** | `allUsers` or token forwarding | Not needed |
| **Security** | Exposed to internet | Protected behind Firebase |

### Service-to-Service Authentication

1. Grant the caller service account `roles/run.invoker` on the target Cloud Run service (`europe-west2`).
2. Fetch an OIDC identity token from the GCP metadata server with the target service URL as `audience` (see [tech-standards.md §Authentication Architecture](tech-standards.md#authentication-architecture)).
3. Send the token in the `Authorization: Bearer <token>` header.

---

## Source-based Deployment

Preferred for most services: deploy source directly (`gcloud run deploy --source`) and let Cloud Run buildpacks containerise Python and TypeScript services without maintaining a `Dockerfile`.

- **Dependency Manifests**: Python services MUST declare dependencies in `pyproject.toml` (with `uv.lock`); TypeScript/Node.js services MUST declare dependencies in `package.json` (with `yarn.lock`).
- **Python Startup (`Procfile`)**: Declare a `web` process using `uvicorn` bound to `0.0.0.0` and `$PORT`.
- **TypeScript/Node.js Startup (`package.json`)**: Provide a `start` script running the compiled JavaScript output (e.g. `node dist/src/server.js`).

### Local Development vs Production

| Aspect | Local Development (`scripts/start.sh`) | Production (Buildpack) |
| :--- | :--- | :--- |
| **Purpose** | Developer convenience | Cloud Run deployment |
| **Hot Reload** | Yes (`--reload` flag) | No |
| **Dependencies** | Managed via `uv sync` / `yarn install` | Buildpack handles |
| **Port** | Fixed (e.g. `8003`) | `$PORT` env variable |
| **Env Vars** | Loaded from `.env` | Set in Cloud Run / Secret Manager |

---

## Container-based Deployment

Used for specialised components (e.g. LLM model deployment) packaged in a Docker container via Cloud Build, with `start.sh` initialising and running the containerised service.

---

## Local Development

### Development Startup Script (`start.sh`)

- Mimic the production environment as closely as possible.
- Load environment variables from a local `.env` file.
- Emit clear startup status and accessibility information.
- Handle termination signals cleanly for graceful shutdown.
