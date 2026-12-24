import 'dart:convert';

import 'package:ytmusic_client/core/innertube/auth.dart';

/// Builds an [InMemoryCredentialStore] pre-seeded with one signed-in YouTube
/// Music account so shell widget tests bypass the first-launch Sign In screen
/// through the real account-restoration flow.
InMemoryCredentialStore signedInCredentialStore({
  String id = 'test_ytm_account',
  String displayName = '',
  String? handleOrEmail,
  String? avatarUrl,
}) {
  final store = InMemoryCredentialStore();
  store.writeAccounts(
    jsonEncode({
      'activeAccountId': id,
      'accounts': [
        {
          'id': id,
          'provider': 'youtubeMusic',
          'displayName': displayName,
          'handleOrEmail': handleOrEmail,
          'avatarUrl': avatarUrl,
          'authCredentials':
              'SAPISID=test_sapisid; SID=test_sid; HSID=test_hsid',
          'authUser': '0',
          'addedAt': '2026-01-01T00:00:00.000Z',
        },
      ],
    }),
  );
  return store;
}
