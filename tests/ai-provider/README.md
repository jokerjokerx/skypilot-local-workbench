# AI provider contract (synthetic, no API calls)

From the repository root, with the .NET 10 SDK pinned in `global.json`:

```sh
dotnet run --project tests/ai-provider/Selftest.csproj -p:NuGetAudit=false
```

The test exercises the production AI adapter using reserved `.invalid` addresses, an invented credential and an in-process HTTP transport. It checks startup modes, explicit request scope, outbound request shape, caps, successful responses, malformed and oversized responses, error sanitization, busy handling and in-flight Stop cancellation. It never contacts a provider or uses billing, screenshots, clipboard, business data or real credentials. A pass is not a live provider, TLS, graphical desktop or end-to-end UI test.
