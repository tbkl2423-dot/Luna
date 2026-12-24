/// Composition root for `ytmusic_client`.
///
/// Selects `DebugApp` (`--dart-define=UI=debug`, default through Phase 6) or
/// `RealApp` (`--dart-define=UI=real`, Phase 7+). Initializes `MediaKit`, constructs
/// `AppState` once outside widget trees, and attaches the OS media-controls bridge.
library;

import 'dart:async';
import 'dart:io';
import 'dart:ui' show AppExitResponse;

import 'package:ytmusic_client/ui/widgets/startup_gate.dart';

import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/core/update/update_config.dart';
import 'package:ytmusic_client/core/playback/audio_engine.dart';
import 'package:ytmusic_client/core/playback/motor_con_apple.dart';
import 'package:ytmusic_client/core/playback/mpv_audio_engine.dart';
import 'package:ytmusic_client/core/storage/app_database.dart';
import 'package:ytmusic_client/core/storage/sqlite_settings_store.dart';
import 'package:ytmusic_client/platform/android_audio_handler.dart';
import 'package:ytmusic_client/platform/app_de_apple.dart';
import 'package:ytmusic_client/platform/app_paths.dart';
import 'package:ytmusic_client/platform/file_settings_store.dart';
import 'package:ytmusic_client/platform/media_controls_bridge.dart';
import 'package:ytmusic_client/platform/cuentas_luna.dart';
import 'package:ytmusic_client/platform/puente_moon.dart';
import 'package:ytmusic_client/platform/registro_luna.dart';
import 'package:ytmusic_client/platform/secure_credential_store.dart';
import 'package:ytmusic_client/platform/secure_scrobble_secret_store.dart';
import 'package:ytmusic_client/platform/windows_discord_rpc_transport.dart';
import 'package:ytmusic_client/platform/windows_global_hotkeys_bridge.dart';
import 'package:ytmusic_client/platform/windows_google_sign_in_launcher.dart';
import 'package:ytmusic_client/platform/windows_smtc_bridge.dart';
import 'package:ytmusic_client/state/app_state.dart';
import 'package:ytmusic_client/state/models/models.dart';
import 'package:ytmusic_client/ui/escritorio.dart';
import 'package:ytmusic_client/ui/i18n/app_strings.dart';
import 'package:ytmusic_client/ui/production_app.dart';
import 'package:ytmusic_client/ui/widgets/sound_canvas.dart';
import 'package:ytmusic_client/ui_debug/debug_app.dart';

const String _uiDefine = String.fromEnvironment(
  'UI',
  defaultValue: 'production',
);
const String _watchtimeDefine = String.fromEnvironment(
  'WATCHTIME',
  defaultValue: 'off',
);

// Luna: al cerrar con musica sonando, primero se apaga el reproductor.
AppLifecycleListener? _alCerrar;
bool _cerrado = false;
PuenteMoon? _puente;

MediaControlsBridge? _activeMediaControls;
VoidCallback? _pendingPostSplashWarmup;
bool _postSplashWarmupTriggered = false;

void _runPostSplashWarmup() {
  if (_postSplashWarmupTriggered) return;
  final cb = _pendingPostSplashWarmup;
  if (cb == null) return;
  _postSplashWarmupTriggered = true;
  _pendingPostSplashWarmup = null;
  cb();
}

Future<void> main(List<String> args) async {
  WidgetsFlutterBinding.ensureInitialized();
  bool simple = false;
  if (args.contains('--escritorio')) {
    RegistroLuna.capturar();
    Escritorio.iniciar();
    AppStrings.espanol = true;
    // Sin presentacion: hasta estar lista no se ve nada.
    final lista = _initialize((_) {}, launchArgs: args);
    runApp(
      FutureBuilder<Widget>(
        future: lista,
        builder: (_, s) => s.data ?? const SizedBox.shrink(),
      ),
    );
    return;
  }
  runApp(
    StartupGate(
      startup: _initialize((value) => simple = value, launchArgs: args),
      reducedMotion: () => simple,
      onRevealComplete: _runPostSplashWarmup,
    ),
  );
}

Future<Widget> _initialize(
  ValueChanged<bool> loaded, {
  List<String> launchArgs = const [],
}) async {
  // Resolve paths in parallel before loading native DLLs so the Win32 window
  // paints its first frame immediately without stalling on libmpv DLL load.
  final paths = await Future.wait<String>([
    AppPaths.resolveDatabasePath(),
    AppPaths.resolveDownloadsDirectory(),
  ]);
  final dbPath = paths[0];
  final downloadsDir = paths[1];

  final uiMode = UiMode.fromDefine(_uiDefine);
  final watchtimeBuildFlagEnabled =
      _watchtimeDefine.trim().toLowerCase() == 'on';

  final database = await AppDatabase.openFile(dbPath);
  final settingsStore = SqliteSettingsStore(
    database: database,
    legacyFallbackStore: FileSettingsStore(),
  );

  // Luna: en el escritorio, con la cuenta de Apple puede sonar su app oficial.
  final AudioEngine motor = Escritorio.activo && Platform.isWindows
      ? MotorConApple(MpvAudioEngine(), AppDeAppleWindows())
      : MpvAudioEngine();
  if (motor is MotorConApple) {
    SoundCanvas.nivelAjeno = () => motor.enApp ? motor.nivel : null;
  }
  late final AppState appState;
  appState = AppState(
    uiMode: uiMode,
    watchtimeBuildFlagEnabled: watchtimeBuildFlagEnabled,
    database: database,
    downloadsDirectory: downloadsDir,
    credentialStore: SecureCredentialStore(),
    googleSignInLauncher: Platform.isWindows
        ? const WindowsGoogleSignInLauncher()
        : null,
    discordRpcTransport: Platform.isWindows
        ? const WindowsDiscordRpcTransport()
        : null,
    scrobbleSecretStore: SecureScrobbleSecretStore(),
    globalHotkeysBridge: Platform.isWindows
        ? WindowsGlobalHotkeysBridge()
        : null,
    settingsStore: settingsStore,
    audioEngine: motor,
    launchArgs: launchArgs,
    beforeUpdateExit: () async {
      try {
        await _activeMediaControls?.dispose();
      } finally {
        try {
          await appState.dispose();
        } finally {
          await database.close();
        }
      }
    },
  );
  _alCerrar ??= AppLifecycleListener(
    onExitRequested: () async {
      if (_cerrado) return AppExitResponse.exit;
      _cerrado = true;
      RegistroLuna.parar();
      try {
        await (() async {
          await _puente?.cerrar();
          await _activeMediaControls?.dispose();
          await appState.dispose();
          await database.close();
        })().timeout(const Duration(seconds: 4));
      } catch (e) {
        stderr.writeln('Cierre: $e');
      }
      return AppExitResponse.exit;
    },
  );
  await appState.init(deferBackgroundWarmup: true);
  if (Escritorio.activo) {
    final puente = _puente = PuenteMoon(appState);
    try {
      await puente.abrir();
    } catch (e, pila) {
      RegistroLuna.error('puente', '$e', pila);
    }
    RegistroLuna.seguir(appState, puente: puente);
    CuentasLuna(appState).seguir();
  }

  final MediaControlsBridge mediaControls = Platform.isWindows
      ? WindowsSmtcBridge(appState: appState)
      : Platform.isAndroid
      ? AndroidAudioServiceBridge(appState: appState)
      : const NoopMediaControlsBridge();
  _activeMediaControls = mediaControls;
  // Defer WinRT SMTC COM setup and heavy libmpv/analytics warm-up until the
  // startup splash reveal finishes so zero native stalls interrupt the wave.
  _pendingPostSplashWarmup = () {
    appState.triggerDeferredWarmup();
    if (identical(_activeMediaControls, mediaControls)) {
      unawaited(mediaControls.initialize());
    }
  };
  if (_postSplashWarmupTriggered) {
    _postSplashWarmupTriggered = false;
    _runPostSplashWarmup();
  } else {
    unawaited(
      Future<void>.delayed(
        const Duration(milliseconds: 3500),
        _runPostSplashWarmup,
      ),
    );
  }

  if (Platform.isWindows && uiMode == UiMode.real && kUpdateRepo.isNotEmpty) {
    appState.updates.scheduleStartupCheck();
  }
  loaded(appState.settings.reduceVisualMotion);
  return uiMode == UiMode.real
      ? ProductionApp(appState: appState, enableStartupSplash: false)
      : buildRootApp(appState);
}

Widget buildRootApp(AppState appState) {
  return switch (appState.bootstrapInfo.uiMode) {
    UiMode.real => ProductionApp(appState: appState),
    UiMode.debug => DebugApp(appState: appState),
  };
}
