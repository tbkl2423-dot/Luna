# Contributing to Sona

Thanks for taking the time to contribute to Sona.

## Prerequisites

- Flutter SDK (Dart `^3.14.2`) with Windows desktop support enabled
- Visual Studio with **Desktop development with C++** and the Windows SDK
- .NET 8 SDK (only required to build the standalone Windows installer)
- Node.js `>=22.19` (only required if modifying `workers/sona-feedback/`)

## Architecture & Layer Rules

Sona enforces strict one-way dependencies via `tool/check_layers.dart`:

- `lib/core/**` — Pure Dart services, InnerTube adapters, SQLite storage, audio/update/feedback clients. Never imports Flutter UI (`material.dart`, `widgets.dart`, `dart:ui`).
- `lib/state/**` — `ChangeNotifier` state controllers and models. Foundation-only Flutter imports; never imports Flutter UI widgets or `media_kit_video`.
- `lib/ui/**` — Widgets, screens, themes, and shaders. Imports `lib/state/**` only; never imports `lib/core/**`.

See [ARCHITECTURE.md](ARCHITECTURE.md) and [CONTRACTS.md](CONTRACTS.md) for details.

## Verification Before Opening a Pull Request

Run the full verification gate from the repository root:

```powershell
powershell -ExecutionPolicy Bypass -File tool/check.ps1
```

All four checks must pass with zero warnings or failures:

1. `dart format --set-exit-if-changed lib test tool`
2. `dart run tool/check_layers.dart`
3. `flutter analyze`
4. `flutter test`

If you change `workers/sona-feedback/`, also run:

```powershell
cd workers/sona-feedback
npm test
```

## Privacy & Pull Request Standards

- Keep all user-facing strings, comments, and tests in clear English.
- Never commit cookies, session tokens, private webhook URLs, personal emails, account names, or local machine paths.
- Use sanitized synthetic fixtures in tests (`*.example.invalid`).
- By contributing, you agree that your contributions will be licensed under the [GNU General Public License v3.0 only](LICENSE).
