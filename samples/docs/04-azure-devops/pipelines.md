# Azure Pipelines

[!INCLUDE [prerequisites](includes/prerequisites.md)]

## Example pipeline

```yaml
trigger:
  branches:
    include: [ main ]

pool:
  vmImage: ubuntu-latest

steps:
  - task: UsePythonVersion@0
    inputs:
      versionSpec: '3.12'
  - script: |
      pip install mdbookpdf
      mdbookpdf build docs --output $(Build.ArtifactStagingDirectory)/book.pdf --style corporate
    displayName: Build documentation PDF
  - publish: $(Build.ArtifactStagingDirectory)/book.pdf
    artifact: documentation
```

> [!IMPORTANT]
> Install the Noto fonts on the build agent so every script renders (`fonts-noto-core`, `fonts-noto-cjk`).

> [!CAUTION]
> Do not commit secrets in documentation samples.

:::image type="content" source="../images/diagram.svg" alt-text="Pipeline diagram":::
