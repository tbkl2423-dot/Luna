import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/ui/i18n/app_strings.dart';

final RegExp _verificationSectionHeading = RegExp(
  r'^\s*(?:#{1,6}\s*)?(?:\*{1,2}|_{1,2})?\s*verification\s*(?:&|&amp;|and)\s*security\s*(?:\*{1,2}|_{1,2})?\s*:?\s*$',
  caseSensitive: false,
);

final RegExp _markdownDividerLine = RegExp(r'^\s*(?:[-*_]\s*){3,}$');

/// Strips the `Verification & Security` section and everything that follows it
/// from GitHub release notes for concise in-app display.
String trimInAppReleaseNotes(String rawNotes) {
  final normalized = rawNotes.replaceAll('\r\n', '\n').replaceAll('\r', '\n');
  final kept = <String>[];
  for (final line in normalized.split('\n')) {
    if (_verificationSectionHeading.hasMatch(line)) {
      break;
    }
    kept.add(line);
  }
  while (kept.isNotEmpty &&
      (kept.last.trim().isEmpty || _markdownDividerLine.hasMatch(kept.last))) {
    kept.removeLast();
  }
  return kept.join('\n').trim();
}

void showReleaseNotes(
  BuildContext context, {
  required AppStrings strings,
  required String version,
  required String notes,
}) {
  final displayNotes = trimInAppReleaseNotes(notes);
  showDialog<void>(
    context: context,
    builder: (context) => AlertDialog(
      title: Text('${strings.updateWhatsNew} · v$version'),
      scrollable: true,
      content: SizedBox(
        width: 480,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: displayNotes
              .split('\n')
              .where((line) => line.trim().isNotEmpty)
              .map((line) {
                final lineText = line.trim();
                final heading = RegExp(r'^#{1,6}\s+').firstMatch(lineText);
                final bullet = RegExp(r'^[-*]\s+').firstMatch(lineText);
                final content = lineText.substring(
                  heading?.end ?? bullet?.end ?? 0,
                );
                final spans = <InlineSpan>[];
                var offset = 0;
                for (final bold in RegExp(
                  r'\*\*([^*]+)\*\*',
                ).allMatches(content)) {
                  spans.add(
                    TextSpan(text: content.substring(offset, bold.start)),
                  );
                  spans.add(
                    TextSpan(
                      text: bold[1],
                      style: const TextStyle(fontWeight: FontWeight.w700),
                    ),
                  );
                  offset = bold.end;
                }
                spans.add(TextSpan(text: content.substring(offset)));
                return Padding(
                  padding: EdgeInsets.only(
                    top: heading == null ? 0 : 8,
                    bottom: 8,
                  ),
                  child: Row(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      if (bullet != null)
                        const Padding(
                          padding: EdgeInsets.only(right: 8),
                          child: Text('•'),
                        ),
                      Expanded(
                        child: Text.rich(
                          TextSpan(children: spans),
                          style: heading == null
                              ? null
                              : Theme.of(context).textTheme.titleSmall,
                        ),
                      ),
                    ],
                  ),
                );
              })
              .toList(),
        ),
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.of(context).pop(),
          child: Text(strings.close),
        ),
      ],
    ),
  );
}
