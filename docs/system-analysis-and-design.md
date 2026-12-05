# AWSense — System Analysis, Design & Architecture Specification

## 1. Executive Summary & Problem Statement

Modern enterprise cloud infrastructure hosted on Amazon Web Services (AWS) generates high volumes of disparate, disconnected telemetry data:
- **CloudWatch Metrics & Logs:** High-frequency time-series data reflecting CPU utilization, network traffic, and I/O metrics.
- **AWS CloudTrail:** Immutable API audit trails tracking IAM principals, assumed roles, security group modifications, and resource lifecycle events.
- **AWS Cost Explorer & Billing:** Granular daily and monthly cost allocations, usage records, and service-level financial anomalies.
- **Application & VPC Traffic Logs:** Ingress/egress access logs, bot scrapers, and volumetric request patterns.

### The Siloed Telemetry Challenge
When monitored in isolation, these telemetry streams fail to surface complex, cross-domain incidents:
- A CloudWatch alert for high CPU may be dismissed as a batch job, missing that it originated from an unauthorized instance provisioned by a compromised credential.
- An unusual IAM login in an unused region may appear harmless unless linked to immediate security group openings and subsequent compute spin-ups.
- A sudden increase in billing may only be detected weeks later on the monthly invoice, long after an automated bot scraping attack has inflated auto-scaling groups and egress costs.

### AWSense Mission
**AWSense** bridges the gap between Cloud Security Posture Management (**CSPM**) and Cloud Financial Operations (**FinOps**). By ingesting, normalizing, and correlating heterogeneous telemetry events across time windows, AWSense detects behavioral anomalies, isolates root causes, computes an explainable composite risk score, and delivers automated remediation playbooks.

---

## 2. Requirements & Stakeholder Scope

### 2.1 Stakeholder Profiles & Scope of Interaction

| Stakeholder / Role | Primary Responsibilities | Value Delivered by AWSense | Key Touchpoints |
| :--- | :--- | :--- | :--- |
| **Cloud Security Engineer (SecOps)** | Threat detection, IAM integrity, incident containment, audit compliance | Real-time multi-signal correlation linking suspicious logins to unauthorized infrastructure changes | Security Alert Feed, Incident Timeline, Simulation Drawer |
| **FinOps Practitioner / Cost Analyst** | Cloud financial management, budget forecasting, unit economics | Proactive waste auditing (underutilized EC2, unattached EBS), bot traffic egress cost attribution | Cost Impact Charts, Recommendation Tracker, CSV Export |
| **DevOps / Site Reliability Engineer (SRE)** | System availability, performance optimization, capacity planning | Early warning of abnormal metric spikes, automated backup gap identification | Resource Inventory, Traffic Trends, Health Metric Dashboard |
| **Engineering Leadership (VP / Director)** | Governance, risk reduction, operational expenditure oversight | Unified high-level risk score, executive summary of monthly savings and posture health | Overview KPIs, AI Incident Summaries, Security Risk Gauge |

### 2.2 Functional Requirements (FR)

- **FR-1: Telemetry Ingestion & Provider Abstraction:** Ingest normalized infrastructure configurations, CloudWatch metrics, CloudTrail audit logs, Cost Explorer deltas, and web traffic logs through a provider interface. `MockTelemetryProvider` (deterministic synthetic data) is implemented; `Boto3TelemetryProvider` implements read-only AWS collection.
- **FR-2: Machine Learning Anomaly Detection:** Train an unsupervised multivariate model (`IsolationForest`) on normal baseline metric vectors (`cpu_utilization`, `network_in_bytes`, `network_out_bytes`, `request_count`) and score target rows between `0.0` and `1.0`.
- **FR-3: Temporal Event Correlation:** Group heterogeneous security, performance, and cost events within configurable time windows (default: 60 minutes) based on explicit resource IDs, IAM principals, or regional scope.
- **FR-4: Risk Scoring:** Score correlated incidents on `0–100` with severity tiers. The alert API uses the five-factor `score_risk()` when an ML score is available. See §7.2 and §7.3 for how the stored and returned scores are produced.
- **FR-5: Cloud Waste & Hygiene Auditing:** Continuously inspect EC2 instances for low CPU utilization (<15%), identify unattached EBS storage volumes, and flag stale or missing backups across RDS databases and S3 buckets.
- **FR-6: Scenario Simulation:** Provide on-demand simulation of IAM Credential Breach, Automated Bot Traffic and Resource Waste in offline sample-data mode and via `POST /api/v1/simulate`, which persists the simulated alert and any recommendations.
- **FR-7: AI Narrative & Action Generation:** Synthesize plain-English incident narratives and numbered remediation action steps leveraging OpenAI or Gemini when an API key is set, with a deterministic template otherwise.
- **FR-8: Interactive Web Dashboard:** Provide an accessible, responsive Single Page Application with client-side sorting, "Backup Gaps Only" filtering, sanitization-protected CSV data exports, and instant live/mock data toggling.

### 2.3 Non-Functional Requirements (NFR)

- **NFR-1: Performance & Latency (targets, with a synthetic ML measurement in §11):**
  - REST API responses for overview and resource queries under 200ms.
  - ML scoring of 100 datapoints under 50ms.
- **NFR-2: Security & Principle of Least Privilege:**
  - The AWS collectors require permissions for the specific read-only SDK operations they use.
  - No secrets, credentials, or proprietary tokens stored in version control or browser storage.
  - CSV exports must sanitize formula-injection control characters (`=`, `+`, `-`, `@`, `\t`, `\r`) with leading single quotes.
- **NFR-3: Reliability & Graceful Degradation:**
  - Complete dual-mode operation: the application must fully function in offline mock mode (`VITE_USE_MOCK=true`) without requiring database or backend connectivity.
  - Explanations use a deterministic template when no LLM key is configured or a provider call or response fails (§7.4).
- **NFR-4: Accessibility & Usability:**
  - Interface dialogs comply with WCAG 2.1 AA requirements, including keyboard navigation, focus-trapping inside modal drawers, Escape key closing, and `aria-live` screen reader notifications.
  - Responsive design adapting from desktop down to 375px mobile viewports.

---

## 3. System Architecture & Component Design

### 3.1 Layered System Architecture

The diagram shows the seed flow, the configurable provider paths and the components used by the alert API.

```mermaid
flowchart TD
    subgraph L1["1. Ingestion (telemetry_provider.py)"]
        Mock["MockTelemetryProvider<br/>deterministic synthetic data"]
        Boto["Boto3TelemetryProvider<br/>read-only AWS SDK collectors"]
        Factory["get_telemetry_provider()<br/>DATA_SOURCE = mock | aws"]
        Factory --> Mock
        Factory --> Boto
    end

    subgraph L2["2. Analytics (app/services)"]
        Corr["correlator.py<br/>correlate_signals + cluster scoring"]
        ML["ml_detector.py<br/>MLDetector / score_metrics"]
        Aud["auditor.py<br/>audit_resources, summarize_traffic_impact"]
        Expl["ai_explainer.py<br/>explain_incident"]
        Risk["risk_scorer.py<br/>score_risk 5-factor"]
    end

    subgraph L3["3. API & Persistence"]
        API["FastAPI app.main<br/>routers under /api/v1"]
        Repo["repository.py<br/>seed_database, list_alerts, ..."]
        DB[("SQLAlchemy<br/>SQLite default / PostgreSQL")]
        API --> Repo --> DB
    end

    subgraph L4["4. Frontend (Vite + React 18)"]
        Api["services/api.js<br/>VITE_USE_MOCK switch"]
        Adp["services/adapters.js"]
        Pages["pages: Overview, Resources, Security, Traffic, Recommendations<br/>SimulatePanel"]
        Api --> Adp --> Pages
    end

    Mock -->|"startup seed"| Repo
    Repo --> Corr
    Corr -->|"incidents"| Repo
    Factory -->|"overview and traffic telemetry"| API
    API -->|"mock scenario selection"| Mock
    API --> Aud
    API -->|"GET /alerts"| ML
    API -->|"missing alert explanation or simulation"| Expl
    API -->|"score alert when ML confidence is available"| Risk
    API -->|"REST JSON"| Api
```

### 3.2 Use Case Diagram

```mermaid
flowchart LR
    SecOps(["Security Engineer"])
    FinOps(["FinOps Analyst"])
    SRE(["DevOps / SRE"])
    Lead(["Engineering Leadership"])

    subgraph AWSense["AWSense"]
        UC1["View correlated security alerts<br/>GET /alerts"]
        UC2["Review KPIs and cost trend<br/>GET /overview"]
        UC3["Browse resource inventory and backup gaps<br/>GET /resources"]
        UC4["Analyse traffic and bot share<br/>GET /traffic"]
        UC5["Approve or dismiss recommendations<br/>GET /recommendations, POST /recommendations/id/action"]
        UC6["Run incident simulation<br/>POST /simulate"]
        UC7["Export resources to CSV<br/>client-side"]
    end

    SecOps --> UC1
    SecOps --> UC6
    FinOps --> UC5
    FinOps --> UC4
    FinOps --> UC7
    SRE --> UC3
    SRE --> UC4
    Lead --> UC2
    Lead --> UC1
```

---

## 4. Data Flow Architecture (DFD)

### 4.1 Level-1 Data Flow Diagram (as implemented)

```mermaid
flowchart LR
    Src[("Telemetry source<br/>MockTelemetryProvider")] -->|"resources, metrics,<br/>cloudtrail, traffic, costs"| P1["1.0 Seed on startup<br/>seed_database"]
    P1 -->|"anomalous CloudTrail,<br/>metric spikes, cost deltas"| P2["2.0 Correlate<br/>correlate_signals"]
    P2 -->|"incidents with risk_score,<br/>severity, summary, actions"| P1
    P1 -->|"INSERT"| DB[("cloud_resources<br/>telemetry_metrics<br/>security_alerts<br/>recommendations")]

    DB -->|"stored metrics"| P3["3.0 ML scoring<br/>score_metrics"]
    P3 -->|"ml_score per resource"| P4["4.0 Alerts endpoint<br/>GET /api/v1/alerts"]
    DB -->|"alert rows"| P4
    P4 -.->|"only if summary or actions empty"| P5["5.0 explain_incident<br/>OpenAI / Gemini / template fallback"]
    P5 -.-> P4

    Providers["Configured telemetry provider"] -->|"cost, traffic"| P6["6.0 Overview and Traffic"]
    DB --> P6
    Src --> P7["8.0 Simulate scenario"]
    P7 -->|"persist simulated alert and recommendations"| DB
    P4 --> UI["7.0 React client<br/>adapters.js"]
    P6 --> UI
    P7 --> UI
```

---

## 5. Sequence Diagrams

### 5.1 Ingestion → correlation → persistence (application startup)

```mermaid
sequenceDiagram
    autonumber
    participant App as FastAPI lifespan (main.py)
    participant Repo as repository.seed_database
    participant Prov as MockTelemetryProvider
    participant Corr as correlate_signals
    participant DB as SQLAlchemy DB

    App->>DB: create_tables()
    App->>Repo: seed_database(session)
    Repo->>DB: count resources (skip if already seeded)
    Repo->>Prov: get_resources, get_metrics, get_cloudtrail_events, get_traffic_logs, get_cost_usage
    Prov-->>Repo: raw dict records
    Repo->>DB: add CloudResource and TelemetryMetric rows
    Repo->>Corr: anomalous CloudTrail, metric spikes, anomalous cost rows (60 min, min 2 signals)
    Corr-->>Repo: CorrelatedIncident list (risk_score, severity, summary, actions)
    Repo->>DB: add SecurityAlert rows (+ backup_missing alerts for RDS)
    Repo->>DB: add Recommendation rows, commit
```

### 5.2 Serving alerts (IsolationForest → API → UI)

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant UI as React (api.js + adapters.js)
    participant API as GET /api/v1/alerts
    participant Repo as repository.list_alerts
    participant ML as score_metrics (IsolationForest)
    participant Risk as score_risk
    participant AI as explain_incident
    participant DB as SQLAlchemy DB

    User->>UI: open Security page
    UI->>API: GET /alerts
    API->>Repo: list_alerts(severity, status)
    Repo->>DB: SELECT security_alerts
    DB-->>API: alert rows
    API->>DB: SELECT telemetry_metrics
    API->>ML: baseline rows (cpu < 80 and requests < 1M) vs each resource's rows
    ML->>ML: log1p, StandardScaler, IsolationForest, sigmoid
    ML-->>API: peak anomaly score per resource
    opt An ML score can be resolved for the alert
        API->>Risk: ML score and four normalized risk factors
        Risk-->>API: API risk score and severity
    end
    opt alert has no ai_summary or no recommended_actions
        API->>AI: explain_incident(alert)
        AI-->>API: summary + numbered actions (provider response or template fallback)
    end
    API-->>UI: AlertsResponse (computed risk when ML is available, stored risk otherwise)
    UI->>UI: adaptAlerts()
    UI-->>User: render feed
```

Seeding stores the correlator score for correlated incidents (§7.2). Both `GET /alerts` and `GET /overview` compute the five-factor response score (`score_alerts()`) when an alert has a usable ML score (§7.3).

---

## 6. Entity-Relationship Data Model (ERD)

The database schema matches the SQLAlchemy ORM models implemented in `backend/app/models/entities.py`. It is designed for cross-database compatibility between SQLite (local development) and PostgreSQL (production).

```mermaid
erDiagram
    cloud_resources ||--o{ telemetry_metrics : "has metrics (CASCADE)"
    cloud_resources ||--o{ security_alerts : "generates alerts (SET NULL)"
    cloud_resources ||--o{ recommendations : "has recommendations (CASCADE)"

    cloud_resources {
        string resource_id PK "String(128)"
        string name "String(255), Nullable"
        resource_type_enum resource_type "Enum: ec2, ebs, rds, s3"
        string region "String(64), Indexed"
        string status "String(32)"
        float utilization_pct "Float (0.0 - 100.0)"
        backup_status_enum backup_status "Enum: protected, missing, outdated, not_applicable"
        datetime last_backup_at "DateTime(timezone=True), Nullable"
        float monthly_cost_usd "Float"
        json metadata_json "JSON, Default: {}"
        datetime updated_at "DateTime(timezone=True)"
    }

    telemetry_metrics {
        integer id PK "Integer, Autoincrement"
        string resource_id FK "String(128), References cloud_resources"
        datetime timestamp "DateTime(timezone=True), Indexed"
        float cpu_utilization "Float"
        float network_in_bytes "Float"
        float network_out_bytes "Float"
        integer request_count "Integer"
        float anomaly_score "Float, Nullable (0.0 - 1.0)"
    }

    security_alerts {
        string alert_id PK "String(64)"
        string resource_id FK "String(128), Nullable, References cloud_resources"
        string alert_type "String(64), Indexed"
        alert_severity_enum severity "Enum: low, medium, high, critical"
        float risk_score "Float (0.0 - 100.0)"
        string title "String(255)"
        json correlated_event_ids "JSON list of event IDs"
        json signal_breakdown "JSON factor breakdown dictionary"
        text ai_summary "Text, Nullable"
        json recommended_actions "JSON list of action strings"
        alert_status_enum status "Enum: open, investigating, resolved, dismissed"
        datetime created_at "DateTime(timezone=True), Indexed"
    }

    recommendations {
        string recommendation_id PK "String(64)"
        string resource_id FK "String(128), References cloud_resources"
        recommendation_category_enum category "Enum: cost, security, backup"
        string title "String(255)"
        text action "Text"
        text rationale "Text, Nullable"
        float estimated_monthly_savings_usd "Float"
        string confidence "String(16), Default: 'high'"
        recommendation_state_enum state "Enum: pending, approved, dismissed"
        datetime created_at "DateTime(timezone=True)"
        datetime updated_at "DateTime(timezone=True)"
    }
```

---

## 7. Algorithms & Methodology

### 7.1 Machine Learning Anomaly Detection (`backend/app/services/ml_detector.py`)

`MLDetector` wraps scikit-learn's `IsolationForest`. Features, in order: `cpu_utilization`, `network_in_bytes`, `network_out_bytes`, `request_count`.

**Pipeline (order matters):**

1. **Validation.** Missing columns, non-numeric values or negative values raise `ValueError`.
2. **`log1p`.** `_prepare()` applies `numpy.log1p` to all four features before they reach the sklearn pipeline, compressing heavy-tailed byte and request counts.
3. **`StandardScaler`.** First step of the sklearn `Pipeline`, fitted on the log-transformed training rows only.
4. **`IsolationForest(n_estimators=200, contamination=0.05, random_state=42)`.** Second step of the pipeline.

**Training.** `fit()` drops rows flagged `is_anomalous == True` when that column exists and requires at least 10 remaining rows. After fitting it stores `score_center` (5th percentile of the training `decision_function` scores) and `score_scale = max(std, 0.05)`.

**Scoring.** With `d` the raw `decision_function` value (lower means more anomalous):

$$S_{ML} = \frac{1}{1 + \exp\left(\mathrm{clip}\left(\frac{d - \text{score\_center}}{\text{score\_scale}}, -50, 50\right)\right)} \in [0,1]$$

`is_anomaly_predicted` is true when `S_ML >= 0.70`.

**Where it runs.** `score_metrics(baseline_rows, target_rows)` fits a fresh detector per call. `GET /alerts` (`app/api/alerts.py`) builds the baseline from all stored `telemetry_metrics` rows with `cpu_utilization < 80` and `request_count < 1,000,000` (needs at least 10), scores each resource's rows, and returns the maximum as `ml_score`. The API resolves an alert-level ML score from the relevant resources or a stored ML score. When available, it uses that value for response scoring (§7.3).

### 7.2 Chronological Signal Correlation (`backend/app/services/correlator.py`)

**Inputs.** Three signal types are normalised into `CorrelatedSignal` objects and sorted by `(timestamp, signal_type, event_id)`:

| Signal | Severity weight `w` (0 to 1) |
| :--- | :--- |
| CloudTrail | `risk_hint` if provided; otherwise 0.30, +0.35 if `is_anomalous`, +0.25 if the event name is in the high-risk set (`ConsoleLogin`, `AssumeRole`, `RunInstances`, `AuthorizeSecurityGroupIngress`, `DeleteTrail`, and 7 others) |
| Metric spike | `anomaly_score` if provided; otherwise with a baseline `b > 0`: `0.25 + min(0.75, ((v-b)/b)/4)`; with no baseline: 0.55 if `v > 0`, else 0.20. In the no-`anomaly_score` branch, CPU or utilization metrics with `v >= 80` are raised to at least 0.75 |
| Cost delta | `0.20 + 0.40*min(1, delta_usd/500) + 0.40*min(1, delta_pct/200)` |

**Grouping.** Signals are processed once, in time order. Each is compared with the open clusters; a cluster can accept it only if the cluster's total span stays within `time_window_minutes` (default 60). Match priority:

1. Shared `resource_id`.
2. CloudTrail only: same known IAM principal with compatible regions (equal, or one side missing).
3. Same region, only when the signal or the cluster has no resource IDs, so two resource-pinned clusters never merge on region alone.

Priority 1 and 2 matches are preferred (the best-ranked cluster wins, and other matching clusters merge into it if the combined span still fits). A priority 3 match attaches to the most recent such cluster. No match starts a new cluster. Clusters smaller than `min_signals` (default 2) are dropped.

**Cluster scoring (the initial score stored for correlated seed alerts).** For each cluster:

- `iam_risk = min(100, 100*max(CloudTrail w) + 5*(n_cloudtrail - 1))`
- `traffic_anomaly = 100*max(w of metric spikes whose name contains request, traffic, bot, network, rpm, rps, egress or bandwidth)`
- `resource_impact = 100*max(w of other metric spikes)`; if there are none, 0.85 × the traffic weights is used; a `RunInstances` or `ModifyDBInstance` event adds a 0.80 candidate
- `cost_impact = 100*max(cost w)`
- `base = 0.55*max(active factors) + 0.45*mean(active factors)` over factors greater than 0
- `risk_score = clamp(base + 8*(distinct signal types - 1) + min(10, 2*max(0, n_signals - 2)), 0, 100)`, rounded to 1 decimal

Severity uses the same cut-offs as §7.3. Incident type is chosen by rule: `iam_compute_surge` (CloudTrail plus a metric, cost or high IAM risk), `bot_traffic_cost_spike` (traffic spike and no CloudTrail), `cost_utilization_anomaly` (metric plus cost), otherwise `correlated_anomaly`.

This cluster formula is separate from the five-factor score returned by the alert API when an ML score is available.

### 7.3 Five-Factor Risk Scoring (`backend/app/services/risk_scorer.py`)

$$\text{risk} = 100\left(0.30\,\tfrac{ml}{1} + 0.25\,\tfrac{iam}{100} + 0.20\,\tfrac{resource}{100} + 0.15\,\tfrac{cost}{100} + 0.10\,\tfrac{traffic}{100}\right)$$

| Factor | Parameter | Range | Weight |
| :--- | :--- | :---: | :---: |
| ML anomaly confidence | `ml_score` | 0 to 1 | 0.30 |
| IAM risk | `iam_risk` | 0 to 100 | 0.25 |
| Resource impact | `resource_impact` | 0 to 100 | 0.20 |
| Cost impact | `cost_impact` | 0 to 100 | 0.15 |
| Traffic anomaly | `traffic_anomaly` | 0 to 100 | 0.10 |

Out-of-range or non-finite inputs raise `ValueError`. The result is rounded to 2 decimals. Severity: `>= 85` critical, `>= 65` high, `>= 40` medium, otherwise low.

**API integration.** The alert response converter calls `score_risk()` when it resolves an ML score. It combines that score with the normalized IAM, resource, cost and traffic factors. The returned score and severity drive severity filtering and result sorting in `GET /alerts`. If an ML score is unavailable, the API returns the persisted score and severity. The status-update endpoint uses the same response converter.

### 7.4 AI Explanation (`backend/app/services/ai_explainer.py`)

`explain_incident(incident: dict)` always builds a deterministic summary and three generic steps. If `OPENAI_API_KEY` (or `LLM_API_KEY`) is set it calls OpenAI Chat Completions (`LLM_MODEL`, default `gpt-4o-mini`); otherwise, if `GEMINI_API_KEY` is set, it calls Gemini (`GEMINI_MODEL`). Steps are returned numbered (`"1. ..."`). The template is returned when no key is configured. Network failures, HTTP errors, timeouts, malformed JSON and invalid response structures also return the template. The warning identifies the provider and exception type without logging the key, incident payload or provider response. `GET /alerts` invokes the explainer when it needs a summary or action list. Backend simulations use it to enrich their responses and persisted alerts.

---

## 8. Incident Simulation (`backend/app/api/simulate.py`)

`POST /api/v1/simulate` with body `{"scenario": "iam_breach" | "bot_traffic" | "resource_waste"}`. The API uses the mock provider to generate scenario findings and recommendations, computes 5-factor risk via `score_risk()` (`ml_score`, `iam_risk`, `resource_impact`, `cost_impact`, `traffic_anomaly`), ensures the simulated `CloudResource` (`i-sim-*`) exists, enriches the summary and steps via `explain_incident()`, saves `sim_alert_{scenario}` (including full `signal_breakdown` and `correlated_event_ids`), and replaces any existing `sim_*` recommendations for that scenario resource idempotently.

| Scenario | Backend `risk_score` / severity (mock signals present) | Fallback (no signals/findings) |
| :--- | :--- | :--- |
| `iam_breach` | 68, high | 0, low |
| `bot_traffic` | 51, medium | 0, low |
| `resource_waste` | 54, medium | 0, low |

The frontend offline fixtures have separate sample previews in `SimulatePanel.jsx` (`94` critical, `78` high, `41` medium). Because `sim_alert_{scenario}` persists `signal_breakdown["ml_score"]`, subsequent `GET /alerts` and `GET /overview` requests evaluate the stored alert with the same `score_risk()` logic (§7.3).

---

## 9. REST API Surface (verified against `app/main.py` and `app/api/*.py`)

| Method | Path | Notes |
| :--- | :--- | :--- |
| GET | `/` | liveness message |
| GET | `/api/v1/health` | `{"status": "healthy"}` |
| GET | `/api/v1/overview` | KPIs and 30-day cost/CPU/request trend |
| GET | `/api/v1/resources` | inventory, with filters |
| GET | `/api/v1/alerts` | optional `severity`, `status` query params |
| GET | `/api/v1/traffic` | egress, bot share, endpoint patterns |
| GET | `/api/v1/recommendations` | list with total estimated savings |
| POST | `/api/v1/recommendations/{recommendation_id}/action` | body `{"action": "pending" \| "approved" \| "dismissed"}`; 404 if unknown |
| POST | `/api/v1/simulate` | sends a generated scenario response and persists the simulated alert and any recommendations (see §8) |
| POST | `/api/v1/alerts/{alert_id}/status` | body contains `status` (`open`, `investigating`, `resolved`, or `dismissed`); 404 if unknown |

The status endpoint persists the new status and returns the updated alert and its previous status.

Note on backup status: the API and database use `outdated`; the frontend adapter (`adapters.js`) maps it to `stale` for display.

---

## 10. Known Gaps (found during verification)

1. AWS collection requires configured read-only credentials and service access. Startup seeding now invokes `seed_database(session, provider=get_telemetry_provider())` in `main.py` (`mock` by default unless `DATA_SOURCE=aws`). The collectors are verified only against `botocore` Stubber tests; the finalization pass (2026-12-04) could not re-verify them against a live account because no AWS credentials were configured in the verification environment. To connect a real account, follow `docs/awsense-a-to-z.md` §10 (read-only policy in `docs/aws-readonly-policy.json`, preflight in `backend/aws_preflight.py`).
2. The benchmark in §11 measures synthetic ML inference on synthetic data only; the perfect scores there say nothing about accuracy on real account telemetry. The REST response-time targets in §2 still need endpoint-level measurements.
3. `CORS_ORIGINS` in `main.py` defaults to `["*"]` for local development; configure a specific origin allowlist before production deployment.
4. Python 3.11 or newer is required because the backend uses `enum.StrEnum`.
5. **No API authentication:** there is no auth on any endpoint; alert status changes and recommendation actions are writable by anyone who can reach the backend. Demo/local use only.
6. **Database limits:** SQLite is the default store. There are no Alembic migrations (schema comes from `Base.metadata.create_all()`; model changes require recreating the DB), and `psycopg2-binary` is not in `requirements.txt`, so PostgreSQL via `DATABASE_URL` needs that package added first.
7. **No deployment or streaming:** no Docker image, no CI pipeline, no cloud deployment. Telemetry is loaded once at startup seeding; there is no EventBridge/SQS streaming or periodic refresh.
8. **Hand-set risk weights:** the 5-factor weights (30/25/20/15/10) are chosen by hand, not calibrated against labeled incidents.
9. **Single region:** the boto3 provider reads one `AWS_REGION`; multi-region accounts are only partially visible.
10. **Inferred backup status:** EC2 backup status comes from the `Backup` tag, EBS from snapshot presence, RDS from retention period / latest restorable time — never from the AWS Backup API — so "protected" is an inference, not a guarantee.
11. **Dependency range hazard:** `requirements.txt` allows `fastapi>=0.115.0,<1.0`; the newest in-range release observed (0.165.1) breaks all `TestClient` tests via a fastapi/opentelemetry `get_logger()` incompatibility. The suite is verified with fastapi 0.115.14.
12. **Cost Explorer billing:** in live mode the overview/traffic endpoints call Cost Explorer, which bills per API request; an in-process ~5-minute TTL cache (`app/services/provider_cache.py`) limits this, but data can be up to ~5 minutes stale and the cache is per-process.

---

## 11. Verification Record

Historical baseline checked on a fresh clone at commit `e25615e` (Python 3.12.3, Node 22):

| Check | Command | Result |
| :--- | :--- | :--- |
| Backend tests | `cd backend && pytest -q` and `pytest backend/tests -q` from the repo root | 42 passed |
| Frontend adapter tests | `cd frontend && node --test src/services/adapters.test.mjs` | 6 / 6 pass |
| Frontend install and build | `npm ci`, `npm run build` | succeeds (chunk-size warning only) |
| Server start | `uvicorn app.main:app` | all endpoints in §9 returned 200 (`/simulate` with `iam_breach` body) |
| Manual DB seed | command in README Step 4 | `{'resources': 14, 'metrics': 144, 'alerts': 3, 'recommendations': 5}` |
| ERD | compared with `backend/app/models/entities.py` | table names, columns, enums, FKs and ondelete rules match §6 |

Test modules: `test_database`, `test_repository`, `test_correlator`, `test_ml_ai`, `test_api_routes`, `test_auditor_and_simulate`, `test_telemetry_provider`, `test_codebase_smoke`.

### Finalization Verification (2026-12-04, branch `chore/finalize`)

Re-measured from scratch on Linux (Python 3.12.3, Node 24.22.1, fastapi 0.115.14 — see §10 item 11 for why the fastapi version matters). These figures supersede the historical baseline above and the Day 5/6 run below wherever they overlap.

| Check | Command | Result |
| :--- | :--- | :--- |
| Backend tests (pre-finalization baseline, commit `b1c3b90`) | `cd backend && pytest -q` | 73 passed |
| Backend tests (after provided frontend/live-AWS patches) | `cd backend && pytest -q` | 81 passed |
| Backend tests (final, after tasks B + C) | `cd backend && pytest -q` | 92 passed |
| Frontend adapter tests (final) | `cd frontend && npm test` | 11 / 11 pass (also green under `TZ=UTC`, `TZ=Africa/Cairo`, `TZ=America/New_York`) |
| Frontend install and build | `npm ci`, `npm run build` | succeeds (chunk-size warning only) |
| Live simulation scores | `POST /api/v1/simulate` for the 3 scenarios against the running backend | `iam_breach` 68 (high), `bot_traffic` 51 (medium), `resource_waste` 54 (medium) |
| ML benchmark | `python -m app.services.ml_eval` | precision/recall/F1 1.0, FPR 0.0, confusion `[[119, 0], [0, 25]]`, separation 0.625502, total inference 20.56 ms (synthetic data; single batch run) |
| Real-AWS validation (task A) | — | **Not run:** no AWS credentials were configured in the verification environment, so no live account was contacted. Collectors remain Stubber-verified only (§10 item 1). |

Test modules now also include `test_boto3_provider`, `test_ml_eval`, `test_live_mode`, `test_provider_cache`, and `test_datetime_serialization` (13 modules in total).


### Day 5/6 Explainer and ML Benchmark Verification

Observed on Linux with Python 3.12.14 against the Day 5/6 changes based on commit `026b13b`. Run the following commands from `backend/`:

```console
python -m pytest tests/test_ml_ai.py tests/test_ml_eval.py -v
python -m app.services.ml_eval
```

The targeted run passed **23 tests**, including deterministic fallback for mocked OpenAI and Gemini failures. The benchmark fitted the detector on 120 normal synthetic records and evaluated it on 144 synthetic records at a 0.70 threshold.

| Metric | Observed value |
| :--- | :--- |
| Precision | 100.00% |
| Recall | 100.00% |
| F1 | 100.00% |
| False-positive rate | 0.00% |
| Confusion matrix (actual normal/anomalous rows, predicted normal/anomalous columns) | `[[119, 0], [0, 25]]` |
| Median anomaly score, normal / anomalous | 0.181227 / 0.806729 |
| Score separation (anomalous median minus normal median) | 0.625502 |
| Total inference latency (`inference_ms_total`) | 20.56 ms |

The latency figure above is from the single cited run of 2026-12-04 (finalization pass, see the Finalization Verification table in this section); earlier documents cited 11.76 ms and 34.29 ms from other runs — inference latency varies per run and machine, and 20.56 ms is the one consistent figure for this submission. It is a single batch prediction measurement, excludes model fitting and API round-trip time, and the classification results apply to the synthetic evaluation set only.
