---
page-size: A3
orientation: landscape
---

# System Landscape

This document is printed on **A3 landscape** to give the large diagrams room. The pages before and
after it keep the book's default A4 portrait size.

## Context diagram

```mermaid
flowchart TB
    subgraph Developers
        dev[Engineer] --> repo[(Git repository)]
    end
    subgraph "Azure DevOps"
        repo --> ci[Build pipeline]
        ci --> art[(Artifacts)]
        ci --> wiki[Wiki]
    end
    subgraph Platform
        art --> aks[Kubernetes cluster]
        aks --> mon[Monitoring]
        aks --> sec[Policy & security]
        mon --> oncall[On-call rota]
    end
    subgraph Consumers
        aks --> api[Public API]
        api --> web[Web portal]
        api --> mobile[Mobile apps]
    end
```

## Deployment view

```plantuml
@startuml
node "Build agent" {
  [mdbookpdf] as tool
}
cloud "Artifact store" as store
node "Kubernetes" {
  [Docs portal] as portal
}
tool --> store : publish book.pdf
store --> portal : serve
@enduml
```

| Environment | Region | Clusters | Nodes | SLA |
|---|---|---:|---:|---:|
| Development | UK South | 1 | 3 | — |
| Test | UK South | 1 | 5 | 99.0% |
| Production | UK South + UK West | 2 | 24 | 99.95% |
