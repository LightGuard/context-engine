# Relatedb feasibility spike

This disposable .NET harness evaluates the upstream `Relate.Net` release client. It is isolated from the Python implementation and does not define production OKF domain abstractions.

## Architecture

- `RelatedbSpike.Core` contains the spike use case and its `IGraphStore` port.
- `RelatedbSpike.Adapters.Relatedb` implements that port using the `Relate.Net` client.
- `RelatedbSpike.Tests` contains TUnit unit and asynchronous integration tests, plus ArchUnitNET rules that enforce the dependency direction.

ArchUnitNET verifies that Core does not depend on the adapter or `Relate.Net`, and that the adapter depends on Core. The tests also assert that their analyzed assemblies and types are loaded and that a deliberately violating fixture is rejected.

## Verified versions and prerequisites

| Component | Pin | Details |
| --- | --- | --- |
| .NET SDK | 11.0.100 | Pinned in `global.json`; uses the SDK's default C# 15 language version. |
| Target framework | `net11.0` | The Relatedb package targets `net8.0`, which is compatible with this target. |
| .NET runtime | 11.0.0 | Used by the local Ubuntu 24.04 x64 verification environment. |
| CI runtime | Ubuntu 24.04 / `linux-x64` | The packaged native library requires `GLIBC_2.39`; CI pins this runner and RID. |
| Relatedb product | 1.3.0 | Embedded engine; C ABI v2; no external server process. |
| Relatedb .NET package | `Relate.Net` 1.3.0 | Hash-pinned asset attached to the upstream [v1.3.0 release](https://github.com/relatedb/relate/releases/tag/v1.3.0); source commit `6e55309d16f483fbab2f20ca08ed42d9b0e68db5`. |
| Relatedb native assets | Linux x64/arm64, macOS x64/arm64, Windows x64 | The release package contains these five RIDs; only Linux x64 is exercised by this harness's CI. |
| Relatedb package SHA-256 | `6b07d9c960f961f820ec653e266570f769cfe14dca3d17f966983cfed91e91e8` | Verified by `scripts/prepare-relatedb-package.sh` before the package enters the local feed. |
| TUnit | 1.87.12 | Unit and asynchronous integration test framework. |
| Microsoft.Testing.Platform | 2.5.3 | `TUnit` uses MTP; `global.json` selects the .NET 11 MTP `dotnet test` runner. `Microsoft.Testing.Platform.MSBuild` is also pinned at 2.5.3. |
| TngTech.ArchUnitNET | 0.13.5 | Executable architecture rules. |

The package bootstrap verifies the release asset's SHA-256 and copies it into an isolated local feed. NuGet source mapping allows `Relate.Net` only from that feed, routes other packages only to NuGet.org, and uses an isolated package cache. Direct dependency versions are exact-pinned, and the committed lock files are restored in locked mode. The upstream checksum signature is not verified; the fixed SHA-256 is the integrity check used by this spike.

The managed client is Apache-2.0 licensed and the package contains its license and third-party notices. The release's native dependency notices are available in the upstream [v1.3.0 `THIRDPARTY-NOTICES.md`](https://github.com/relatedb/relate/blob/v1.3.0/THIRDPARTY-NOTICES.md). Review both notice sets when redistributing the package. No separate Relatedb server or Rust toolchain is required.

## Run locally

From this directory, prepare the checksum-verified local NuGet feed, restore the pinned dependencies, and run tests:

```bash
bash scripts/prepare-relatedb-package.sh
dotnet restore --locked-mode --runtime linux-x64
dotnet test tests/RelatedbSpike.Tests/RelatedbSpike.Tests.csproj --no-restore --runtime linux-x64
```

These commands match the tested Ubuntu Linux x64 environment. Other native RIDs are present in the release package but are not exercised by this spike's CI.

TUnit's Microsoft.Testing.Platform integration provides CI-compatible discovery, failure output, and non-zero exits. Its package includes the Microsoft code-coverage and TRX-report extensions:

```bash
dotnet test tests/RelatedbSpike.Tests/RelatedbSpike.Tests.csproj --no-restore --runtime linux-x64 -- --report-trx --coverage --coverage-output-format cobertura
```

The Relatedb integration test uses a fresh in-memory store and connection per test, creates a node, reads it back through Cypher, and disposes the client. Invalid Cypher and empty query results are also tested. The store is isolated and does not leave persistent test data.

## Native AOT

Avoid Native AOT for this spike for now. A test-runner publish was attempted with SDK 11.0.100, but the runner failed before test discovery because `Microsoft.Testing.Extensions.MSBuild` could not be loaded. The publish also produced trim/AOT warnings for ArchUnitNET, Mono.Cecil, and `Relate.Net`; ArchUnitNET relies on `Assembly.Location`, which is unavailable in Native AOT. This result is not evidence of production AOT support for Relatedb, and the experiment should be revisited only if AOT becomes a requirement.
