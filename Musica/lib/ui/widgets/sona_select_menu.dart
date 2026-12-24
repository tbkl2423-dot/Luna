import 'dart:math' as math;

import 'package:flutter/gestures.dart';
import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';
import 'package:ytmusic_client/ui/theme/sona_icons.dart';

final class SonaSelectOption<T> {
  const SonaSelectOption({
    required this.value,
    required this.label,
    this.badge,
    this.itemKey,
  });

  final T value;
  final String label;
  final String? badge;
  final Key? itemKey;
}

class _SelectMenuFocus extends FocusNode {}

bool _isActivationKey(LogicalKeyboardKey key) =>
    key == LogicalKeyboardKey.enter ||
    key == LogicalKeyboardKey.numpadEnter ||
    key == LogicalKeyboardKey.space;

bool _isArrowKey(LogicalKeyboardKey key) =>
    key == LogicalKeyboardKey.arrowUp || key == LogicalKeyboardKey.arrowDown;

/// Obsidian dropdown selector styled identically across Statistics and Settings.
/// Uses `Navigator.push(PopupRoute)` (never `OverlayPortal` or raw `OverlayEntry`).
class SonaSelectMenu<T> extends StatefulWidget {
  const SonaSelectMenu({
    super.key,
    required this.options,
    required this.selectedValue,
    required this.onSelected,
    required this.semanticLabel,
    this.reducedMotion = false,
    this.width = 152,
    this.menuWidth = 210,
    this.menuKey,
    this.highlightKey,
  });

  final List<SonaSelectOption<T>> options;
  final T selectedValue;
  final ValueChanged<T> onSelected;
  final String semanticLabel;
  final bool reducedMotion;
  final double width;
  final double menuWidth;
  final Key? menuKey;
  final Key? highlightKey;

  // Keep global desktop player shortcuts from consuming menu navigation keys.
  static bool handlesKey(LogicalKeyboardKey key) =>
      FocusManager.instance.primaryFocus is _SelectMenuFocus &&
      (_isActivationKey(key) ||
          _isArrowKey(key) ||
          key == LogicalKeyboardKey.escape);

  @override
  State<SonaSelectMenu<T>> createState() => _SonaSelectMenuState<T>();
}

class _SonaSelectMenuState<T> extends State<SonaSelectMenu<T>> {
  final _focus = _SelectMenuFocus();
  bool _open = false;
  bool _hover = false;
  bool _showFocus = false;

  bool get _still =>
      widget.reducedMotion || MediaQuery.disableAnimationsOf(context);

  Future<void> _show() async {
    if (_open || widget.options.isEmpty) return;
    _focus.requestFocus();
    final navigator = Navigator.of(context);
    final anchor = context.findRenderObject()! as RenderBox;
    final options = widget.options;
    final selectedIndex = options.indexWhere(
      (o) => o.value == widget.selectedValue,
    );
    setState(() => _open = true);
    final picked = await navigator.push(
      _SonaSelectPopup<T>(
        anchor: anchor,
        options: options,
        selected: math.max(0, selectedIndex),
        reduced: _still,
        menuWidth: widget.menuWidth,
        menuKey: widget.menuKey,
        highlightKey: widget.highlightKey,
        label: MaterialLocalizations.of(context).modalBarrierDismissLabel,
      ),
    );
    if (!mounted) return;
    setState(() => _open = false);
    if (picked != null && picked.value != widget.selectedValue) {
      widget.onSelected(picked.value);
    }
  }

  @override
  void dispose() {
    _focus.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final options = widget.options;
    if (options.isEmpty) return const SizedBox.shrink();
    final selected = options.firstWhere(
      (o) => o.value == widget.selectedValue,
      orElse: () => options.first,
    );
    final duration = _still ? Duration.zero : const Duration(milliseconds: 180);
    return FocusableActionDetector(
      focusNode: _focus,
      mouseCursor: SystemMouseCursors.click,
      onShowHoverHighlight: (on) => setState(() => _hover = on),
      onShowFocusHighlight: (on) => setState(() => _showFocus = on),
      shortcuts: const {
        SingleActivator(LogicalKeyboardKey.enter): ActivateIntent(),
        SingleActivator(LogicalKeyboardKey.numpadEnter): ActivateIntent(),
        SingleActivator(LogicalKeyboardKey.space): ActivateIntent(),
        SingleActivator(LogicalKeyboardKey.arrowDown): ActivateIntent(),
        SingleActivator(LogicalKeyboardKey.arrowUp): ActivateIntent(),
      },
      actions: {
        ActivateIntent: CallbackAction<ActivateIntent>(
          onInvoke: (_) {
            _show();
            return null;
          },
        ),
      },
      child: Semantics(
        button: true,
        expanded: _open,
        label: widget.semanticLabel,
        value: selected.label,
        onTap: _show,
        excludeSemantics: true,
        child: GestureDetector(
          onTap: _show,
          child: AnimatedContainer(
            duration: duration,
            height: 38,
            width: widget.width,
            padding: const EdgeInsets.symmetric(horizontal: 13),
            decoration: BoxDecoration(
              color: _open || _hover
                  ? const Color(0xff27272a)
                  : const Color(0xff1c1c1f),
              borderRadius: BorderRadius.circular(12),
              border: Border.all(
                color: _open || _showFocus
                    ? const Color(0xff96969e)
                    : const Color(0xff303036),
              ),
            ),
            child: Row(
              children: [
                Expanded(
                  child: AnimatedSwitcher(
                    duration: duration,
                    layoutBuilder: (child, previous) => Stack(
                      alignment: Alignment.centerLeft,
                      children: [...previous, ?child],
                    ),
                    child: Text(
                      selected.label,
                      key: ValueKey(selected.value),
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: _kOptionLabelStyle,
                    ),
                  ),
                ),
                const SizedBox(width: 6),
                AnimatedRotation(
                  duration: duration,
                  turns: _open ? .5 : 0,
                  child: const Icon(
                    SonaIcons.collapseDown,
                    size: 15,
                    color: Color(0xffbcbcc3),
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

const _kOptionLabelStyle = TextStyle(
  fontSize: 13,
  fontWeight: FontWeight.w500,
  color: Color(0xfff5f5f5),
);
const _kRowStep = 35.0;

class _SonaSelectPopup<T> extends PopupRoute<SonaSelectOption<T>> {
  _SonaSelectPopup({
    required this.anchor,
    required this.options,
    required this.selected,
    required this.reduced,
    required this.menuWidth,
    required this.label,
    this.menuKey,
    this.highlightKey,
  });

  final RenderBox anchor;
  final List<SonaSelectOption<T>> options;
  final int selected;
  final bool reduced;
  final double menuWidth;
  final String label;
  final Key? menuKey;
  final Key? highlightKey;

  @override
  Color get barrierColor => Colors.transparent;
  @override
  bool get barrierDismissible => true;
  @override
  String get barrierLabel => label;
  @override
  Duration get transitionDuration =>
      reduced ? Duration.zero : const Duration(milliseconds: 180);
  @override
  Duration get reverseTransitionDuration =>
      reduced ? Duration.zero : const Duration(milliseconds: 120);

  @override
  Widget buildPage(
    BuildContext context,
    Animation<double> animation,
    Animation<double> secondaryAnimation,
  ) {
    return LayoutBuilder(
      builder: (context, box) {
        if (!anchor.attached || !anchor.hasSize) return const SizedBox.shrink();
        final overlay = navigator!.overlay!.context.findRenderObject();
        final rect =
            anchor.localToGlobal(Offset.zero, ancestor: overlay) & anchor.size;
        final below = box.maxHeight - rect.bottom - 14;
        final above = rect.top - 14;
        final wanted = math.min(8, options.length) * _kRowStep + 7;
        final up = below < wanted && above > below;
        final height = math.min(wanted, math.max(0.0, up ? above : below));
        final width = math.min(menuWidth, box.maxWidth - 16);
        final left = rect.left.clamp(8.0, box.maxWidth - width - 8);
        final motion = animation.drive(CurveTween(curve: Curves.easeOutCubic));
        return Stack(
          children: [
            Positioned(
              left: left,
              top: up ? rect.top - height - 6 : rect.bottom + 6,
              width: width,
              height: height,
              child: FadeTransition(
                opacity: motion,
                child: ScaleTransition(
                  scale: Tween(begin: .95, end: 1.0).animate(motion),
                  alignment: up ? Alignment.bottomLeft : Alignment.topLeft,
                  child: _SonaSelectList<T>(
                    options: options,
                    selected: selected,
                    reduced: reduced,
                    height: height,
                    menuKey: menuKey,
                    highlightKey: highlightKey,
                  ),
                ),
              ),
            ),
          ],
        );
      },
    );
  }
}

class _SonaSelectList<T> extends StatefulWidget {
  const _SonaSelectList({
    required this.options,
    required this.selected,
    required this.reduced,
    required this.height,
    this.menuKey,
    this.highlightKey,
  });

  final List<SonaSelectOption<T>> options;
  final int selected;
  final bool reduced;
  final double height;
  final Key? menuKey;
  final Key? highlightKey;

  @override
  State<_SonaSelectList<T>> createState() => _SonaSelectListState<T>();
}

class _SonaSelectListState<T> extends State<_SonaSelectList<T>> {
  final _focus = _SelectMenuFocus();
  late int _hot = widget.selected;
  late final _scroll = ScrollController(
    initialScrollOffset: math.max(
      0,
      (_hot + 1) * _kRowStep + 7 - widget.height,
    ),
  );
  int? _pointer;
  bool _keyboard = false;

  @override
  void dispose() {
    _focus.dispose();
    _scroll.dispose();
    super.dispose();
  }

  void _choose(int i) {
    if (ModalRoute.isCurrentOf(context) == true) {
      Navigator.pop(context, widget.options[i]);
    }
  }

  void _highlight(int i, {bool keyboard = false}) {
    if (i < 0 || i >= widget.options.length) return;
    if (_hot != i || _keyboard != keyboard) {
      setState(() {
        _hot = i;
        _keyboard = keyboard;
      });
    }
    if (keyboard && _scroll.hasClients) {
      final top = i * _kRowStep;
      final bottom = top + _kRowStep - _scroll.position.viewportDimension;
      final next = math.max(bottom, math.min(_scroll.offset, top));
      _scroll.jumpTo(next.clamp(0.0, _scroll.position.maxScrollExtent));
    }
  }

  KeyEventResult _key(FocusNode node, KeyEvent event) {
    if (event is KeyUpEvent) return KeyEventResult.ignored;
    final k = event.logicalKey;
    final last = widget.options.length - 1;
    if (_isActivationKey(k)) {
      if (event is KeyDownEvent) _choose(_hot);
    } else if (k == LogicalKeyboardKey.tab || k == LogicalKeyboardKey.escape) {
      Navigator.maybePop(context);
    } else if (_isArrowKey(k)) {
      _highlight(
        _hot + (k == LogicalKeyboardKey.arrowUp ? -1 : 1),
        keyboard: true,
      );
    } else if (k == LogicalKeyboardKey.home || k == LogicalKeyboardKey.end) {
      _highlight(k == LogicalKeyboardKey.home ? 0 : last, keyboard: true);
    } else {
      final ch = event.character?.toLowerCase();
      final keys = HardwareKeyboard.instance;
      if (ch == null ||
          ch.isEmpty ||
          keys.isControlPressed ||
          keys.isMetaPressed ||
          keys.isAltPressed) {
        return KeyEventResult.ignored;
      }
      for (var step = 1; step <= last + 1; step++) {
        final i = (_hot + step) % (last + 1);
        if (widget.options[i].label.toLowerCase().startsWith(ch)) {
          _highlight(i, keyboard: true);
          break;
        }
      }
    }
    return KeyEventResult.handled;
  }

  Widget _row(int i, SonaSelectOption<T> option) {
    return Padding(
      padding: EdgeInsets.only(bottom: i == widget.options.length - 1 ? 0 : 1),
      child: MouseRegion(
        cursor: SystemMouseCursors.click,
        onEnter: (_) => _highlight(i),
        child: Semantics(
          selected: i == widget.selected,
          button: true,
          onTap: () => _choose(i),
          child: GestureDetector(
            key: option.itemKey,
            supportedDevices: const {
              PointerDeviceKind.touch,
              PointerDeviceKind.stylus,
              PointerDeviceKind.invertedStylus,
            },
            excludeFromSemantics: true,
            behavior: HitTestBehavior.opaque,
            onTap: () => _choose(i),
            child: Container(
              height: _kRowStep - 1,
              padding: const EdgeInsets.symmetric(horizontal: 10),
              child: Row(
                children: [
                  Expanded(
                    child: Text(
                      option.label,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: _kOptionLabelStyle,
                    ),
                  ),
                  if (option.badge != null)
                    Container(
                      margin: const EdgeInsets.only(left: 6),
                      padding: const EdgeInsets.symmetric(
                        horizontal: 6,
                        vertical: 3,
                      ),
                      decoration: BoxDecoration(
                        color: const Color(0x16ffffff),
                        borderRadius: BorderRadius.circular(5),
                      ),
                      child: Text(
                        option.badge!,
                        style: const TextStyle(
                          color: Color(0xffd6d6db),
                          fontSize: 10,
                        ),
                      ),
                    ),
                  const SizedBox(width: 8),
                  if (i == widget.selected)
                    const Icon(SonaIcons.check, size: 15, color: Colors.white)
                  else
                    const SizedBox(width: 15),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final count = widget.options.length;
    final duration = widget.reduced || _keyboard
        ? Duration.zero
        : const Duration(milliseconds: 220);
    return Focus(
      autofocus: true,
      focusNode: _focus,
      onKeyEvent: _key,
      child: Material(
        key: widget.menuKey,
        color: const Color(0xff1c1c1f),
        elevation: 4,
        shadowColor: const Color(0x50000000),
        borderRadius: BorderRadius.circular(12),
        clipBehavior: Clip.antiAlias,
        child: Padding(
          padding: const EdgeInsets.all(4),
          child: LayoutBuilder(
            builder: (context, bounds) {
              int? at(Offset p) {
                if (!(Offset.zero & bounds.biggest).contains(p)) return null;
                final i = ((p.dy + _scroll.offset) / _kRowStep).floor();
                return i >= 0 && i < count ? i : null;
              }

              return Listener(
                onPointerDown: (e) {
                  if (e.kind == PointerDeviceKind.mouse &&
                      e.buttons == kPrimaryMouseButton) {
                    _pointer = e.pointer;
                    _highlight(at(e.localPosition) ?? _hot);
                  }
                },
                onPointerMove: (e) {
                  if (_pointer == e.pointer) {
                    _highlight(at(e.localPosition) ?? _hot);
                  }
                },
                onPointerCancel: (_) => _pointer = null,
                onPointerUp: (e) {
                  if (_pointer != e.pointer) return;
                  _pointer = null;
                  final i = at(e.localPosition);
                  if (i != null) _choose(i);
                },
                child: SingleChildScrollView(
                  controller: _scroll,
                  child: Stack(
                    children: [
                      AnimatedPositioned(
                        key: widget.highlightKey,
                        duration: duration,
                        curve: Curves.easeOutCubic,
                        left: 0,
                        right: 0,
                        top: _hot * _kRowStep,
                        height: _kRowStep - 1,
                        child: DecoratedBox(
                          decoration: BoxDecoration(
                            borderRadius: BorderRadius.circular(8),
                            color: const Color(0xff303033),
                          ),
                        ),
                      ),
                      Column(
                        children: [
                          for (final (i, option) in widget.options.indexed)
                            _row(i, option),
                        ],
                      ),
                    ],
                  ),
                ),
              );
            },
          ),
        ),
      ),
    );
  }
}
