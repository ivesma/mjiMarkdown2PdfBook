Azure DevOps wiki pages usually have no H1: the page title comes from the file name
(`Wiki-Features.md` → "Wiki Features"). mdbookpdf adds it as the heading.

[[_TOC_]]

## Mermaid with the wiki's ::: syntax

::: mermaid
sequenceDiagram
    participant Dev as Developer
    participant ADO as Azure DevOps
    Dev->>ADO: git push
    ADO->>ADO: Run pipeline
    ADO-->>Dev: Build succeeded
:::

## Image sizing

The wiki syntax `=WIDTHxHEIGHT` sets the size:

![Logo at 120px](/images/logo.png =120x)

## Wiki-absolute links

Links that start with `/` are relative to the wiki root, with or without `.md`:
[Installation page](/01-getting-started/installation) and
[the A3 page](/02-architecture/system-landscape#deployment-view).

## Page ordering

This folder has a `.order` file, so *Wiki Features* comes before *Pipelines* whatever the
alphabetical order.
