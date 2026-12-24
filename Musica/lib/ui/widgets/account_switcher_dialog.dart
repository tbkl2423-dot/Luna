import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/state/commands.dart';
import 'package:ytmusic_client/state/models/models.dart';
import 'package:ytmusic_client/state/settings_state.dart';
import 'package:ytmusic_client/ui/escritorio.dart';
import 'package:ytmusic_client/ui/i18n/app_strings.dart';
import 'package:ytmusic_client/ui/theme/app_theme.dart';
import 'package:ytmusic_client/ui/theme/sona_icons.dart';
import 'package:ytmusic_client/ui/widgets/cookie_import_dialog.dart';
import 'package:ytmusic_client/ui/widgets/profile_avatar.dart';

Future<void> showAccountSwitcher(
  BuildContext context,
  SettingsState settings,
  AppStrings strings,
) => showDialog<void>(
  context: context,
  builder: (_) => _AccountSwitcherDialog(settings: settings, strings: strings),
);

final class _AccountSwitcherDialog extends StatefulWidget {
  const _AccountSwitcherDialog({required this.settings, required this.strings});

  final SettingsState settings;
  final AppStrings strings;

  @override
  State<_AccountSwitcherDialog> createState() => _AccountSwitcherDialogState();
}

final class _AccountSwitcherDialogState extends State<_AccountSwitcherDialog> {
  String? _error;
  late final bool _openedSignedIn;
  final _otras = Escritorio.otrasCuentas();

  @override
  void initState() {
    super.initState();
    _openedSignedIn = widget.settings.hasSignedInSession;
  }

  Future<void> _change(
    Future<CommandResult> Function() command, {
    bool closeOnSuccess = false,
    bool importing = false,
  }) async {
    setState(() => _error = null);
    final result = await command();
    if (!mounted || ModalRoute.of(context)?.isCurrent != true) return;
    if (result.ok && closeOnSuccess) {
      Navigator.of(context).pop();
    } else if (!result.ok) {
      setState(
        () => _error = importing
            ? widget.strings.cookiesFailed
            : widget.strings.accountChangeFailed,
      );
    }
  }

  Future<void> _addAccountWithGoogle() async {
    if (!widget.settings.supportsGoogleSignIn) {
      await _addAccountWithCookies();
      return;
    }
    setState(() => _error = null);
    final result = await widget.settings.signInWithGoogle(
      windowTitle: widget.strings.googleSignInWindowTitle,
    );
    if (!mounted || ModalRoute.of(context)?.isCurrent != true) return;
    switch (result) {
      case CommandSuccess<bool>(value: true):
        Navigator.of(context).pop();
      case CommandSuccess<bool>(value: false):
        // User closed the sign-in window; keep the active account untouched.
        break;
      case CommandSuccess():
        Navigator.of(context).pop();
      case CommandFailure(:final failure):
        setState(
          () => _error = failure.userMessage.isNotEmpty
              ? failure.userMessage
              : widget.strings.googleSignInFailed,
        );
    }
  }

  Future<void> _addAccountWithCookies() async {
    final raw = await showCookieImportDialog(
      context,
      widget.strings,
      addAccount: true,
    );
    if (!mounted || raw == null || raw.isEmpty) return;
    await _change(
      () => widget.settings.importCookieHeader(raw),
      closeOnSuccess: true,
      importing: true,
    );
  }

  @override
  Widget build(BuildContext context) {
    final settings = widget.settings;
    final strings = widget.strings;
    return ListenableBuilder(
      listenable: settings,
      builder: (context, _) {
        if (_openedSignedIn && !settings.hasSignedInSession) {
          return const SizedBox.shrink();
        }
        final signingInGoogle = settings.isSigningInWithGoogle;
        final busy = settings.isSwitchingAccount || signingInGoogle;
        final accounts = settings.accounts;
        final active = settings.activeAccount;
        return Dialog(
          alignment: MediaQuery.sizeOf(context).width >= 720
              ? Alignment.topRight
              : Alignment.center,
          insetPadding: const EdgeInsets.fromLTRB(16, 64, 20, 24),
          backgroundColor: const Color(0xFF121216),
          shadowColor: Colors.black,
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(18),
            side: BorderSide(color: Colors.white.withValues(alpha: 0.10)),
          ),
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 360),
            child: SingleChildScrollView(
              padding: const EdgeInsets.all(14),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Row(
                    children: [
                      Expanded(
                        child: Text(
                          strings.switchAccount,
                          style: Theme.of(context).textTheme.titleMedium,
                        ),
                      ),
                      IconButton(
                        tooltip: strings.cancel,
                        onPressed: () => Navigator.of(context).pop(),
                        icon: const Icon(SonaIcons.close, size: 18),
                      ),
                    ],
                  ),
                  if (active != null)
                    _accountRow(
                      active,
                      accounts.indexOf(active),
                      active: true,
                      busy: busy,
                    )
                  else
                    ListTile(
                      leading: const Icon(SonaIcons.account),
                      title: Text(strings.accountAnonymous),
                    ),
                  for (var i = 0; i < accounts.length; i++)
                    if (accounts[i].id != active?.id)
                      _accountRow(accounts[i], i, active: false, busy: busy),
                  const Divider(),
                  ListTile(
                    key: const ValueKey('add-saved-account'),
                    leading: const Icon(SonaIcons.newPlaylist, size: 18),
                    title: Text(strings.addAccount),
                    enabled: !busy,
                    onTap: busy ? null : _addAccountWithGoogle,
                  ),
                  if (active != null)
                    ListTile(
                      key: const ValueKey('remove-active-account'),
                      leading: const Icon(SonaIcons.signOut, size: 19),
                      title: Text(strings.signOut),
                      enabled: !busy,
                      onTap: busy
                          ? null
                          : () => _change(
                              () => settings.removeAccount(active.id),
                              closeOnSuccess: accounts.length <= 1,
                            ),
                    ),
                  if (_otras.isNotEmpty) ...[
                    const Divider(),
                    const Padding(
                      padding: EdgeInsets.fromLTRB(16, 6, 16, 4),
                      child: Text(
                        'Otras cuentas de música',
                        style: TextStyle(
                          fontSize: 12.5,
                          color: AppColors.textMuted,
                        ),
                      ),
                    ),
                    for (final p in _otras) ...[
                      ListTile(
                        key: ValueKey('otra-cuenta-${p.id}'),
                        dense: true,
                        selected: p.id == Escritorio.cuenta.value,
                        selectedTileColor: Colors.white.withValues(alpha: 0.06),
                        leading: const Icon(SonaIcons.account, size: 18),
                        title: Text(p.nombre),
                        subtitle: Text(
                          !p.conectada
                              ? 'Sin conectar'
                              : p.id == Escritorio.cuenta.value
                              ? 'Es la que lee tu Biblioteca'
                              : 'Conectada',
                        ),
                        trailing: Text(
                          !p.conectada
                              ? 'Conectar'
                              : p.id == Escritorio.cuenta.value
                              ? 'Actualizar'
                              : 'Usar',
                          style: const TextStyle(
                            fontSize: 12.5,
                            fontWeight: FontWeight.w600,
                          ),
                        ),
                        onTap: () {
                          Escritorio.otraCuenta(p.id, conectada: p.conectada);
                          Navigator.of(context).pop();
                        },
                      ),
                      if (p.conectada && p.id == Escritorio.cuenta.value)
                        ListTile(
                          key: ValueKey('cambiar-cuenta-${p.id}'),
                          dense: true,
                          leading: const SizedBox(width: 18),
                          title: Text(
                            'Entrar con otra cuenta de ${p.nombre}',
                            style: const TextStyle(
                              fontSize: 12.5,
                              color: AppColors.textMuted,
                            ),
                          ),
                          onTap: () {
                            Escritorio.otraCuenta(p.id, conectada: false);
                            Navigator.of(context).pop();
                          },
                        ),
                    ],
                  ],
                  if (busy) ...[
                    const SizedBox(height: 6),
                    Text(
                      signingInGoogle
                          ? strings.waitingForGoogleSignIn
                          : strings.switchingAccount,
                      style: const TextStyle(
                        fontSize: 12.5,
                        color: AppColors.textMuted,
                      ),
                    ),
                    const SizedBox(height: 8),
                    const LinearProgressIndicator(),
                  ],
                  if (_error case final error?) ...[
                    const SizedBox(height: 6),
                    Text(
                      error,
                      style: const TextStyle(
                        fontSize: 12.5,
                        color: AppColors.danger,
                      ),
                    ),
                  ],
                ],
              ),
            ),
          ),
        );
      },
    );
  }

  Widget _accountRow(
    SavedAccount account,
    int index, {
    required bool active,
    required bool busy,
  }) {
    final strings = widget.strings;
    final name =
        widget.settings.profileName(account) ??
        (account.displayName.isEmpty
            ? strings.savedAccountName(index + 1)
            : account.displayName);
    final handle = account.handleOrEmail;
    // La Biblioteca puede ser de Apple Music u otra: tocar esta la regresa a la de YouTube.
    final deOtra = Escritorio.cuenta.value.isNotEmpty;
    return ListTile(
      key: ValueKey('saved-account-${account.id}'),
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(10)),
      selected: active && !deOtra,
      selectedTileColor: Colors.white.withValues(alpha: 0.06),
      leading: ProfileAvatar(
        size: 34,
        source: widget.settings.profileAvatar(account) ?? account.avatarUrl,
        initials: computeProfileInitials(
          displayName: name,
          email: handle,
          authenticated: true,
        ),
      ),
      title: Text(name, maxLines: 1, overflow: TextOverflow.ellipsis),
      subtitle: handle != null && handle.isNotEmpty
          ? Padding(
              padding: const EdgeInsets.only(top: 2),
              child: Text(
                handle,
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: const TextStyle(
                  fontSize: 12,
                  color: AppColors.textMuted,
                ),
              ),
            )
          : null,
      onTap: busy || (active && !deOtra)
          ? null
          : () {
              if (deOtra) Escritorio.elegirCuenta('');
              if (active) {
                Navigator.of(context).pop();
                return;
              }
              _change(
                () => widget.settings.switchAccount(account.id),
                closeOnSuccess: true,
              );
            },
      trailing: active && deOtra
          ? const Text(
              'Usar',
              style: TextStyle(fontSize: 12.5, fontWeight: FontWeight.w600),
            )
          : active
          ? Semantics(
              label: strings.activeAccount,
              child: const Icon(SonaIcons.check, size: 16),
            )
          : IconButton(
              tooltip: '${strings.removeAccount} · $name',
              onPressed: busy
                  ? null
                  : () => _change(
                      () => widget.settings.removeAccount(account.id),
                    ),
              icon: const Icon(
                SonaIcons.signOut,
                size: 17,
                color: AppColors.textMuted,
              ),
            ),
    );
  }
}
