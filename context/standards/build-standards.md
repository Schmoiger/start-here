# Build & Deployment Standards

---

## Overview

This document outlines cloud-agnostic standards for preparing projects for CI/CD deployment within the monorepo using a hybrid, template-based architecture, followed by provider-specific reference profiles (e.g. GCP Cloud Build, Cloud Run, and Firebase Hosting when `cloud-platform=gcp`).

---

## Core Concepts

- **Centralised Build Templates**: Define build, test, and deployment logic in reusable templates under `workflows/{provider}-build/templates/` (e.g. `workflows/gcp-build/templates/`).
- **Decentralised Application Manifests**: Each application declares its deployment parameters (`template` and `substitutions`) in `scripts/build.yaml`.
- **Dynamic Dispatcher**: Root CI config (e.g. `cloudbuild.yaml`) detects changed applications on push, validates required substitutions (fail-fast), prevents parallel resource conflicts, and triggers the matching build template.

---

## CI/CD Configuration

### Application Manifest (`scripts/build.yaml`)

- MUST live in the application's `scripts/` directory.
- MUST specify a `template` and provide all required `substitutions`.

### Secrets Manager Integration

Secrets MUST be managed in the cloud Secret Manager (never hardcoded or stored in JSON key files):
- The CI/CD runner service account requires secret accessor permissions.
- Templates inject secrets at build/runtime via environment variables.

---

## Service Identity & Authentication

### Workload Identity

All backend services MUST use **Workload Identity** for authentication — each service runs with a dedicated attached service account / IAM role and receives credentials via the platform metadata server or OIDC federation without JSON key files.

### Ingress Settings

Backend services MUST NOT be publicly accessible directly from the internet:

- **Allowed traffic**: Same-project serverless/container services, Cloud Load Balancers, and **frontend hosting edge rewrites**.
- **Blocked traffic**: Direct unauthenticated public internet access (`allUsers` or equivalent public IAM bindings prohibited).

---

## Frontend-to-Backend Routing (Hosting Rewrites)

Frontend applications on managed static/edge hosting reach backend services via `/api/**` rewrites, eliminating CORS and keeping backends internal-only.

### Architecture

```mermaid
flowchart TB
    subgraph Hosting["Managed Static Hosting"]
        Static["Static Assets<br/>(React/Next.js)"]
        Rewrite["/api/** Rewrite"]
    end

    subgraph Backend["Serverless Containers (Internal Ingress)"]
        App["Backend APIs"]
    end

    Browser["Browser"] --> Hosting
    Rewrite -->|"Internal Private Network"| Backend
```


### Configuration & Checklist

- **Backend**: Prefix all API routes with `/api` and configure internal-only ingress with no public unauthenticated IAM binding.
- **Hosting Config**: Rewrite `/api/**` to the target backend service and region, with a fallback `**` rewrite to `/index.html`.
- **Frontend**: Use relative `/api` in production (and `http://localhost:<port>/api` in local development).

| Aspect | Direct Public Backend | Hosting Rewrite |
| :--- | :--- | :--- |
| **CORS** | Required (cross-origin) | Not needed (same origin) |
| **Backend ingress** | Must allow public | Internal only |
| **IAM** | Public or token forwarding | Not needed |
| **Security** | Exposed to internet | Protected behind edge proxy |

### Service-to-Service Authentication

1. Grant the caller service account invoker permissions on the target backend service.
2. Fetch an OIDC identity token from the platform metadata server with the target service URL as `audience` (see [tech-standards.md §Authentication Architecture](tech-standards.md#authentication-architecture)).
3. Send the token in the `Authorization: Bearer <token>` header.

---

## Source-based Deployment

Preferred for most services: deploy source directly using platform buildpacks to containerise Python and TypeScript services without maintaining a `Dockerfile`.

- **Dependency Manifests**: Python services MUST declare dependencies in `pyproject.toml` (with `uv.lock`); TypeScript/Node.js services MUST declare dependencies in `package.json` (with `yarn.lock`).
- **Python Startup (`Procfile`)**: Declare a `web` process using `uvicorn` bound to `0.0.0.0` and `$PORT`.
- **TypeScript/Node.js Startup (`package.json`)**: Provide a `start` script running the compiled JavaScript output (e.g. `node dist/src/server.js`).

### Local Development vs Production

| Aspect | Local Development (`scripts/start.sh`) | Production (Buildpack) |
| :--- | :--- | :--- |
| **Purpose** | Developer convenience | Cloud container deployment |
| **Hot Reload** | Yes (`--reload` flag) | No |
| **Dependencies** | Managed via `uv sync` / `yarn install` | Buildpack handles |
| **Port** | Fixed (e.g. `8003`) | `$PORT` env variable |
| **Env Vars** | Loaded from `.env` | Set via Secret Manager / env vars |

---

## Container-based Deployment

Used for specialised components (e.g. LLM model deployment) packaged in a Docker container via CI/CD, with `start.sh` initialising and running the containerised service.

---

## GCP Provider Profile (`cloud-platform=gcp`)

When `cloud-platform=gcp` (see also `context/skills/gcp-deployment.md`), apply these GCP-specific settings:

### Deployment Region

- **Standard Region**: `europe-west2` (London)
- **LLM Models**: `europe-west1` (Belgium)

### GCP Tooling & Bindings

- **CI/CD**: Google Cloud Build (`cloudbuild.yaml` dispatching to `workflows/gcp-build/templates/`), `Secret Manager Secret Accessor` role, `secretEnv` injection.
- **Compute & Ingress**: Cloud Run (`gcloud run deploy --source`, `--ingress internal-and-cloud-load-balancing`, `--no-allow-unauthenticated`), `roles/run.invoker` for S2S OIDC calls.
- **Frontend**: Firebase Hosting (`firebase.json` `/api/**` rewrites to Cloud Run `serviceId` in `europe-west2`).

---

## Local Development

### Development Startup Script (`start.sh`)

- Mimic the production environment as closely as possible.
- Load environment variables from a local `.env` file.
- Emit clear startup status and accessibility information.
- Handle termination signals cleanly for graceful shutdown.
