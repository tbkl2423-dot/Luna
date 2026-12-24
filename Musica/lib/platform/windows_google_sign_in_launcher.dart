/// Windows platform implementation of [GoogleSignInLauncher] backed by a native
/// WebView2 Account Chooser window over the `sona/google_auth` MethodChannel.
library;

import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:ytmusic_client/core/innertube/auth.dart';
import 'package:ytmusic_client/core/innertube/saved_account.dart';

final class WindowsGoogleSignInLauncher implements GoogleSignInLauncher {
  const WindowsGoogleSignInLauncher({MethodChannel? channel})
    : _channel = channel ?? const MethodChannel(_channelName);

  static const String _channelName = 'sona/google_auth';

  final MethodChannel _channel;

  @override
  Future<GoogleSignInResult?> signIn({String? windowTitle}) async {
    debugPrint('[SonaGoogleAuth] dart_launch');
    try {
      final args = <String, Object?>{
        if (windowTitle != null && windowTitle.trim().isNotEmpty)
          'title': windowTitle.trim(),
      };
      final raw = await _channel.invokeMapMethod<Object?, Object?>(
        'signIn',
        args,
      );
      if (raw == null) {
        debugPrint('[SonaGoogleAuth] dart_cancelled');
        return null;
      }
      final cookieHeader = raw['cookieHeader']?.toString().trim() ?? '';
      if (cookieHeader.isEmpty) {
        debugPrint('[SonaGoogleAuth] dart_empty_cookie_payload');
        return null;
      }
      final authUser = SavedAccount.normalizeAuthUser(
        raw['authUser']?.toString(),
      );
      final pageId = SavedAccount.normalizePageId(raw['pageId']?.toString());
      debugPrint(
        '[SonaGoogleAuth] dart_result_received authUser=$authUser hasPageId=${pageId != null}',
      );
      return GoogleSignInResult(
        cookieHeader: cookieHeader,
        authUser: authUser,
        pageId: pageId,
      );
    } on MissingPluginException {
      debugPrint('[SonaGoogleAuth] dart_missing_plugin');
      throw const GoogleSignInException(
        'UNAVAILABLE',
        'Native Google Sign-In is unavailable on this platform.',
      );
    } on PlatformException catch (e) {
      debugPrint('[SonaGoogleAuth] dart_platform_error code=${e.code}');
      throw GoogleSignInException(
        e.code,
        e.message ?? 'Google Sign-In failed.',
      );
    } catch (e) {
      debugPrint('[SonaGoogleAuth] dart_unexpected_error $e');
      throw GoogleSignInException('UNEXPECTED', 'Google Sign-In failed: $e');
    }
  }
}
