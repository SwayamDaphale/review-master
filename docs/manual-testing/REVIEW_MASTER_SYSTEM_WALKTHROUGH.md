# Review Master — Complete System Walkthrough & Architectural Guide

**Document Version:** 1.0.0-beta  
**Date:** November 2026  
**Audience:** Project Lead, Engineering Leadership, System Architects, QA Engineers, Security Testers  
**Classification:** Technical Documentation & Demonstration Guide  

---

## Table of Contents

1. [Executive Summary](#1-executive-summary)
2. [Complete System Architecture](#2-complete-system-architecture)
3. [User Roles and Permissions Matrix](#3-user-roles-and-permissions-matrix)
4. [Administrator Workflow](#4-administrator-workflow)
5. [New User Onboarding Workflow](#5-new-user-onboarding-workflow)
6. [User Login and Authentication Deep Dive](#6-user-login-and-authentication-deep-dive)
7. [Dashboard State & User Data Isolation](#7-dashboard-state--user-data-isolation)
8. [Browser Extension Workflow](#8-browser-extension-workflow)
9. [Product Ingestion & Processing Lifecycle](#9-product-ingestion--processing-lifecycle)
10. [Database Architecture & Immutability Lifecycle](#10-database-architecture--immutability-lifecycle)
11. [Database Storage & Retrieval Examples (Read-Only SQL)](#11-database-storage--retrieval-examples-read-only-sql)
12. [Frontend-to-Database End-to-End Retrieval Mapping](#12-frontend-to-database-end-to-end-retrieval-mapping)
13. [Evaluation, Comparison & Recommendation Engine](#13-evaluation-comparison--recommendation-engine)
14. [Current Limitations & Known Implementation Gaps](#14-current-limitations--known-implementation-gaps)
15. [Project Lead Demonstration Script (15–25 Minutes)](#15-project-lead-demonstration-script-1525-minutes)
16. [Pre-Demonstration Environment Checklist](#16-pre-demonstration-environment-checklist)

---

## 1. Executive Summary

### 1.1 The Problem Review Master Solves
Modern e-commerce consumers face severe information asymmetry and trust erosion:
- **Review Manipulation:** Product reviews are frequently fabricated, incentivized, or merged across unrelated product variants by marketplace sellers.
- **Spec Obfuscation:** Critical technical specifications (display panel technology, battery chemistry, storage bus protocols, RAM speed) are buried in marketing prose or fragmented across inconsistent listing tables.
- **Superficial Comparisons:** Existing comparison platforms merely juxtapose raw numerical attributes without weighting consumer priorities, verifying underlying evidence, or isolating hard requirements (e.g., minimum battery capacity or maximum price limits).

### 1.2 Target Users
Review Master serves four distinct personas:
1. **General Consumers:** Seeking unbiased, evidence-grounded product evaluation, verifiable review summaries, and constraint-based purchase recommendations.
2. **Domain Experts / Power Users:** Requiring multi-variant side-by-side technical comparison matrices with separated evaluation, pricing, specification, and community signals.
3. **Platform Administrators:** Managing evaluation mathematical models, version publishing, system audit logs, API key issuance, and identity resolution review queues.
4. **Automated Clients / Extensions:** Browser extensions extracting clean marketplace listings and external programmatic API consumers.

### 1.3 Core System Capabilities (V1 Scope)
- **Universal Product Identity:** Strict hierarchical separation: `Category` → `ProductFamily` → `Product` → `Variant`. Marketplace listings and seller offers remain strictly separated from canonical product entities.
- **Evidence-First Ingestion:** Raw marketplace HTML/JSON payloads are cryptographically hashed (SHA-256) and permanently archived in immutable object storage (SeaweedFS S3) before any entity resolution occurs.
- **Deterministic Evaluation Engine:** Multi-parameter evaluation using category-specific weighted scoring models. Hard confidence floors prevent unreliable evaluations from being treated as authoritative.
- **Database-Level Immutability:** Historical evaluations, parameter results, and published evaluation models cannot be modified or deleted via SQL (`prevent_append_only_modification` trigger).
- **Session-Bounded Comparisons:** Users can maintain a maximum of two active comparison sessions concurrently, preventing unbounded server memory consumption and stale state.
- **Three-Valued Hard Constraint Recommendations:** Natural language purchase requirements are parsed and evaluated via deterministic three-valued logic (`PASS`, `FAIL`, `UNKNOWN`). Only products definitively passing all hard constraints are ranked.

### 1.4 High-Level Walkthrough Overview
This document guides a technical reviewer or project lead through the complete end-to-end implementation of Review Master. It maps every user action across the Chromium extension, React frontend, FastAPI backend services, Celery asynchronous processing workers, Redis message brokers, SeaweedFS object store, and PostgreSQL 17 relational database.

---

## 2. Complete System Architecture

Review Master is implemented as an asynchronous, modular monolith backend paired with a reactive single-page frontend and a Manifest V3 browser extension. 

### 2.1 Component Interaction Diagram

```mermaid# REVIEW MASTER — COMPLETE SYSTEM WALKTHROUGH + MANUAL TESTING DOCUMENTATION

## Role

Act as a Senior Software Architect, QA Lead, Database Engineer, Security Tester, and Technical Documentation Specialist.

I am preparing Review Master for a complete manual demonstration and validation with my project lead.

I need you to inspect the **actual current repository implementation** and produce two professional, detailed, printable Markdown documents.

This is a documentation and verification task. Do not start implementing new features or changing application code.

---

# 1. Project context

Review Master is a product-review intelligence and recommendation platform.

The V1 user journey is intended to support:

1. Administrator access and administration.
2. Creation and validation of user accounts.
3. Authentication and authorization.
4. A separate dashboard and data scope for each user.
5. Browser extension integration.
6. Product information submission through the extension.
7. Backend processing and product identification.
8. Storage and retrieval of product and review-related data.
9. Display of relevant information in the authenticated user's frontend.
10. Product comparison and recommendation capabilities, where implemented.

The intended V1 technology stack includes:

- Frontend: React, Vite, TypeScript.
- Browser extension: Chromium Manifest V3, TypeScript, Vite.
- Backend: FastAPI, Pydantic, SQLAlchemy 2, Alembic.
- Database: PostgreSQL 17.
- Cache and message broker: Redis 7.
- Background processing: Celery Worker and Beat.
- Object storage: SeaweedFS.
- Development email: Mailpit.
- Authentication: built-in authentication with Argon2id, JWT, and rotating refresh tokens.
- Containers: Docker Compose.

Important: The actual current repository, approved architecture decisions, existing migrations, and implementation take precedence over this initial technology list.

Do not assume that a feature exists just because it appears in the architecture or original plan.

The repository has been developed through milestones B1–B12. Treat the current working implementation as the source of truth. Interpret "current version B1" in my request as the current V1 product unless the repository uses another explicit version convention.

The original V1 plan describes a controlled MVP with one marketplace and an initial focus on smartphones, laptops, and external SSDs. Verify the actual supported marketplace and categories from the implementation.

---

# 2. Mandatory inspection before writing

Inspect the repository thoroughly before creating the documents.

Repository:
`/home/swayam/AI_World/Projects/pleximus-workspace/review-master`

Inspect, as applicable:

- README and project documentation.
- Architecture documents and ADRs.
- B1–B12 implementation reports and milestone documentation.
- `TECH_STACK.md` and the eight-week plan.
- `compose.yml` and relevant Dockerfiles.
- Backend source code.
- API routers and OpenAPI definitions.
- Authentication, authorization, roles and permissions.
- SQLAlchemy models.
- Alembic migrations.
- Repository and service layers.
- Database constraints, indexes and triggers.
- Frontend routes, pages, components and API clients.
- Admin screens and admin APIs.
- Browser extension source code.
- Extension-to-web handoff implementation.
- Product extraction and ingestion workflows.
- Celery tasks, worker and Beat.
- SeaweedFS/S3 integration.
- Mailpit email verification flow.
- Existing test suites and fixtures.
- Security and operational documentation.

Do not rely only on README descriptions or earlier milestone reports.

Inspect actual source code and connect the implementation across frontend, API, services, database and background tasks.

## Critical inspection rules

1. Identify every existing admin-related page and API route.
2. Establish whether there is a real admin dashboard, a role-based admin section, or only partial administrative functionality.
3. Determine how the first administrator is provisioned.
4. Determine whether administrators can create users through the UI or only through an existing controlled process/API.
5. Determine how email verification works and whether it is mandatory before login or access.
6. Identify how regular users are isolated from one another.
7. Determine whether products are globally shared catalog records, user-owned records, ingestion records, or a combination.
8. Determine how extension-submitted products are associated with the authenticated user.
9. Establish what information appears in a newly registered user's dashboard.
10. Identify exactly which product data is stored in PostgreSQL and which files or evidence are stored in SeaweedFS.
11. Establish the real database relationships and retrieval queries.
12. Identify incomplete features and known gaps.

Do not invent an admin dashboard, user-management capability, empty-dashboard behavior, extension workflow, or database table.

If the implementation does not support an expected behavior, document it as a gap and explain how it can be tested or demonstrated honestly.

Do not silently change the architecture to match the expected workflow.

---

# 3. Deliverable 1 — Complete System Walkthrough

Create:

`docs/manual-testing/REVIEW_MASTER_SYSTEM_WALKTHROUGH.md`

This document must be written for a technical project lead who wants to understand and see the complete working system.

Use professional documentation formatting, clear diagrams, tables, numbered procedures and realistic examples.

## Required sections

### 3.1 Executive summary

Explain:

- What Review Master does.
- What problem it solves.
- Who uses it.
- What an administrator does.
- What a normal user does.
- How the browser extension contributes.
- How the backend and database support the product.
- What is currently implemented in V1.

Include a concise project demonstration overview.

### 3.2 System architecture

Create a Mermaid architecture diagram that reflects the actual implementation.

Show the connections among:

- Administrator.
- Normal user.
- React frontend.
- Browser extension.
- FastAPI backend.
- Authentication and authorization.
- PostgreSQL.
- Redis.
- Celery worker.
- Celery Beat.
- SeaweedFS.
- Mailpit.
- External marketplace, where applicable.

Clearly label synchronous API requests, background processing, object storage, and database interactions.

Do not include V2/V3 infrastructure in the V1 architecture unless it is actually active.

### 3.3 User roles and permissions

Document the actual implemented roles.

For each role, explain:

- How the role is created.
- How it authenticates.
- Which screens it can access.
- Which API routes it can call.
- Which data it can view.
- Which actions it can perform.
- Which actions must be denied.

Include a role-permission matrix.

Explain how user ownership is enforced in the backend. Do not assume that hiding frontend buttons is sufficient authorization.

### 3.4 Administrator workflow

Document the exact current admin journey.

Cover:

1. How the first administrator account is provisioned.
2. How the administrator logs in.
3. How to reach the admin panel.
4. How to inspect registered users.
5. How to create a new user, if supported.
6. How email verification is triggered.
7. How the verification link/code is obtained in development.
8. How the user becomes active or verified.
9. How to inspect the user's account state.
10. How to deactivate, disable, or revoke access, if supported.
11. How audit logs record administrative actions, if implemented.

For every step provide:

- UI route or page.
- API endpoint and HTTP method.
- Relevant backend service.
- Database table(s).
- Expected result.

If user creation is not available in the admin UI, state this clearly. Document the actual supported provisioning method without introducing an unsafe production backdoor.

### 3.5 New user onboarding workflow

Describe the complete process for creating a new regular user.

Include:

- Registration form.
- Required user information.
- Input validation.
- Duplicate email handling.
- Password hashing.
- User database record creation.
- Verification email.
- Mailpit inspection in development.
- Email verification.
- Account status transition.
- Login eligibility.
- First authenticated session.

Include the actual endpoint names, request/response structures and frontend routes discovered in the repository.

Never include actual passwords, access tokens, refresh tokens or secret values.

### 3.6 User login and authentication

Explain:

- Login request.
- Credential verification.
- Password hash verification.
- Access-token generation.
- Refresh-token storage and rotation.
- Cookie behavior, if applicable.
- CSRF handling.
- Logout.
- Session revocation.
- Expired token behavior.
- Unauthorized requests.
- Forbidden requests.
- Refresh-token reuse detection.

Include an authentication sequence diagram.

### 3.7 Empty dashboard and user data isolation

This is an important demonstration requirement.

Explain what should happen when a newly created user logs in for the first time.

Determine from the current code:

- Which dashboard page opens.
- Whether the dashboard starts empty.
- Whether demo/sample data is shown.
- Whether any shared product catalog data is visible.
- Whether user-specific saved data is empty.
- Whether there is an onboarding or empty-state screen.
- Whether data from another user can appear.

Clearly distinguish:

- Global catalog data.
- User-owned records.
- User-submitted ingestion jobs.
- User-specific comparisons and recommendations.
- Shared evidence and product information.

Do not describe the dashboard as empty if the implementation intentionally shows global catalog data.

Explain how ownership is enforced at the database/API level.

Include a two-user isolation diagram or sequence:

- User A logs in and submits a product.
- User B logs in independently.
- User B must not see User A's private data.
- Shared catalog data, if applicable, may remain visible according to product rules.

### 3.8 Browser extension workflow

Document the complete real extension journey.

Include:

1. Extension installation in development mode.
2. Loading the unpacked extension.
3. Authentication or handoff between website and extension.
4. Supported marketplace page detection.
5. Unsupported marketplace behavior.
6. Product information extraction.
7. Extraction schema and version.
8. Submission to the backend.
9. Authentication and ownership association.
10. Idempotency behavior.
11. Ingestion job creation.
12. Job polling or status retrieval.
13. Product identity resolution.
14. Error handling.
15. How the submitted product becomes visible in the frontend.

Document the actual extension routes, permissions, manifest configuration, backend endpoints and response fields.

Explain any single-use exchange-code or import-code mechanism, including expiry, owner binding and replay protection, only if implemented.

### 3.9 Product ingestion and processing lifecycle

Create a Mermaid sequence diagram showing the actual process:

Browser marketplace page
→ Extension
→ Backend API
→ Authentication/authorization
→ Extraction validation
→ Ingestion job
→ Celery/Redis
→ Product identity resolution
→ Evidence processing
→ PostgreSQL and/or SeaweedFS
→ Frontend retrieval
→ User dashboard/product view.

Show synchronous and asynchronous operations separately.

Explain what happens when:

- A new product is submitted.
- The same product is submitted again.
- A duplicate request is received.
- A product cannot be identified.
- A product is matched to an existing catalog record.
- Extraction validation fails.
- A background job fails or retries.

### 3.10 Database architecture and data lifecycle

This section must be especially detailed.

Inspect the actual database models and migrations.

Create a database inventory table with:

| Table | Purpose | Primary key | Important foreign keys | Data stored | Append-only or mutable | Created/updated by |

Include all important tables, not just the user table.

Cover relevant domains:

- Users and authentication.
- Roles and permissions.
- Refresh sessions/tokens.
- Audit logs.
- Categories.
- Product families.
- Products.
- Variants.
- Marketplace listings.
- Seller offers.
- External identity mappings.
- Evidence records and evidence versions.
- Ingestion jobs.
- Evaluation models and versions.
- Evaluations and parameter results.
- Comparison sessions.
- Recommendations.
- Any additional implemented tables.

Use actual table names.

Do not invent table names based on conceptual descriptions.

Explain the relationships and foreign keys.

Include an ER diagram using Mermaid. If the complete diagram becomes too large, split it into logical diagrams.

For every important user journey, explain:

1. What API request is received.
2. Which service processes it.
3. Which database records are inserted or updated.
4. Which records reference one another.
5. Whether any object/file is stored in SeaweedFS.
6. How the frontend retrieves the information.
7. How ownership and access checks are applied.

### 3.11 Database storage and retrieval examples

Provide safe, read-only SQL queries to demonstrate:

- Registered users and account verification status.
- User roles.
- User sessions or refresh-token metadata, without exposing secrets.
- Ingestion jobs for a particular user.
- Product records and variants.
- Marketplace listings.
- Evidence metadata and versions.
- Evaluations and parameter results.
- Comparison sessions.
- Audit log entries.

Use the actual schema and column names.

For each query explain:

- What it verifies.
- What output is expected.
- Which part of the UI or API it corresponds to.

Do not expose password hashes, refresh-token hashes, API keys, secret fields, or private evidence content.

Queries must be read-only. Do not provide destructive SQL as part of normal demonstration steps.

### 3.12 Frontend-to-database retrieval

Explain how the frontend obtains and renders information.

Map:

Frontend page
→ API endpoint
→ authentication dependency
→ backend service
→ repository/query
→ PostgreSQL or SeaweedFS
→ response schema
→ frontend component.

Include an API mapping table for the main pages:

- Admin dashboard.
- User dashboard.
- User profile/account.
- Product search.
- Product detail.
- Extension ingestion status.
- Evidence/provenance.
- Evaluation.
- Comparison.
- Recommendation.

Include only pages and endpoints actually implemented.

### 3.13 Product evaluation, comparison and recommendation

Explain the actual implemented workflow.

Document:

- Evidence input.
- Evaluation model version.
- Parameter scoring.
- Weight normalization.
- Coverage.
- Confidence.
- Evidence quality and provenance.
- Evaluation persistence.
- Comparison session.
- Hard constraints.
- Ranking and recommendation.

Explain the separation between deterministic backend calculations and AI/LLM responsibilities.

The LLM must not be described as scoring, matching, pricing, ranking or inventing evidence.

### 3.14 Current limitations and known gaps

Include a table:

| Feature | Intended behavior | Actual implementation | Status | Evidence | Remaining work |

Explicitly identify:

- Missing admin functionality.
- Missing user provisioning or verification capabilities.
- Incomplete dashboard behavior.
- Incomplete extension integration.
- Incomplete database persistence/retrieval.
- Missing UI for existing backend functionality.
- V1.1 deferred features.
- V2/V3 features not included in V1.

Never label a feature complete based only on a milestone report if source-code verification is missing.

### 3.15 Lead demonstration script

Provide a practical 15–25 minute presentation script.

Use this order:

1. Introduce Review Master.
2. Show system architecture.
3. Log in as administrator.
4. Show user-management capabilities.
5. Create a new test user using the actual supported process.
6. Validate the account using the actual verification flow.
7. Log in as the new user.
8. Show the initial dashboard.
9. Install/connect the browser extension.
10. Open a supported marketplace product.
11. Submit the product through the extension.
12. Show ingestion progress.
13. Open the user's frontend dashboard.
14. Show the resulting product information.
15. Demonstrate database persistence using read-only queries.
16. Demonstrate retrieval and user isolation.
17. Show product evaluation/comparison/recommendation if functional.
18. Summarize what is complete and what remains.

For each step include:

- What to click.
- What to explain to the lead.
- What should appear.
- Which API/database operation is involved.
- What evidence to capture.

Also include a concise opening statement and closing statement suitable for a project demonstration.

### 3.16 Pre-demonstration checklist

Include a checklist for:

- Docker services.
- Backend health/readiness.
- Frontend.
- PostgreSQL.
- Redis.
- Celery worker/Beat.
- SeaweedFS.
- Mailpit.
- Admin credentials provisioned safely.
- Test user prepared.
- Browser extension loaded.
- Supported marketplace page ready.
- Database inspection tool/commands.
- Browser developer tools.
- Evidence screenshots.

Never place actual credentials in the document.

---

# 4. Deliverable 2 — Detailed Manual Testing and Validation Report

Create:

`docs/manual-testing/REVIEW_MASTER_MANUAL_TEST_CASES.md`

This document must be a complete, printable QA execution workbook.

It must be separate from the system walkthrough.

Do not merely list test names. Write executable manual test cases.

## Required test case format

Every test case must have:

- Test Case ID.
- Module.
- Test title.
- Requirement or feature reference.
- Priority: Critical / High / Medium / Low.
- Test type.
- Preconditions.
- Test data.
- Exact step-by-step procedure.
- Expected result for every important step.
- Actual result: blank field for manual entry.
- Status: Not Run / Pass / Fail / Blocked.
- Evidence/screenshot reference.
- Defect ID, if applicable.
- Notes.

Use a consistent template.

Example:

| Field | Value |
|---|---|
| Test Case ID | AUTH-001 |
| Module | Authentication |
| Title | Login with valid credentials |
| Priority | Critical |
| Preconditions | Verified test user exists |
| Test data | Dedicated test account |
| Steps | 1. Open login page. 2. Enter credentials. 3. Submit. |
| Expected result | Authenticated session is established and user dashboard opens. |
| Actual result | __________________ |
| Status | Not Run |
| Evidence | __________________ |
| Defect ID | __________________ |

For long procedures, use numbered steps and expected-result tables rather than compressing everything into one cell.

## Required test suites

### Suite 1 — Environment and infrastructure

- Backend health.
- Backend readiness.
- Frontend availability.
- PostgreSQL connectivity.
- Redis connectivity.
- SeaweedFS connectivity.
- Mailpit availability.
- Celery worker health.
- Celery Beat health.
- Docker Compose service status.
- Database migration head.
- Frontend-to-backend connectivity.

Record the Stage 1 tests already executed in the current manual testing session as PASS, with their actual evidence:

- `/healthz`: HTTP 200.
- `/readyz`: HTTP 200 with database check `ok`.
- Frontend: HTTP 200.
- Mailpit: HTTP 200.
- SeaweedFS GET `/`: HTTP 200 and valid S3 XML.
- Redis: PONG.
- PostgreSQL: accepting connections.
- Backend and Beat: healthy.
- Correct port mapping: backend owns host port 8000; Beat has no host port.

Clearly label these as previously executed checks, not as tests you personally ran.

### Suite 2 — Administrator and role management

Test:

- Admin login.
- Admin dashboard access.
- Admin-only routes.
- User listing.
- User creation through the actual supported method.
- Duplicate user creation.
- Invalid user input.
- User verification.
- User activation/deactivation, if implemented.
- Role assignment.
- Role escalation prevention.
- Unauthorized admin access.
- Audit log creation.

If an admin capability does not exist, mark the test as Blocked or Not Implemented and explain why. Do not fabricate UI steps.

### Suite 3 — User registration and onboarding

Test:

- Successful registration.
- Required field validation.
- Invalid email.
- Duplicate email.
- Weak password.
- Password hashing verification without revealing hashes.
- Verification email generation.
- Verification email retrieval from Mailpit.
- Valid verification link/code.
- Invalid verification token.
- Expired verification token.
- Reuse of verification token.
- Unverified login behavior.
- Verified account login.

### Suite 4 — Authentication and session security

Test:

- Valid login.
- Invalid password.
- Unknown user.
- Disabled user login.
- Missing authentication.
- Invalid access token.
- Expired access token.
- Refresh token.
- Refresh rotation.
- Reuse of old refresh token.
- Concurrent refresh attempts.
- Logout.
- Revoked session.
- CSRF validation.
- Cookie security properties.
- Rate limiting.
- User A accessing User B's private resources.

Do not expose or store actual tokens in the report.

### Suite 5 — New-user dashboard and data isolation

Test:

- New user sees initial dashboard.
- Correct empty states.
- No unrelated private data.
- Shared catalog behavior, if intended.
- User A creates/submits data.
- User B cannot see User A's private records.
- User A can retrieve their own records.
- Direct API ownership enforcement.
- User switching/logout behavior.

Include both UI and API-level verification.

### Suite 6 — Browser extension

Test:

- Load unpacked extension.
- Manifest validity.
- Extension permissions.
- Supported marketplace detection.
- Unsupported page handling.
- Product extraction.
- Required field validation.
- Extraction schema version.
- Authentication/handoff.
- Import/exchange code expiry, if applicable.
- Single-use code behavior.
- Product submission.
- Duplicate submission.
- Idempotency.
- Backend response.
- Ingestion job ID.
- Status polling.
- Failure and retry behavior.

### Suite 7 — Product ingestion and persistence

Test:

- New product submission.
- Existing product matching.
- New product identity creation.
- Variant identification.
- Marketplace listing creation.
- Duplicate product detection.
- Invalid payload.
- Missing mandatory fields.
- Product ownership association.
- Background processing.
- Job completion.
- Job failure/retry.
- PostgreSQL persistence.
- SeaweedFS evidence upload.
- Evidence metadata and checksum.
- Evidence retrieval.
- Frontend visibility after ingestion.

### Suite 8 — Database validation

For each major domain, provide a read-only verification query based on the actual schema.

Test:

- User records.
- Account verification state.
- Roles and permissions.
- Authentication/session metadata.
- Ingestion jobs.
- Product families.
- Products.
- Variants.
- Marketplace listings.
- Seller offers.
- External identity mappings.
- Evidence metadata.
- Evidence versions.
- Evaluations.
- Parameter results.
- Comparison sessions.
- Recommendations.
- Audit logs.

Verify foreign keys and relationships.

Verify that private data is scoped to the correct user.

Verify append-only behavior for the tables where it is implemented.

Never query secret values.

### Suite 9 — Evaluation and recommendation

Test:

- Evaluation creation.
- Evaluation model version.
- Missing parameter handling.
- Weight normalization.
- Coverage floor.
- Confidence calculation.
- Evidence quality.
- Source trust.
- Stale evidence.
- Conflicting evidence.
- Immutable evaluation history.
- Comparison session creation.
- Maximum active session constraints.
- Variant count limits.
- Category lock.
- Hard-constraint filtering.
- Deterministic ranking.
- Recommendation retrieval.

Use actual project fixtures and thresholds. Do not invent test values.

### Suite 10 — Frontend functionality

Test:

- Login and logout.
- User dashboard.
- User profile.
- Product search.
- Product detail.
- Evidence display.
- Evaluation display.
- Comparison.
- Recommendation.
- Extension handoff.
- Loading states.
- Empty states.
- Error states.
- Expired session handling.
- API failure handling.

### Suite 11 — Security and authorization

Test:

- Unauthenticated API access.
- User role escalation.
- Cross-user resource access.
- Admin endpoint restrictions.
- SQL injection resistance through parameterized queries.
- Input validation.
- XSS-sensitive output.
- CSRF.
- Refresh-token replay.
- Rate-limit enforcement.
- Sensitive log redaction.
- Private evidence access.
- Idempotency replay.
- File upload validation, if implemented.

Do not conduct destructive, denial-of-service, external-target, or production security testing.

### Suite 12 — Reliability and recovery

Test:

- Background task retry.
- Duplicate job submission.
- Worker restart behavior.
- Beat health.
- Redis availability behavior.
- PostgreSQL backup.
- PostgreSQL restore drill.
- SeaweedFS object backup/recovery.
- Migration from clean database.
- Migration from previous schema.
- Append-only trigger validation.
- Application restart.
- Container restart.

Never delete production or development volumes as part of routine tests.

### Suite 13 — Performance and closed-beta readiness

Test:

- Health endpoint response.
- Readiness endpoint response.
- Catalog retrieval.
- Product detail retrieval.
- Cached evaluation retrieval.
- Comparison retrieval.
- Recommendation retrieval.
- Concurrent login.
- Concurrent user requests.
- API rate limiting.
- Frontend initial load.

Use existing performance targets and actual project thresholds. Record test environment, number of requests, concurrency, duration, average, median and p95 where available.

Do not present a small smoke test as a production-scale load test.

---

# 5. Database verification appendix

Include a dedicated appendix with copy-paste-ready, read-only SQL commands.

Requirements:

1. Use actual table and column names.
2. Include the correct database/schema context.
3. Explain what each query validates.
4. Include safe example filtering by user ID or test account.
5. Avoid secret columns.
6. Never use DELETE, DROP, TRUNCATE, UPDATE or INSERT in the normal verification queries.
7. Where a test requires writing data, perform it through the supported application UI/API, not by manually inserting records.
8. Clearly label any SQL query that depends on a particular test record.

Where possible, also provide corresponding Docker commands for entering PostgreSQL using the existing `desktop-linux` Docker context.

---

# 6. Test execution tracking

At the beginning of the manual testing report, include:

- Project name.
- Product version.
- Repository branch.
- Test environment.
- Tester.
- Execution date.
- Build/commit identifier.
- Test scope.
- Exclusions.
- Prerequisites.

Include a test execution summary:

| Suite | Total | Pass | Fail | Blocked | Not Run |
|---|---:|---:|---:|---:|---:|

Leave results blank for tests that have not been executed.

Provide a defect tracking table:

| Defect ID | Test Case | Description | Severity | Status | Evidence |
|---|---|---|---|---|---|

Provide a final acceptance checklist.

Acceptance must be evidence-based. Do not declare the project ready merely because all containers are healthy.

---

# 7. Documentation quality requirements

Both documents must:

- Be comprehensive and technically accurate.
- Be suitable for printing and presenting to a project lead.
- Use consistent headings and terminology.
- Include a table of contents.
- Include Mermaid diagrams.
- Include readable tables.
- Use numbered procedures.
- Include actual routes, endpoint names, table names and service names.
- Explain technical terms where necessary.
- Avoid unnecessary marketing language.
- Avoid unsupported claims.
- Clearly separate implemented, partially implemented, planned, and unverified capabilities.
- Include source-code references or file paths for important implementation claims.
- Use actual current implementation details instead of generic architecture assumptions.

Do not expose:

- API keys.
- Passwords.
- JWT secrets.
- Refresh tokens.
- Cookie values.
- Password hashes.
- Database credentials.
- Private customer data.
- Personal email addresses from real accounts.

Use clearly identified synthetic test accounts and example data.

---

# 8. Important safety and implementation constraints

This is a documentation and manual-test planning task.

- Do not modify backend source code.
- Do not modify frontend source code.
- Do not modify browser extension source code.
- Do not modify migrations.
- Do not modify Docker Compose configuration.
- Do not modify environment files.
- Do not change dependencies.
- Do not create or delete database records while inspecting.
- Do not reset the database.
- Do not delete Docker volumes.
- Do not recreate PostgreSQL, Redis or SeaweedFS.
- Do not run destructive SQL.
- Do not expose secrets.
- Do not stage, commit or push Git changes.
- Preserve all existing uncommitted changes.
- Do not run the tests in a way that alters existing user data.

Use read-only inspection wherever possible.

If a test requires creating records, document the steps for a dedicated synthetic test account and clearly separate those execution steps from the read-only repository inspection.

Use the existing Docker Desktop context:

`docker --context desktop-linux`

Do not switch to the default Docker context or start/install host Docker Engine.

Do not create another Python virtual environment. If Python commands are required, use the existing shared environment:

`/home/swayam/AI_World/Environments/env_genai/bin/python`

---

# 9. Final output and verification

Create exactly these two primary documents:

1. `docs/manual-testing/REVIEW_MASTER_SYSTEM_WALKTHROUGH.md`
2. `docs/manual-testing/REVIEW_MASTER_MANUAL_TEST_CASES.md`

You may create supporting diagrams or a small index only if genuinely necessary. Do not create multiple competing versions of the same documents.

After writing:

1. Re-read both documents.
2. Verify all referenced routes and table names against source code.
3. Verify Mermaid syntax.
4. Check that no secrets or real user data were included.
5. Check that all test cases have the required fields.
6. Check that the walkthrough and test report use consistent terminology.
7. Verify that no application source files were modified.
8. Verify that no Git changes were staged, committed or pushed.

## Final response required

Report:

- The two exact file paths.
- What each document contains.
- Number of test cases created.
- Number of implemented features documented.
- Number of incomplete or unverified features identified.
- Important gaps discovered in admin functionality, onboarding, extension ingestion, dashboard isolation and database persistence.
- Any areas where repository evidence was insufficient.
- Confirmation that application source code, database contents, Docker volumes and Git history were not changed.

Do not claim a feature is functional unless you verified its implementation.

The objective is to give me two trustworthy documents that I can use to manually test Review Master from the administrator's first action through a user's extension-based product submission, database persistence, and frontend retrieval, and confidently explain the complete system to my project lead.
flowchart TD
    subgraph Clients["Clients Layer"]
        Ext["Chromium Extension (MV3)<br/>Popup + Content Script<br/>Host: https://amazon.in/*"]
        Web["Web Frontend<br/>React 18 + Vite + TypeScript<br/>Port: 5173"]
    end

    subgraph Gateway["Edge & Ingress"]
        CORS["FastAPI CORS & Security Middleware<br/>Allowed: http://localhost:5173"]
        RateLimit["Redis-Backed Token Bucket<br/>Rate Limiting"]
    end

    subgraph Backend["Core Application Services (rm-backend:8000)"]
        AuthRouter["Auth & Session API<br/>/api/v1/auth"]
        ListingRouter["Ingestion & Listings API<br/>/api/v1/listings"]
        IdentityRouter["Identity Resolution API<br/>/api/v1/identity"]
        CatalogRouter["Catalog & Search API<br/>/api/v1/products"]
        CompareRouter["Comparison Engine API<br/>/api/v1/comparisons"]
        RecRouter["Recommendation API<br/>/api/v1/recommendations"]
        EvalRouter["Evaluation Engine API<br/>/api/v1/evaluations"]
        AdminRouter["Admin & Audit API<br/>/api/v1/admin"]
        TokenRouter["Import Tokens API<br/>/api/v1/import-tokens"]
    end

    subgraph AsyncProcessing["Asynchronous Workers"]
        Worker["Celery Worker (rm-worker)<br/>Ingestion, Entity Resolution,<br/>Evaluation Precalc"]
        Beat["Celery Beat (rm-beat)<br/>Scheduled Health & Tasks"]
        Broker["Redis (rm-redis:6380)<br/>DB 0: Cache / Rate Limit<br/>DB 1: Broker | DB 2: Results"]
    end

    subgraph Storage["Persistent Data Tier"]
        PG["PostgreSQL 17.4 (rm-postgres:5433)<br/>Alembic Revision 0012<br/>Append-Only Immutability Triggers"]
        S3["SeaweedFS S3 (rm-objectstore:8333)<br/>Bucket: rm-evidence<br/>Raw HTML & JSON Payloads"]
        Mail["Mailpit (rm-mailpit:8025/1025)<br/>Local SMTP & Email Catcher"]
    end

    Ext -->|"1. Ingest Payload (POST /listings/ingest)"| ListingRouter
    Ext -->|"2. Create Handoff (POST /import-tokens)"| TokenRouter
    Ext -.->|"Open Browser Tab with Code"| Web
    Web -->|"3. Consume Handoff (POST /import-tokens/consume)"| TokenRouter
    Web -->|"4. REST APIs (JWT / Cookies / CSRF)"| Gateway
    Gateway --> AuthRouter & ListingRouter & IdentityRouter & CatalogRouter & CompareRouter & RecRouter & EvalRouter & AdminRouter

    ListingRouter -->|"Enqueue Job"| Broker
    Broker -->|"Pull Task"| Worker
    Worker -->|"Store Raw Evidence"| S3
    Worker -->|"Resolve & Persist Entities"| PG
    AuthRouter -->|"Record Audit & Sessions"| PG
    CompareRouter & RecRouter & EvalRouter & AdminRouter --> PG
    AuthRouter -.->|"Catch Verification Emails"| Mail
```

### 2.2 Container Inventory & Networking

| Container Name | Base Image / Build Target | Host Port | Internal Port | Primary Responsibility |
|:---|:---|:---:|:---:|:---|
| **`rm-postgres`** | `postgres:17.4-alpine` | `5433` | `5432` | Canonical relational persistence, foreign key integrity, append-only triggers. |
| **`rm-redis`** | `redis:7.4-alpine` | `6380` | `6379` | Token-bucket rate limiting, caching, Celery task broker (`db 1`), Celery results (`db 2`). |
| **`rm-objectstore`** | `chrislusf/seaweedfs` | `8333` | `8333` | S3-compatible raw evidence storage (`rm-evidence` bucket). |
| **`rm-mailpit`** | `axllent/mailpit:v1.33` | `8025`, `1025` | `8025`, `1025` | Local SMTP mock catcher (Web UI on 8025, SMTP on 1025). |
| **`rm-backend`** | `review-master-backend:dev` | `8000` | `8000` | FastAPI application exposing `/api/v1` endpoints with OpenAPI documentation. |
| **`rm-worker`** | `review-master-backend:dev` | None | None | Celery worker executing ingestion pipelines, entity resolution, and evaluations. |
| **`rm-beat`** | `review-master-backend:dev` | None | None | Celery beat scheduler for maintenance tasks. |
| **`rm-frontend`** | `frontend:dev` (Node/Vite) | `5173` | `5173` | Single-page application providing user and admin interfaces. |

---

## 3. User Roles and Permissions Matrix

Review Master enforces Role-Based Access Control (RBAC) via the `roles`, `permissions`, and `role_permissions` relational tables.

### 3.1 Role Hierarchy & Capabilities

```
+-----------------------------------------------------------------------------------+
| Role               | Key Assigned Permissions                                     |
+-----------------------------------------------------------------------------------+
| admin              | AUDIT_READ, ROLES_MANAGE, IDENTITY_MANAGE,                   |
|                    | EVALUATION_WRITE, CATALOG_WRITE, COMPARISON_WRITE, ...       |
+--------------------+--------------------------------------------------------------+
| expert_reviewer    | CATALOG_WRITE, EVALUATION_WRITE, REVIEWS_WRITE,               |
|                    | COMPARISON_WRITE, CATALOG_READ, REVIEWS_READ                 |
+--------------------+--------------------------------------------------------------+
| public_reviewer    | REVIEWS_WRITE, CATALOG_READ, REVIEWS_READ, COMPARISON_WRITE   |
+--------------------+--------------------------------------------------------------+
| consumer (Default) | CATALOG_READ, REVIEWS_READ, COMPARISON_READ,                |
|                    | COMPARISON_WRITE                                             |
+--------------------+--------------------------------------------------------------+
| api_consumer       | CATALOG_READ, REVIEWS_READ, COMPARISON_READ                  |
+-----------------------------------------------------------------------------------+
```

### 3.2 Detailed Permission Mapping

| Operational Domain | Permission Key | Consumer | Expert Reviewer | Admin | Backend Route Guard |
|:---|:---|:---:|:---:|:---:|:---|
| **Catalog Browsing** | `catalog:read` | Yes | Yes | Yes | `require_permissions(Permission.CATALOG_READ)` |
| **Catalog Mutation** | `catalog:write` | No | Yes | Yes | `require_permissions(Permission.CATALOG_WRITE)` |
| **Reviews Consumption** | `reviews:read` | Yes | Yes | Yes | `require_permissions(Permission.REVIEWS_READ)` |
| **Reviews Submission** | `reviews:write` | No | Yes | Yes | `require_permissions(Permission.REVIEWS_WRITE)` |
| **Comparison Sessions**| `comparison:read/write`| Yes | Yes | Yes | `require_permissions(Permission.COMPARISON_WRITE)` |
| **Evaluation Publishing**| `evaluation:write` | No | No | Yes | `require_permissions(Permission.EVALUATION_WRITE)` |
| **Identity Resolution**| `identity:manage` | No | No | Yes | `require_permissions(Permission.IDENTITY_MANAGE)` |
| **Security Audit Logs**| `audit:read` | No | No | Yes | `require_permissions(Permission.AUDIT_READ)` |
| **API Key Provisioning**| `roles:manage` | No | No | Yes | `require_permissions(Permission.ROLES_MANAGE)` |

---

## 4. Administrator Workflow

### 4.1 Initial Admin Provisioning
Review Master does **not** allow self-registration as an Administrator via the public API. Admin privileges are provisioned via:
1. **Idempotent Database Seed Script:** Executing `python -m app.db.seed` within the backend container inserts the canonical roles and seeds the baseline system state.
2. **Direct CLI / Database Role Assignment:** A user registered via `POST /api/v1/auth/register` can be upgraded to the `admin` role by linking the user ID to the `admin` role in `user_roles`.

### 4.2 Administrator Capabilities & Implemented Routes
The backend provides the following protected administrative routes under `/api/v1/admin`:
- **Audit Log Inspection (`GET /api/v1/admin/audit-logs`):** Paginated, tamper-evident audit logs capturing actor IDs, client IP addresses, target entities, actions, and timestamps.
- **API Key Issuance (`POST /api/v1/admin/api-keys`):** Generates high-entropy API keys for programmatic consumers, hashing keys with SHA-256 before database storage.
- **API Key Revocation (`DELETE /api/v1/admin/api-keys/{key_hash}`):** Atomically revokes consumer API keys.
- **Identity Review Queue (`GET /api/v1/identity/review-queue`, `POST /approve`, `POST /reject`):** Allows an administrator to inspect ambiguous product matches flagged during ingestion and manually bind or split product identities.
- **Evaluation Model Publishing (`POST /api/v1/evaluations/models/{model_id}/versions/{version_id}/publish`):** Transitions a draft evaluation scoring model into `published` status. Once published, the database trigger permanently freezes the model from further updates.

> [!NOTE]
> **Implementation Honest Disclosure:** The React admin portal (`/admin/users`) currently renders a local mock table for administrative user role assignment with explicit notice: *"Sample users. Real accounts will come from Google sign-in once the database exists."* Administrative user CRUD via REST is not part of the V1 API contract; users self-register as consumers, and role elevations are performed via database or API keys.

---

## 5. New User Onboarding Workflow

### 5.1 Registration Flow
1. **Frontend Initiation:** The user navigates to `http://localhost:5173/signup` and provides:
   - Full Name (`display_name`)
   - Email Address (`email`)
   - Password (minimum 8 characters, requiring mixed case, numbers, and symbols)
2. **Backend Submission:** The frontend issues `POST /api/v1/auth/register`.
3. **Argon2id Hashing:** The backend hashes the password using memory-hard Argon2id (`app.core.security.hash_password`).
4. **Role Assignment:** The user is persisted in the `users` table with `is_active = True` and atomically assigned the `consumer` role in `user_roles`.
5. **Token Generation:** 
   - A short-lived (15-minute) signed JWT Access Token is generated containing `sub`, `email`, `display_name`, and `roles`.
   - A cryptographically random 256-bit Refresh Token is generated; its SHA-256 digest is persisted in `user_sessions`.
   - An anti-CSRF token is generated.
6. **Cookie & Header Delivery:**
   - The Refresh Token is written as an `HttpOnly`, `SameSite=Lax`, `Path=/api/v1/auth` cookie.
   - The anti-CSRF token is written as a readable cookie `rm_csrf_token`.
   - The response body returns the JWT Access Token and User profile object.
7. **Audit Logging:** An immutable record is inserted into `audit_logs` (`actor_type="user"`, `action="auth.register"`, `status="success"`).

### 5.2 Email Verification & Mailpit Integration
In local development, Mailpit (`http://localhost:8025`) captures all outbound SMTP traffic from `rm-backend` on port `1025`. While initial consumer login is activated upon registration in V1, Mailpit catches notification alerts, price drop alerts, and verification messages without leaking emails to the public internet.

---

## 6. User Login and Authentication Deep Dive

### 6.1 Authentication Sequence Diagram

```mermaid
sequenceDiagram
    autonumber
    actor User as User Browser (React)
    participant API as FastAPI Backend (rm-backend)
    participant Redis as Redis (rm-redis)
    participant DB as PostgreSQL (rm-postgres)

    User->>API: POST /api/v1/auth/login {email, password}
    Note over API: Check rate limit (10 req/min)
    API->>Redis: Check token bucket (auth:login:<ip>)
    Redis-->>API: Allowed
    API->>DB: SELECT * FROM users WHERE email = ?
    DB-->>API: User record (Argon2id hash)
    Note over API: Verify password with Argon2id
    API->>DB: INSERT INTO user_sessions (token_family, refresh_token_hash, expires_at)
    API->>DB: INSERT INTO audit_logs (action="auth.login", status="success")
    DB-->>API: OK
    Note over API: Generate JWT Access Token (15m)<br/>Generate Refresh Token (7d)<br/>Generate Anti-CSRF Token
    API-->>User: 200 OK + Set-Cookie (HttpOnly refresh_token, rm_csrf_token) + JSON {access_token, user}

    Note over User,API: Token Refresh Cycle (Access Token Expired)
    User->>API: POST /api/v1/auth/refresh (Cookie: refresh_token, Header: X-CSRF-Token)
    Note over API: Validate CSRF token match
    API->>DB: SELECT * FROM user_sessions WHERE refresh_token_hash = ? FOR UPDATE
    DB-->>API: Session record
    alt Session is revoked (Token Reuse Detected!)
        Note over API: Breach detected! Revoke entire token family
        API->>DB: UPDATE user_sessions SET is_revoked = true WHERE token_family = ?
        API->>DB: INSERT INTO audit_logs (action="auth.refresh_reuse_detected", status="warning")
        API-->>User: 401 Unauthorized (Token reuse detected, session terminated)
    else Session is valid
        Note over API: Atomic rotation
        API->>DB: UPDATE user_sessions SET is_revoked = true (old session)
        API->>DB: INSERT INTO user_sessions (new refresh_token_hash, same token_family)
        API-->>User: 200 OK + Set-Cookie (new refresh_token) + JSON {new_access_token}
    end
```

### 6.2 Security Controls
- **Argon2id Password Hashing:** Resistant to GPU/ASIC brute-force cracking.
- **Pessimistic Row-Level Locking:** During refresh token rotation, `SELECT ... FOR UPDATE` serializes concurrent requests, eliminating race conditions.
- **Token Family Revocation:** If a previously used refresh token is presented again (indicating token theft), the backend revokes the entire `token_family`, locking out the attacker immediately.
- **Anti-CSRF Protection:** Double-submit cookie pattern (`rm_csrf_token` cookie compared against `X-CSRF-Token` header) protects ambient cookie endpoints.

---

## 7. Dashboard State & User Data Isolation

### 7.1 Shared Canonical Catalog vs. User-Private Isolation
Review Master maintains a strict boundary between public canonical product knowledge and private consumer data:

| Entity Type | Storage Table | Visibility Scope | Isolation Mechanism |
|:---|:---|:---:|:---|
| **Categories, Families, Products, Variants** | `categories`, `products`, `variants` | **Global Public** | Shared catalog readable by any authenticated or guest user. |
| **Deterministic Evaluations & Scores** | `evaluations`, `parameter_results` | **Global Public** | Immutable, reproducible evaluation scores shared across all users. |
| **Evidence & Review Intelligence** | `evidence_records`, `reviews` | **Global Public** | Raw marketplace evidence and synthesized summaries. |
| **Comparison Sessions & Items** | `comparison_sessions`, `comparison_items` | **Strictly Private** | Bound to `user_id`. Queries filter by `user_id == current_user.id`. Max 2 active sessions. |
| **Listing Ingestion History** | `ingestion_jobs` | **Strictly Private** | User who submitted the ingestion owns the job tracking status. |
| **Authentication Sessions** | `user_sessions` | **Strictly Private** | Token families and refresh tokens tied exclusively to the user ID. |

### 7.2 The New User Dashboard Experience
When a brand-new user registers and opens the web application:
1. **Explore / Catalog:** Populated with the full canonical catalog (e.g., iPhone 15 Pro, Samsung Galaxy S24, OnePlus 12, MacBook Pro, SanDisk Extreme SSD).
2. **Saved / Library:** Completely empty (`[]`). No products are bookmarked.
3. **Comparisons (`/app/compare`):** Shows `0` active sessions. The user is prompted to create their first comparison session.
4. **Data Isolation Invariant:** User A cannot view, modify, or archive User B's comparison sessions. Attempting to query `GET /api/v1/comparisons/{session_id}` where `session.user_id != caller.id` returns `403 Forbidden`.

---

## 8. Browser Extension Workflow

The Review Master extension is a Manifest V3 Chromium extension located in `extension/`.

### 8.1 Extension Loading & Detection
1. **Unpacked Installation:** Open Chrome/Edge at `chrome://extensions`, enable **Developer mode**, click **Load unpacked**, and select the `extension/` directory.
2. **Target Matching:** The extension declares `host_permissions: ["https://www.amazon.in/*", "https://amazon.in/*"]` and activates on any Amazon India product listing.
3. **Execution Context:** The extension runs with `activeTab`, `scripting`, and `storage` permissions.

### 8.2 Extraction Engine (`content-script.js` & `extractor.mjs`)
When the user clicks the extension icon on an Amazon India smartphone page:
- **Title & Brand Extraction:** Scrapes `#productTitle` and normalizes manufacturer names.
- **Technical Specifications:** Traverses `#productDetails_techSpec_section_1` and `#poExpander` table rows to extract RAM, storage, display size, processor, and OS.
- **ASIN & Pricing:** Captures canonical ASIN from URL/metadata and extracts current INR price from `.a-price-whole`.
- **Validation Contract:** Validates extracted fields against the smartphone extraction schema (`extension/src/schema-validator.mjs`), flagging warnings if critical parameters (e.g., RAM or battery) are missing.

### 8.3 Ingestion Submission & Secure Single-Use Handoff

```mermaid
sequenceDiagram
    autonumber
    actor User as User on Amazon.in
    participant Ext as Extension Popup (popup.js)
    participant API as Backend (rm-backend:8000)
    participant Front as Web App (React:5173)

    User->>Ext: Click "Extract Details"
    Ext->>Ext: Scrape DOM & Validate Schema
    Ext-->>User: Display summary & extracted JSON

    User->>Ext: Click "Submit to Review Master"
    Ext->>API: POST /api/v1/listings/ingest {source: "amazon_in", payload: {...}}
    API-->>Ext: 202 Accepted {job_id: "uuid-123", status: "queued"}

    loop Poll Job Status (Interval: 1.5s)
        Ext->>API: GET /api/v1/ingestion-jobs/uuid-123
        API-->>Ext: {status: "completed", resolved_variant_id: "var-456"}
    end

    User->>Ext: Click "Open in Review Master"
    Note over Ext,API: Request Single-Use Import Handoff Token
    Ext->>API: POST /api/v1/import-tokens {job_id: "uuid-123", context_data: {asin: "..."}}
    Note over API: Generate 256-bit URL-safe token<br/>Persist SHA-256 hash in import_tokens table (15m expiry)
    API-->>Ext: 201 Created {import_code: "raw_token_xyz"}

    Ext->>Front: Open chrome.tabs.create("http://localhost:5173/app/import?code=raw_token_xyz")
    Note over Front: Immediately scrub code from URL bar!<br/>window.history.replaceState(null, '', '/app/import')
    Front->>API: POST /api/v1/import-tokens/consume {import_code: "raw_token_xyz"}
    Note over API: SELECT * FROM import_tokens WHERE token_hash = ? FOR UPDATE<br/>Check expiration & revocation<br/>Mark used_at = NOW() (Replay Prevention!)
    API-->>Front: 200 OK {status: "consumed", payload: {...}, job_status: "completed"}
    Front-->>User: Render verified imported listing & trigger catalog matching
```

---

## 9. Product Ingestion & Processing Lifecycle

```mermaid
flowchart TD
    A["Raw Marketplace Data<br/>(Extension or API Ingest)"] --> B["FastAPI /listings/ingest"]
    B --> C["Generate SHA-256 Payload Hash<br/>Compute Idempotency Key"]
    C --> D["Persist IngestionJob (status='queued')<br/>in PostgreSQL"]
    D --> E["Dispatch Celery Task<br/>process_listing_ingestion"]
    E --> F["rm-worker picks task from Redis"]
    F --> G["Archive Raw Payload in SeaweedFS S3<br/>Bucket: rm-evidence"]
    G --> H["Identity Resolution Engine<br/>(Deterministic Hierarchical Matcher)"]
    
    H -->|Exact Match Found| I["Link to Existing Canonical Variant"]
    H -->|Ambiguous Match / Low Confidence| J["Create Pending Identity Mapping<br/>Enqueue to identity_review_queue"]
    H -->|New Product Confirmed| K["Create ProductFamily -> Product -> Variant"]
    
    I & K --> L["Extract & Normalize Attributes<br/>(RAM, Storage, Display, Battery)"]
    L --> M["Persist Listing & Offer in PostgreSQL<br/>(price, currency, availability)"]
    M --> N["Trigger Evaluation Recalculation Task"]
    N --> O["Mark IngestionJob 'completed'"]
```

---

## 10. Database Architecture & Immutability Lifecycle

### 10.1 Entity-Relationship Overview

```mermaid
erDiagram
    categories ||--o{ product_families : contains
    product_families ||--o{ products : groups
    products ||--o{ variants : provides
    variants ||--o{ listings : mapped_from
    marketplaces ||--o{ listings : hosts
    listings ||--o{ offers : prices
    variants ||--o{ evaluations : evaluated_by
    evaluation_models ||--o{ evaluation_model_versions : versions
    evaluation_model_versions ||--o{ evaluations : calculated_under
    evaluations ||--o{ parameter_results : details
    users ||--o{ user_sessions : authenticates
    users ||--o{ comparison_sessions : owns
    comparison_sessions ||--o{ comparison_items : contains
    variants ||--o{ comparison_items : references
    users ||--o{ recommendations : requests
```

### 10.2 Table Inventory & Storage Domains
1. **Catalog Domain:** `categories`, `product_families`, `products`, `variants`, `attributes`, `variant_attribute_values`.
2. **Marketplace Domain:** `marketplaces`, `listings`, `offers`, `price_history`.
3. **Evidence Domain:** `evidence_records`, `evidence_quality_scores`, `reviews`, `review_summaries`.
4. **Evaluation Domain:** `evaluation_models`, `evaluation_model_versions`, `evaluations`, `parameter_results`.
5. **Comparison Domain:** `comparison_sessions`, `comparison_items`.
6. **Recommendation Domain:** `recommendations`.
7. **Identity & Auth Domain:** `users`, `roles`, `permissions`, `user_roles`, `role_permissions`, `user_sessions`, `api_keys`, `audit_logs`, `import_tokens`, `ingestion_jobs`.

### 10.3 Database-Level Immutability (Migration 0011)
To prevent retrospective audit tampering and guarantee mathematical reproducibility:
- **Append-Only Trigger Function:** PostgreSQL function `prevent_append_only_modification()` raises an exception on direct `UPDATE` or `DELETE`.
- **Protected Tables:**
  - `evaluations`: Evaluation scores are historically immutable.
  - `parameter_results`: Sub-parameter evidence and scores cannot be altered.
  - `evaluation_model_versions`: Published model parameters and mathematical weights are frozen upon release.

---

## 11. Database Storage & Retrieval Examples (Read-Only SQL)

All queries below are safe, read-only SQL commands executable against `rm-postgres`.

### 11.1 Verify Current Alembic Migration Head
```sql
SELECT version_num FROM alembic_version;
```
*Expected Output:* `0012_b10_comparison_recommendations`

### 11.2 Inspect Seeded Product Catalog
```sql
SELECT 
    c.key AS category,
    f.name AS family,
    p.name AS product,
    v.sku_label,
    v.id AS variant_id
FROM variants v
JOIN products p ON v.product_id = p.id
JOIN product_families f ON p.family_id = f.id
JOIN categories c ON f.category_id = c.id
ORDER BY c.key, p.name, v.sku_label;
```

### 11.3 Inspect Active Published Evaluation Models
```sql
SELECT 
    m.name AS model_name,
    m.category,
    v.version,
    v.status,
    v.published_at
FROM evaluation_models m
JOIN evaluation_model_versions v ON m.id = v.model_id
ORDER BY m.category, v.version;
```

### 11.4 Inspect Immutability Trigger Protection
```sql
SELECT 
    event_object_table AS table_name,
    trigger_name,
    action_statement
FROM information_schema.triggers
WHERE trigger_name LIKE '%immutability%' OR trigger_name LIKE '%prevent%'
ORDER BY event_object_table;
```

### 11.5 Inspect User Comparison Sessions & Item Isolation
```sql
SELECT 
    s.id AS session_id,
    s.user_id,
    s.title,
    s.status,
    COUNT(i.id) AS item_count,
    s.created_at
FROM comparison_sessions s
LEFT JOIN comparison_items i ON s.id = i.session_id
GROUP BY s.id, s.user_id, s.title, s.status, s.created_at
ORDER BY s.created_at DESC;
```

### 11.6 Inspect Security Audit Logs
```sql
SELECT 
    id,
    actor_type,
    actor_id,
    action,
    target_type,
    status,
    created_at
FROM audit_logs
ORDER BY created_at DESC
LIMIT 10;
```

---

## 12. Frontend-to-Database End-to-End Retrieval Mapping

| Frontend View / Component | API Endpoint Triggered | Backend Service / Handler | Database Query / Tables Involved | Rendered UI Elements |
|:---|:---|:---|:---|:---|
| **Explore / Landing** (`/app`) | `GET /api/v1/products` | `CatalogSearchService.list_products` | `products` JOIN `variants` JOIN `offers` | Product card grid, category pills, price tags. |
| **Search Page** (`/app/search`) | `GET /api/v1/products/search?q=...` | `CatalogSearchService.search_catalog` | Full-text query on `products.name`, `variants.sku_label` | Filtered product listing, facet counters. |
| **Product Detail** (`/app/products/:id`) | `GET /api/v1/products/{id}`, `GET /evaluations/variant/{vid}` | `CatalogService`, `EvaluationService.get_variant_evaluation` | `products`, `variants`, `evaluations`, `parameter_results` | Radar score, parameter breakdown, specs table. |
| **Compare Page** (`/app/compare`) | `GET /api/v1/comparisons/{id}/matrix` | `ComparisonService.get_comparison_matrix` | `comparison_sessions`, `comparison_items`, `evaluations`, `offers` | Side-by-side spec & evaluation matrix table. |
| **Recommendations** (`/app/recommendations`) | `POST /api/v1/recommendations` | `RecommendationService.generate_recommendations` | `ConstraintEngine`, `RecommendationRankingService`, `variants` | Top recommended product cards, exclusion reasons. |
| **Import Handoff** (`/app/import?code=...`) | `POST /api/v1/import-tokens/consume` | `import_tokens.consume_import_token` | `import_tokens` (FOR UPDATE), `ingestion_jobs` | Parsed JSON preview, catalog matching badge. |
| **Admin Audit** (`/admin/audit`) | `GET /api/v1/admin/audit-logs` | `OperationsRepository.list_audit_logs` | `audit_logs` ORDER BY `created_at` DESC | Security audit event table, actor IP, status badge. |

---

## 13. Evaluation, Comparison & Recommendation Engine

### 13.1 Deterministic Evaluation Engine (Module 9 & 10)
- **Scoring Pipeline:** Evaluations calculate scores on a 0.0–10.0 scale based on weighted category parameters (e.g., Performance, Display Quality, Battery Endurance, Build Quality).
- **Confidence Floor Rule:** If available evidence covers less than the required parameter threshold, the evaluation confidence is downgraded. Missing parameters are explicitly marked as `UNKNOWN` rather than assigned arbitrary zeros or inflated defaults.
- **Cache & Reuse:** Repeated requests for identical variant evaluations reuse cached database evaluations unless explicit recalculation is requested.

### 13.2 Comparison Matrix Engine (Module 11)
- **Category Invariance:** Variants from different categories (e.g., a Smartphone and an External SSD) cannot be added to the same comparison session (`ComparisonValidationError: Cross-category comparison rejected`).
- **Slot Limit:** Maximum 5 variants per comparison session. Maximum 2 active comparison sessions per user account.
- **Strict Separation of Concerns:** The comparison matrix displays scores, confidence ratings, live market prices, and community sentiment in isolated columns without conflating them into a single opaque number.

### 13.3 Requirement-Based Recommendation Engine (Module 12)
1. **Query Parsing:** Natural language input (e.g., *"Smartphone under 50000 with 12GB RAM and 5G"*) is parsed into hard constraints (`max_price: 50000`, `min_ram: 12`, `supports_5g: true`).
2. **Three-Valued Hard Constraint Filtering:** 
   - `PASS`: Candidate definitively satisfies the constraint.
   - `FAIL`: Candidate definitively violates the constraint.
   - `UNKNOWN`: Candidate lacks attribute data.
   - *Rule:* Products with any `FAIL` outcome are strictly excluded.
3. **Deterministic Multi-Tier Ranking:** Eligible products are ranked via:
   - Primary: Overall Evaluation Score (Descending)
   - Secondary: Evidence Coverage Ratio (Descending)
   - Tertiary: Confidence Score (Descending)
   - Tie-Breaker: Canonical Variant UUID (Ascending) for bitwise reproducibility.
4. **Traceable Explanations:** Explanations cite concrete stored parameter results (e.g., *"Ranked #1 due to superior Display Score (9.2/10) and verified 120Hz LTPO AMOLED evidence"*).

---

## 14. Current Limitations & Known Implementation Gaps

| Capability | Intended Production Design | Current V1 Implementation State | Workaround / Testing Procedure |
|:---|:---|:---|:---|
| **Admin User CRUD UI** | Administrative portal to create, edit, deactivate users and modify roles via UI. | Frontend `/admin/users` uses local mock data (`adminData.ts`). Backend has no user creation route under `/admin`. | Register users via public `/signup` (`POST /api/v1/auth/register`), then elevate roles via direct database assignment in `user_roles`. |
| **OAuth2 / Google Sign-In** | One-click Google Sign-In with real Google ID token verification. | Client-side Google Identity Services button with mock fallback when client ID is unset. | Use native email/password authentication (`/signup` and `/login`) with Argon2id hashing. |
| **Amazon Scraping Dynamic DOM** | Headless automated crawler parsing live Amazon pages dynamically. | Chromium extension content script extracts from active browser DOM where the user is already authenticated. | Load extension in browser, navigate to real Amazon India smartphone product page, click extension popup. |
| **LLM Provider Dependency** | Cloud LLM integration (OpenAI/Anthropic) for natural language requirement parsing. | Deterministic regex/heuristic fallback parser (`RequirementParserService`) when LLM endpoint is offline. | Natural language queries parse seamlessly via built-in deterministic rule extraction. |

---

## 15. Project Lead Demonstration Script (15–25 Minutes)

### Phase 1: Infrastructure & Health Verification (3 Minutes)
1. **Terminal Inspection:**
   ```bash
   docker compose ps
   ```
   *Lead Discussion Point:* Highlight that all 8 microservice containers are up, healthy, and isolated on separate internal ports.
2. **Backend API Docs:** Open `http://localhost:8000/docs`.
   *Lead Discussion Point:* Walk through the modular OpenAPI router groups (`auth`, `catalog`, `comparisons`, `recommendations`, `evaluations`, `admin`).
3. **Mailpit UI:** Open `http://localhost:8025`.
   *Lead Discussion Point:* Demonstrate local SMTP isolation catching notifications without external network leakage.

### Phase 2: User Onboarding & Session Security (4 Minutes)
1. **User Registration:** Navigate to `http://localhost:5173/signup`.
   - Register user: `lead_demo@reviewmaster.local` / `DemoSecure#2026`.
2. **Inspect Token Issuance:** Open Browser DevTools → Application → Cookies.
   - Show `rm_csrf_token` and `HttpOnly` `refresh_token`.
3. **Verify Dashboard Isolation:** Navigate to `/app/saved` and `/app/compare`.
   - Show that saved items and comparisons start completely clean and empty for the new user.

### Phase 3: Browser Extension Extraction & Single-Use Handoff (5 Minutes)
1. **Extension Verification:** Open Chrome Extensions (`chrome://extensions`), verify Review Master MV3 is active.
2. **Amazon India Extraction:** Navigate to an Amazon India smartphone (e.g., OnePlus 12 or Samsung Galaxy S24).
   - Click extension icon → Click **"Extract Details"**.
   - Show normalized JSON, RAM, storage, and price extraction.
3. **Single-Use Import Handoff:**
   - Click **"Open in Review Master"**.
   - Watch the new tab open at `http://localhost:5173/app/import?code=...`.
   - Observe the address bar: the token is immediately scrubbed via `replaceState` to prevent token leakage in browser history.
   - Confirm backend consumes the token and renders matched catalog details.

### Phase 4: Product Comparison Engine (5 Minutes)
1. **Create Comparison Session:** Navigate to `http://localhost:5173/app/compare`.
   - Click **"New Comparison"**, title: *"Flagship Shootout"*, category: *"Smartphones"*.
2. **Add Products:** Add Samsung Galaxy S24 and OnePlus 12.
3. **Examine Comparison Matrix:**
   - Demonstrate the side-by-side view.
   - Point out that **Evaluation Scores**, **Live Prices**, **Technical Specs**, and **Community Summaries** are displayed in dedicated, un-blurred sections.
4. **Demonstrate 2-Session Limit:** Attempt to open a 3rd active comparison session. Show that the backend rejects it with `409 Conflict` until an existing session is archived.

### Phase 5: Requirement-Based Recommendations (4 Minutes)
1. **Natural Language Query:** Navigate to `http://localhost:5173/app/recommendations`.
   - Enter: *"Flagship phone under 70000 with 12GB RAM and 5G"*.
2. **Inspect Constraint Filtering:**
   - Point out the **Excluded Products** drawer showing products rejected due to `FAIL` on price or RAM.
   - Point out the **Ranked Candidates** showing deterministic ordering by score, coverage, and confidence.
3. **Traceable Explanation:** Click the top recommendation and show the evidence-grounded explanation citing concrete benchmarks.

### Phase 6: Immutability & Audit Integrity (4 Minutes)
1. **Admin Portal:** Navigate to `http://localhost:5173/admin/audit`.
   - Review security audit records capturing the login, token generation, and comparison sessions created during the demo.
2. **Database Immutability Check (Terminal):**
   ```bash
   docker exec -it rm-postgres psql -U postgres -d reviewmaster -c \
     "DELETE FROM parameter_results WHERE id = (SELECT id FROM parameter_results LIMIT 1);"
   ```
   *Lead Discussion Point:* Observe PostgreSQL trigger aborting the query: `ERROR: Append-only table: parameter_results does not allow DELETE operations`.

---

## 16. Pre-Demonstration Environment Checklist

Before commencing a live demonstration with technical leadership, verify each of the following:

- [ ] Docker engine is running with context `desktop-linux` or default daemon.
- [ ] All 8 containers are running and healthy (`docker compose ps`).
- [ ] Alembic database migrations are at head `0012_b10_comparison_recommendations`.
- [ ] Database is seeded with categories, roles, and reference products (`python -m app.db.seed`).
- [ ] Backend API responds with HTTP 200 on `curl -fsS http://localhost:8000/healthz`.
- [ ] Web frontend is accessible at `http://localhost:5173`.
- [ ] Browser extension is unpacked and enabled in Chromium.
- [ ] Mailpit web interface is accessible at `http://localhost:8025`.
- [ ] Test user account credentials are verified and ready.
- [ ] Browser cache and active sessions are cleared for a clean demonstration run.

