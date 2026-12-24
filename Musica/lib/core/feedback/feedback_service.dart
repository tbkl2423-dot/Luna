/// HTTPS feedback submission client (`lib/core/feedback/`).
///
/// Ownership: `lib/core/feedback/`. Pure Dart; never imports Flutter UI.
/// Sends only the user's message, optional contact, app version, and OS label —
/// never account data, cookies, tokens, or listening history.
library;

import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:http/http.dart' as http;
import 'package:ytmusic_client/core/feedback/feedback_config.dart';
import 'package:ytmusic_client/core/feedback/feedback_models.dart';

abstract interface class FeedbackService {
  bool get isConfigured;
  Future<void> submit(FeedbackPayload payload);
}

final class HttpFeedbackService implements FeedbackService {
  HttpFeedbackService({
    required this._client,
    this.endpoint = kFeedbackEndpoint,
    this.timeout = const Duration(seconds: 15),
  });

  final http.Client _client;
  final String endpoint;
  final Duration timeout;

  Uri? get _validatedUri {
    final trimmed = endpoint.trim();
    if (trimmed.isEmpty) return null;
    final parsed = Uri.tryParse(trimmed);
    if (parsed == null ||
        parsed.scheme != 'https' ||
        parsed.host.isEmpty ||
        parsed.userInfo.isNotEmpty) {
      return null;
    }
    return parsed;
  }

  @override
  bool get isConfigured => _validatedUri != null;

  @override
  Future<void> submit(FeedbackPayload payload) async {
    final uri = _validatedUri;
    if (uri == null) {
      throw const FeedbackException(
        FeedbackErrorCode.notConfigured,
        'Feedback submission is temporarily unavailable.',
      );
    }

    final trimmedMessage = payload.message.trim();
    if (trimmedMessage.length < kFeedbackMinMessageLength ||
        trimmedMessage.length > kFeedbackMaxMessageLength) {
      throw const FeedbackException(
        FeedbackErrorCode.invalidInput,
        'Feedback message must be between 10 and 1500 characters.',
      );
    }

    final trimmedContact = payload.contact?.trim();
    if (trimmedContact != null &&
        trimmedContact.length > kFeedbackMaxContactLength) {
      throw const FeedbackException(
        FeedbackErrorCode.invalidInput,
        'Contact information must be 120 characters or fewer.',
      );
    }

    final appVersion = _clampSingleLine(
      payload.appVersion,
      kFeedbackMaxAppVersionLength,
    );
    final osVersion = _clampSingleLine(
      payload.osVersion,
      kFeedbackMaxOsVersionLength,
    );

    final sanitized = FeedbackPayload(
      type: payload.type,
      message: trimmedMessage,
      contact: trimmedContact == null || trimmedContact.isEmpty
          ? null
          : _clampSingleLine(trimmedContact, kFeedbackMaxContactLength),
      appVersion: appVersion.isEmpty ? 'unknown' : appVersion,
      osVersion: osVersion.isEmpty ? 'Desktop' : osVersion,
    );

    final encodedBody = utf8.encode(jsonEncode(sanitized.toJson()));
    if (encodedBody.length > 4096) {
      throw const FeedbackException(
        FeedbackErrorCode.invalidInput,
        'Feedback submission is too large. Please shorten your message.',
      );
    }

    try {
      final response = await _client
          .post(
            uri,
            headers: const <String, String>{
              'Content-Type': 'application/json; charset=utf-8',
              kFeedbackClientHeaderName: kFeedbackClientHeaderValue,
            },
            body: encodedBody,
          )
          .timeout(timeout);

      if (response.statusCode >= 200 && response.statusCode < 300) {
        return;
      }

      if (response.statusCode == 400 || response.statusCode == 422) {
        throw FeedbackException(
          FeedbackErrorCode.invalidInput,
          'Please check your message and try again.',
          statusCode: response.statusCode,
        );
      }

      if (response.statusCode == 429) {
        throw FeedbackException(
          FeedbackErrorCode.rateLimited,
          'Too many feedback requests. Please try again later.',
          statusCode: response.statusCode,
        );
      }

      throw FeedbackException(
        FeedbackErrorCode.server,
        'The feedback service returned an error. Please try again later.',
        statusCode: response.statusCode,
      );
    } on FeedbackException {
      rethrow;
    } on TimeoutException {
      throw const FeedbackException(
        FeedbackErrorCode.network,
        'Feedback request timed out. Check your connection and try again.',
      );
    } on SocketException {
      throw const FeedbackException(
        FeedbackErrorCode.network,
        'Could not reach the feedback service. Check your connection and try again.',
      );
    } on http.ClientException {
      throw const FeedbackException(
        FeedbackErrorCode.network,
        'Could not reach the feedback service. Check your connection and try again.',
      );
    }
  }

  static String _clampSingleLine(String raw, int maxLength) {
    final singleLine = raw
        .replaceAll(RegExp(r'[\r\n\t]+'), ' ')
        .replaceAll(RegExp(r'\s{2,}'), ' ')
        .trim();
    if (singleLine.length <= maxLength) return singleLine;
    return singleLine.substring(0, maxLength).trimRight();
  }
}
