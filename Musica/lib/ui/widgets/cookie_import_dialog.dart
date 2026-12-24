import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/ui/i18n/app_strings.dart';
import 'package:ytmusic_client/ui/theme/app_theme.dart';

Future<String?> showCookieImportDialog(
  BuildContext context,
  AppStrings strings, {
  bool addAccount = false,
}) {
  var raw = '';
  return showDialog<String>(
    context: context,
    builder: (context) => AlertDialog(
      scrollable: true,
      title: Text(addAccount ? strings.addAccount : strings.cookieDialogTitle),
      content: SizedBox(
        width: 440,
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              strings.cookieDialogHint,
              style: const TextStyle(color: AppColors.textMuted),
            ),
            const SizedBox(height: 12),
            TextField(
              key: const ValueKey('account-cookie-input'),
              maxLines: 4,
              autocorrect: false,
              enableSuggestions: false,
              onChanged: (value) => raw = value,
              decoration: const InputDecoration(
                hintText: 'SAPISID=…; __Secure-3PAPISID=…',
              ),
            ),
          ],
        ),
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.of(context).pop(),
          child: Text(strings.cancel),
        ),
        FilledButton(
          onPressed: () => Navigator.of(context).pop(raw.trim()),
          child: Text(strings.saveCookies),
        ),
      ],
    ),
  );
}
