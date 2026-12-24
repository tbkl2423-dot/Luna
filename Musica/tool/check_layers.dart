// Zero-dependency Dart layer boundary checker for ytmusic_client.
//
// Enforces ARCHITECTURE.md §1 one-way dependency rules using only `dart:io`:
//   - `lib/core/**` and `lib/state/**` must not import or export Flutter UI
//     packages (`package:flutter/material.dart`, `package:flutter/widgets.dart`,
//     `package:flutter/cupertino.dart`, `package:material_ui/**`,
//     `package:cupertino_ui/**`).
//   - `lib/ui/**` and `lib/ui_debug/**` must not import or export
//     `package:ytmusic_client/core/**` (or relative paths resolving into
//     `lib/core/`).
//   - Upward dependencies (`core` -> `state`/`ui`/`ui_debug`, `state` ->
//     `ui`/`ui_debug`) are also rejected.
//
// Usage:
//   dart run tool/check_layers.dart [project_root]
import 'dart:io';

const String _packagePrefix = 'package:ytmusic_client/';

const Set<String> _forbiddenFlutterUiExact = {
  'dart:ui',
  'package:flutter/material.dart',
  'package:flutter/widgets.dart',
  'package:flutter/cupertino.dart',
  'package:flutter/painting.dart',
};

const List<String> _forbiddenFlutterUiPrefixes = [
  'package:material_ui/',
  'package:cupertino_ui/',
];

final class LayerViolation {
  const LayerViolation({
    required this.relativePath,
    required this.line,
    required this.rule,
  });

  final String relativePath;
  final int line;
  final String rule;

  @override
  String toString() => '$relativePath:$line: $rule';
}

final class LayerCheckResult {
  const LayerCheckResult({
    required this.scannedFiles,
    required this.violations,
  });

  final int scannedFiles;
  final List<LayerViolation> violations;
}

final class _DirectiveMatch {
  const _DirectiveMatch({
    required this.kind,
    required this.uri,
    required this.line,
  });

  final String kind;
  final String uri;
  final int line;
}

void main(List<String> args) {
  final rootPath = args.isNotEmpty ? args.first : Directory.current.path;
  final rootDir = Directory(rootPath);
  if (!rootDir.existsSync()) {
    stderr.writeln('check_layers: directory does not exist: $rootPath');
    exitCode = 2;
    return;
  }

  final result = checkProjectLayers(rootDir);
  if (result.violations.isNotEmpty) {
    for (final violation in result.violations) {
      stdout.writeln(violation.toString());
    }
    stderr.writeln(
      'check_layers: FAILED (${result.violations.length} violation(s) across ${result.scannedFiles} file(s))',
    );
    exitCode = 1;
    return;
  }

  stdout.writeln(
    'check_layers: OK (${result.scannedFiles} file(s) scanned, 0 violations)',
  );
  exitCode = 0;
}

LayerCheckResult checkProjectLayers(Directory projectRoot) {
  final libDir = Directory('${projectRoot.path}${Platform.pathSeparator}lib');
  if (!libDir.existsSync()) {
    return const LayerCheckResult(scannedFiles: 0, violations: []);
  }

  final dartFiles =
      libDir
          .listSync(recursive: true, followLinks: false)
          .whereType<File>()
          .where((f) => f.path.toLowerCase().endsWith('.dart'))
          .toList()
        ..sort((a, b) => a.path.compareTo(b.path));

  final violations = <LayerViolation>[];
  final rootNorm = _normalizePath(projectRoot.absolute.path);

  for (final file in dartFiles) {
    final absNorm = _normalizePath(file.absolute.path);
    final relPath = absNorm.startsWith('$rootNorm/')
        ? absNorm.substring(rootNorm.length + 1)
        : absNorm;
    final content = file.readAsStringSync();
    violations.addAll(
      checkFileContent(relativePath: relPath, content: content),
    );
  }

  return LayerCheckResult(
    scannedFiles: dartFiles.length,
    violations: violations,
  );
}

List<LayerViolation> checkFileContent({
  required String relativePath,
  required String content,
}) {
  final normPath = _normalizePath(relativePath);
  if (!normPath.startsWith('lib/')) {
    return const [];
  }

  final relFromLib = normPath.substring('lib/'.length);
  final layer = _classifyLayer(relFromLib);
  if (layer == null) {
    return const [];
  }

  final directives = _extractDirectives(content);
  final violations = <LayerViolation>[];

  for (final directive in directives) {
    final uri = directive.uri.trim();
    if (uri.isEmpty) {
      continue;
    }

    if (layer == 'core' || layer == 'state') {
      if (_isForbiddenFlutterUiUri(uri)) {
        violations.add(
          LayerViolation(
            relativePath: normPath,
            line: directive.line,
            rule:
                "lib/$layer/** must not ${directive.kind} Flutter UI package '$uri'",
          ),
        );
        continue;
      }
    }

    final targetLayer = _resolveTargetLibLayer(
      relFileFromLib: relFromLib,
      directiveUri: uri,
    );
    if (targetLayer == null) {
      continue;
    }

    if ((layer == 'ui' || layer == 'ui_debug') && targetLayer == 'core') {
      violations.add(
        LayerViolation(
          relativePath: normPath,
          line: directive.line,
          rule: "lib/$layer/** must not ${directive.kind} lib/core/ ('$uri')",
        ),
      );
    } else if (layer == 'core' &&
        (targetLayer == 'state' ||
            targetLayer == 'ui' ||
            targetLayer == 'ui_debug')) {
      violations.add(
        LayerViolation(
          relativePath: normPath,
          line: directive.line,
          rule:
              "lib/core/** must not ${directive.kind} lib/$targetLayer/ ('$uri')",
        ),
      );
    } else if (layer == 'state' &&
        (targetLayer == 'ui' || targetLayer == 'ui_debug')) {
      violations.add(
        LayerViolation(
          relativePath: normPath,
          line: directive.line,
          rule:
              "lib/state/** must not ${directive.kind} lib/$targetLayer/ ('$uri')",
        ),
      );
    }
  }

  return violations;
}

String? _classifyLayer(String relFromLib) {
  if (relFromLib.startsWith('core/')) return 'core';
  if (relFromLib.startsWith('state/')) return 'state';
  if (relFromLib.startsWith('ui/')) return 'ui';
  if (relFromLib.startsWith('ui_debug/')) return 'ui_debug';
  return null;
}

bool _isForbiddenFlutterUiUri(String uri) {
  if (_forbiddenFlutterUiExact.contains(uri)) {
    return true;
  }
  for (final prefix in _forbiddenFlutterUiPrefixes) {
    if (uri.startsWith(prefix)) {
      return true;
    }
  }
  return false;
}

String? _resolveTargetLibLayer({
  required String relFileFromLib,
  required String directiveUri,
}) {
  if (directiveUri.startsWith(_packagePrefix)) {
    final pkgSubpath = directiveUri.substring(_packagePrefix.length);
    return _classifyLayer(pkgSubpath);
  }

  // Any other scheme URI (dart:, package:other/, etc.) does not target lib/.
  final colonIdx = directiveUri.indexOf(':');
  final slashIdx = directiveUri.indexOf('/');
  if (colonIdx != -1 && (slashIdx == -1 || colonIdx < slashIdx)) {
    return null;
  }

  // Relative URI resolved against the file's path inside lib/.
  final baseUri = Uri(path: '/$relFileFromLib');
  final resolved = baseUri.resolve(directiveUri).path;
  final trimmed = resolved.startsWith('/') ? resolved.substring(1) : resolved;
  return _classifyLayer(trimmed);
}

List<_DirectiveMatch> _extractDirectives(String source) {
  final stripped = _stripCommentsPreservingLines(source);
  final pattern = RegExp(
    r'''(?:^|[;\r\n}])[\t ]*(import|export|part(?!\s+of\b))\s+(?:r)?(['"])([^'"\r\n]+)\2''',
  );

  final matches = <_DirectiveMatch>[];
  for (final match in pattern.allMatches(stripped)) {
    final kind = match.group(1)!;
    final uri = match.group(3)!;
    final keywordStart = stripped.indexOf(kind, match.start);
    final line = _lineNumberAt(stripped, keywordStart);
    matches.add(_DirectiveMatch(kind: kind, uri: uri, line: line));
  }
  return matches;
}

String _stripCommentsPreservingLines(String input) {
  final out = StringBuffer();
  final len = input.length;
  var i = 0;

  while (i < len) {
    final ch = input[i];

    // Line comment: preserve newline, blank out everything else.
    if (ch == '/' && i + 1 < len && input[i + 1] == '/') {
      out.write('  ');
      i += 2;
      while (i < len && input[i] != '\n') {
        out.write(input[i] == '\r' ? '\r' : ' ');
        i++;
      }
      continue;
    }

    // Block comment (supports Dart nested /* /* */ */ comments).
    if (ch == '/' && i + 1 < len && input[i + 1] == '*') {
      var depth = 1;
      out.write('  ');
      i += 2;
      while (i < len && depth > 0) {
        if (input[i] == '/' && i + 1 < len && input[i + 1] == '*') {
          depth++;
          out.write('  ');
          i += 2;
        } else if (input[i] == '*' && i + 1 < len && input[i + 1] == '/') {
          depth--;
          out.write('  ');
          i += 2;
        } else {
          out.write(input[i] == '\n' || input[i] == '\r' ? input[i] : ' ');
          i++;
        }
      }
      continue;
    }

    // Single-line string literal: preserve verbatim so URI quotes remain intact
    // and '//' inside strings is not mistaken for a comment.
    if (ch == "'" || ch == '"') {
      final isTriple = i + 2 < len && input[i + 1] == ch && input[i + 2] == ch;
      if (isTriple) {
        out.write(ch * 3);
        i += 3;
        while (i < len) {
          if (input[i] == ch &&
              i + 2 < len &&
              input[i + 1] == ch &&
              input[i + 2] == ch) {
            out.write(ch * 3);
            i += 3;
            break;
          }
          if (input[i] == r'\' && i + 1 < len) {
            out.write(input[i]);
            out.write(input[i + 1]);
            i += 2;
            continue;
          }
          out.write(input[i]);
          i++;
        }
        continue;
      }

      out.write(ch);
      i++;
      while (i < len) {
        if (input[i] == r'\' && i + 1 < len) {
          out.write(input[i]);
          out.write(input[i + 1]);
          i += 2;
          continue;
        }
        out.write(input[i]);
        if (input[i] == ch || input[i] == '\n') {
          i++;
          break;
        }
        i++;
      }
      continue;
    }

    out.write(ch);
    i++;
  }

  return out.toString();
}

int _lineNumberAt(String text, int offset) {
  var line = 1;
  for (var i = 0; i < offset && i < text.length; i++) {
    if (text.codeUnitAt(i) == 0x0A) {
      line++;
    }
  }
  return line;
}

String _normalizePath(String path) {
  final replaced = path.replaceAll('\\', '/');
  if (replaced.endsWith('/') && replaced.length > 1) {
    return replaced.substring(0, replaced.length - 1);
  }
  return replaced;
}
