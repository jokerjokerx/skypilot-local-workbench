# Session-only AI setup checks

Run with the pinned .NET 10 SDK:

    dotnet run --project tests/ai-session-provider/Selftest.csproj

The synthetic C# suite pins each reviewed operation to an immutable adapter and replaces its HTTP transport with an in-process stub. It covers invalid settings, expiry of old revisions, simultaneous settings changes, cancellation during an outstanding request, and disposing its old transport after the lease returns. It makes no network calls.

For the compiled Linux workbench, run:

    python3 -B tests/settings_acceptance.py /absolute/path/to/SkyPilot.LinuxDesk

The HTTP suite contacts only the ephemeral 127.0.0.1 workbench. It checks strict JSON/origin/session/header guards, concurrent settings changes, status redaction, no changes to the synthetic profile/staging files, and restart **with the same profile**. No content is sent to any model. The synthetic fixture is not a credential, and passing this suite is not evidence that a real provider works.
