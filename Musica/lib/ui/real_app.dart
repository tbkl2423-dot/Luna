/// Backwards-compatible alias forwarding `RealApp` to `ProductionApp` (`lib/ui/`).
///
/// Ownership: `lib/ui/`. Imports `lib/state/` and `lib/ui/` only; NEVER imports `lib/core/`.
library;

import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/state/app_state.dart';
import 'package:ytmusic_client/ui/production_app.dart';

final class RealApp extends StatelessWidget {
  const RealApp({super.key, required this.appState});

  final AppState appState;

  @override
  Widget build(BuildContext context) => ProductionApp(appState: appState);
}
