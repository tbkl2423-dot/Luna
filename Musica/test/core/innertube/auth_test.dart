import 'dart:convert';

import 'package:crypto/crypto.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ytmusic_client/core/innertube/auth.dart';

void main() {
  group('CookieJar.parse', () {
    test('strips optional Cookie prefix and handles values containing =', () {
      final jar = CookieJar.parse(
        'Cookie: SAPISID=abc=123/xyz; __Secure-1PAPISID=p1=val; '
        '__Secure-3PAPISID=p3_val; VISITOR_INFO1_LIVE=vis_live_1; invalid_no_eq',
      );

      expect(jar['SAPISID'], 'abc=123/xyz');
      expect(jar.sapisid1p, 'p1=val');
      expect(jar.sapisid3p, 'p3_val');
      expect(jar.visitorInfo, 'vis_live_1');
      expect(jar.cookies.length, 4);
      expect(jar.hasSigningCookie, isTrue);
    });

    test('falls back to __Secure-3PAPISID when SAPISID is absent', () {
      final jar = CookieJar.parse('__Secure-3PAPISID=only_3p; SID=sid_val');
      expect(jar.sapisid, 'only_3p');
      expect(jar.hasSigningCookie, isTrue);
      expect(jar.toAuthStatus().isAuthenticated, isTrue);
      expect(jar.toAuthStatus().hasSapisid, isFalse);
      expect(jar.toAuthStatus().has3pSapisid, isTrue);
    });
  });

  group('SapisidHashAuth', () {
    test('starts anonymous and emits empty auth headers', () async {
      final store = InMemoryCredentialStore();
      final auth = SapisidHashAuth(store: store);

      final loaded = await auth.loadFromStore();
      expect(loaded, AuthStatus.anonymous);
      expect(auth.isAuthenticated, isFalse);
      expect(
        auth.buildHeaders(origin: Uri.parse('https://music.youtube.com')),
        isEmpty,
      );
    });

    test('computes deterministic SAPISIDHASH, 1P, and 3P tokens with fixed clock', () async {
      final store = InMemoryCredentialStore();
      final fixedTime = DateTime.fromMillisecondsSinceEpoch(
        1733850000 * 1000,
        isUtc: true,
      );
      final auth = SapisidHashAuth(store: store, now: () => fixedTime);

      const sapisid = 'test_sapisid_value';
      const s1p = 'test_1p_value';
      const s3p = 'test_3p_value';
      const origin = 'https://music.youtube.com';
      const ts = 1733850000;

      final status = await auth.importCookieHeader(
        'SAPISID=$sapisid; __Secure-1PAPISID=$s1p; __Secure-3PAPISID=$s3p; SID=sid1',
      );
      expect(status.isAuthenticated, isTrue);
      expect(status.cookieCount, 4);

      final headers = auth.buildHeaders(origin: Uri.parse(origin));
      final expectedPrimary = sha1
          .convert(utf8.encode('$ts $sapisid $origin'))
          .toString();
      final expected1p = sha1
          .convert(utf8.encode('$ts $s1p $origin'))
          .toString();
      final expected3p = sha1
          .convert(utf8.encode('$ts $s3p $origin'))
          .toString();

      expect(
        headers['Authorization'],
        'SAPISIDHASH ${ts}_$expectedPrimary '
        'SAPISID1PHASH ${ts}_$expected1p '
        'SAPISID3PHASH ${ts}_$expected3p',
      );
      expect(headers['Origin'], origin);
      expect(headers['X-Origin'], origin);
      expect(headers['Cookie'], contains('SAPISID=$sapisid'));
      expect(headers['X-Goog-AuthUser'], '0');
    });

    test(
      'persists to CredentialStore, restores on reload, and clears cleanly',
      () async {
        final store = InMemoryCredentialStore();
        final auth1 = SapisidHashAuth(store: store);

        await auth1.importCookieHeader('SAPISID=persisted_sapisid; SID=abc');
        expect(await store.readCookieHeader(), isNotNull);

        final auth2 = SapisidHashAuth(store: store);
        final restored = await auth2.loadFromStore();
        expect(restored.isAuthenticated, isTrue);

        await auth2.clear();
        expect(auth2.isAuthenticated, isFalse);
        expect(await store.readCookieHeader(), isNull);
        expect(
          auth2.buildHeaders(origin: Uri.parse('https://music.youtube.com')),
          isEmpty,
        );
      },
    );

    test(
      'rejects cookie header without SAPISID or __Secure-3PAPISID',
      () async {
        final store = InMemoryCredentialStore();
        final auth = SapisidHashAuth(store: store);

        await expectLater(
          () => auth.importCookieHeader('SID=only_sid; CONSENT=YES'),
          throwsA(isA<FormatException>()),
        );
        expect(auth.isAuthenticated, isFalse);
        expect(await store.readCookieHeader(), isNull);
      },
    );
  });
}
