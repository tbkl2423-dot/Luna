/// A saved YouTube Music account in OS secure storage.
final class SavedAccount {
  const SavedAccount({
    required this.id,
    required this.displayName,
    this.authCredentials = '',
    required this.addedAt,
    this.handleOrEmail,
    this.avatarUrl,
    this.visitorData,
    this.authUser = '0',
    this.pageId,
  });

  final String id;
  final String displayName;
  final String? handleOrEmail;
  final String? avatarUrl;
  final String authCredentials;
  final String? visitorData;
  final String authUser;
  final String? pageId;
  final DateTime addedAt;

  static String normalizeAuthUser(String? raw) {
    final trimmed = raw?.trim() ?? '';
    return trimmed.isEmpty ? '0' : trimmed;
  }

  static String? normalizePageId(String? raw) {
    final trimmed = raw?.trim() ?? '';
    return trimmed.isEmpty ? null : trimmed;
  }

  factory SavedAccount.fromJson(Map<String, dynamic> json) => SavedAccount(
    id: json['id'] as String,
    displayName: json['displayName'] as String? ?? '',
    handleOrEmail: json['handleOrEmail'] as String?,
    avatarUrl: json['avatarUrl'] as String?,
    authCredentials: json['authCredentials'] as String? ?? '',
    visitorData: json['visitorData'] as String?,
    authUser: normalizeAuthUser(json['authUser'] as String?),
    pageId: normalizePageId(json['pageId'] as String?),
    addedAt: DateTime.parse(json['addedAt'] as String),
  );

  Map<String, Object?> toJson() => {
    'id': id,
    'provider': 'youtubeMusic',
    'displayName': displayName,
    'handleOrEmail': handleOrEmail,
    'avatarUrl': avatarUrl,
    'authCredentials': authCredentials,
    'visitorData': visitorData,
    'authUser': normalizeAuthUser(authUser),
    if (normalizePageId(pageId) != null) 'pageId': normalizePageId(pageId),
    'addedAt': addedAt.toUtc().toIso8601String(),
  };
}
