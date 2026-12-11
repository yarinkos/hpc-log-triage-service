# System diagram

## 1. One log event, from arrival to decision

```mermaid
flowchart TD
    A["Step 1: Log event<br/>POST /triage"] --> B["Step 2: Parse<br/>node, component, state, content"]
    B -->|not in HPC format| HR
    B --> C{"Step 3: Known healthy pattern?<br/>app/routine.py"}
    C -->|yes, no model call| RT["routine"]
    C -->|no| D["Step 4: Search the runbooks<br/>Nemotron embedding, top 2"]
    D --> E["Step 5: Ask Nemotron two separate questions<br/>Is it a fault? Which runbook covers it?"]
    E --> F{"Step 6: Our code decides"}
    F -->|not a fault| RT
    F -->|fault + runbook| G{"Step 7: Guardrail<br/>runbook retrieved and fits the component?"}
    F -->|fault, no runbook, or unsure| HR["human_review"]
    E -->|model fails| HR
    G -->|yes| AC["action<br/>steps copied from the runbook"]
    G -->|no| HR

    RT --> R["Step 8: Response with trace_id"]
    AC --> R
    HR --> R
    R --> L["Step 9: JSON log line + /metrics"]

    HR -.->|optional, if HUMAN_REVIEW_QUEUE_URL is set| Q[("Step 10: SQS human review queue")]
    Q -.-> M["Step 11: Resolution model, experiment<br/>will it resolve by itself?"]
    M -.-> ENG["Engineer: look first or later"]

    classDef decision fill:#e8f0fe,stroke:#4a6fd4
    classDef optional stroke-dasharray: 5 5
    class RT,AC,HR decision
    class Q,M,ENG optional
```

Dashed parts are optional or not connected yet. The resolution model is trained offline, and nothing calls it in the service.

## 2. Changing a runbook

```mermaid
flowchart LR
    A["Step 1: Someone edits a runbook<br/>runbooks/v2"] --> B["Step 2: Run the labeled cases<br/>eval.run_eval, calls Nemotron"]
    B --> C["Step 3: Commit the results<br/>eval/results/v2-split.json"]
    C --> D["Step 4: Pull request"]
    D --> E{"Step 5: CI release gate<br/>new dangerous action or hidden fault?"}
    E -->|yes| X["BLOCK<br/>merge is not allowed"]
    E -->|no| Y["RELEASE<br/>merge"]
```

## 3. Where it runs

```mermaid
flowchart LR
    subgraph GH["GitHub"]
        CI["CI: tests, scans, image, manifests, release gate"]
        REL["Release tag: image to ghcr.io"]
    end
    subgraph K8S["Kubernetes, namespace hpc-triage"]
        POD["2 pods, non-root, read-only"]
        NP["NetworkPolicy: DNS and HTTPS only"]
        SEC["Secret: NVIDIA_API_KEY"]
    end
    subgraph AWS["AWS, optional"]
        SQS[("SQS queue")]
        ACK["ACK creates the queue"]
        PI["Pod Identity: send only"]
    end
    NV["build.nvidia.com<br/>Nemotron chat and embedding"]

    CI --> REL --> POD
    SEC --> POD
    POD --> NV
    POD -.-> SQS
    ACK -.-> SQS
    PI -.-> POD
```
