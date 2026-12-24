import 'package:material_ui/material_ui.dart';

final class VisualEffectsPreferences extends InheritedWidget {
  const VisualEffectsPreferences({
    super.key,
    required this.performanceMode,
    required this.pauseAnimationsWhenUnfocused,
    required super.child,
  });

  final bool performanceMode;
  final bool pauseAnimationsWhenUnfocused;

  static VisualEffectsPreferences? maybeOf(BuildContext context) =>
      context.dependOnInheritedWidgetOfExactType<VisualEffectsPreferences>();

  @override
  bool updateShouldNotify(VisualEffectsPreferences oldWidget) =>
      performanceMode != oldWidget.performanceMode ||
      pauseAnimationsWhenUnfocused != oldWidget.pauseAnimationsWhenUnfocused;
}

bool lifecycleAllowsAnimation(
  AppLifecycleState? state, {
  required bool pauseWhenUnfocused,
}) => switch (state) {
  null || AppLifecycleState.resumed => true,
  AppLifecycleState.inactive => !pauseWhenUnfocused,
  _ => false,
};
