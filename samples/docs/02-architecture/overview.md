# Architecture Overview

## Build pipeline

```mermaid
flowchart LR
    A[Markdown folder] --> B[Discovery & ordering]
    B --> C[markdown-it-py]
    C --> D{Diagrams?}
    D -- Mermaid --> E[mmdc]
    D -- PlantUML --> F[PlantUML]
    E --> G[Jinja2 HTML]
    F --> G
    C --> G
    G --> H[WeasyPrint sections]
    H --> I[pypdf merge]
    I --> J[(book.pdf)]
```

## Sequence

```plantuml
@startuml
actor Author
participant "mdbookpdf" as M
participant "WeasyPrint" as W
database "Cache" as C
Author -> M : build docs/
M -> C : lookup diagram hash
alt cache miss
  M -> M : render diagram
  M -> C : store image
end
M -> W : render section HTML
W --> M : PDF + anchor positions
M --> Author : book.pdf
@enduml
```

## Components

```puml
component "CLI" as cli
component "Builder" as b
component "Markdown renderer" as md
component "PDF engine" as pdf
component "Assembler" as asm
cli --> b
b --> md
b --> pdf
b --> asm
```

## Images

PNG with transparency:

![mdbookpdf logo](../images/logo.png)

JPEG photo (scaled automatically, aspect ratio preserved):

![Generated photo](../images/photo.jpg)

SVG vector graphic:

![Vector diagram](../images/diagram.svg)

WebP (converted to PNG for the PDF):

![WebP chart](/images/chart.webp)

A very wide image is scaled to the page width:

![Panorama](../images/panorama.png)
