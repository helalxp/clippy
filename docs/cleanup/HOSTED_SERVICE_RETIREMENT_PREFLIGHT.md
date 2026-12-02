# Hosted OpenShorts Service Retirement Preflight

**Repository baseline:** 86e674e969d24f78be8a0e72ab40ecca703e471d  
**Purpose:** separate repository source retirement from the shutdown of any live hosted service or external provider account.

## 1. Owner direction

The owner has approved retiring the inherited OpenShorts hosted implementation from the Clippy repository. Clippy does not need continuity for old hosted accounts, subscriptions, OAuth grants, hosted projects or customer data. Any future Clippy cloud service must be independently designed and implemented without deriving from the separately licensed cloud/ source.

This approval concerns Clippy repository scope. It is not evidence that external infrastructure has already been shut down, nor does it cancel statutory, accounting, contractual or privacy retention duties.

## 2. What GitHub source inspection confirms

The current repository still contains:
- the cloud/ package and its separate Commercial License;
- billing, subscription, Stripe, quota, metering and managed-key modules;
- hosted auth, OAuth, API-key and account lifecycle code;
- hosted Postgres/Alembic configuration;
- R2/S3 storage, archive, restore and hosted-history behavior;
- hosted social-profile and Autopilot code;
- lifecycle email, alerts, proxy ledger and cloud analytics;
- frontend pricing, quota, account, login and trial flows;
- cloud-specific environment examples, requirements and deployment configuration.

The current repository also contains local desktop functionality that must not be mistaken for hosted functionality: local generation, local Library, local editing/rendering, reference templates, Community Highlights, Windows runtime provisioning and the per-launch desktop API security boundary.

## 3. External systems not verified by GitHub inspection

The following may exist outside the repository. Their current state is unknown from this code review:
- hosted application/domain and DNS;
- cloud compute or container hosting;
- Postgres databases, snapshots and backups;
- S3/R2 buckets, object versions and backups;
- Stripe products, customers, subscriptions, invoices, disputes and webhooks;
- Google/Twitch OAuth applications, grants and refresh tokens;
- SMTP/email delivery and lifecycle campaigns;
- OpenPanel or other analytics accounts and retained event data;
- proxy-provider balances, credentials and operational alerts;
- social-platform connected accounts and third-party integrations.

No external system is to be disabled, deleted, revoked or drained as part of a GitHub source change.

## 4. Repository retirement gates

Before Phase 3 removes hosted source:
1. Phase 2 must prove the installed desktop process cannot enter hosted mode through inherited environment variables or dotenv configuration.
2. The local backend must not import cloud-only modules during startup or ordinary local workflows.
3. Every local API route and frontend caller must be classified as preserve, replace, defer or remove.
4. Local generation, Library, editing, rendering, reference templates and Community Highlights must remain functional without cloud credentials, hosted databases or object storage.
5. Cloud-only routes and frontend screens must be disconnected and their tests updated before deleting their implementation.
6. The local dependency lockfiles and runtime build must not install cloud-only packages.
7. Required licence notices and historical operational records must be preserved in the appropriate recordkeeping location.

The current app.py still imports cloud.config from local helper paths and references hosted modules in multiple worker and route paths. Therefore cloud/ cannot yet be deleted safely.

## 5. Separate external shutdown gates

Before any live-service shutdown, the service owner must verify:
- whether any external users, customers or active subscriptions remain;
- whether any statutory, accounting, contractual or privacy retention duties apply;
- which databases, backups, object stores and logs must be retained or securely deleted;
- whether Stripe disputes, refunds, invoices or tax records remain open;
- whether OAuth clients, refresh tokens, email campaigns, domains and provider credentials are still in use;
- the order of service shutdown and the recovery/rollback window;
- evidence of completed provider-side deletion, revocation or shutdown.

Do not use repository deletion as proof that these actions occurred.

## 6. Future cloud boundary

Any future Clippy cloud capability must be designed from a clean architecture and clean implementation. It must not copy, modify or derive from the inherited cloud/ source or its separately licensed implementation. Local desktop operation must remain independent of any future cloud service.

## 7. Current status

- Repository retirement direction: APPROVED.
- Customer/account/subscription/project migration into Clippy: NOT REQUIRED.
- Current external infrastructure/customer-data state: UNVERIFIED.
- Phase 3 source deletion: BLOCKED until Phase 2 local extraction and contract tests pass.
- External infrastructure shutdown: OUT OF SCOPE for this GitHub cleanup branch and requires separate owner verification.
