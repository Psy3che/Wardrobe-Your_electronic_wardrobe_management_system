import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:wardrobe_client/l10n/en.dart';
import 'package:wardrobe_client/l10n/l10n.dart';

/// 从源码中找出所有 tr('...') 的中文原文。
Set<String> _sourceKeys() {
  final keys = <String>{};
  final call = RegExp(r"tr\('((?:[^'\\]|\\.)*)'");
  final color = RegExp(r"\('([^']+)', Color");
  for (final f in Directory('lib').listSync(recursive: true).whereType<File>()) {
    if (!f.path.endsWith('.dart') || f.path.contains('l10n')) continue;
    final src = f.readAsStringSync();
    for (final m in call.allMatches(src)) {
      keys.add(m.group(1)!.replaceAll(r'\n', '\n').replaceAll(r"\'", "'"));
    }
    if (f.path.endsWith('labels.dart')) keys.addAll(color.allMatches(src).map((m) => m.group(1)!));
  }
  return keys;
}

final _ph = RegExp(r'\{(\w+)\}');

void main() {
  test('every UI string has an English translation', () {
    final missing = _sourceKeys().where((k) => !en.containsKey(k)).toList();
    expect(missing, isEmpty, reason: 'Missing in en.dart:\n${missing.join('\n')}');
  });

  test('placeholders match between Chinese and English', () {
    for (final e in en.entries) {
      final zh = _ph.allMatches(e.key).map((m) => m.group(1)).toSet();
      final tx = _ph.allMatches(e.value).map((m) => m.group(1)).toSet();
      expect(tx, zh, reason: e.key);
    }
  });

  test('no Chinese left in English strings', () {
    final cjk = RegExp(r'[\u4e00-\u9fff]');
    expect(en.values.where(cjk.hasMatch), isEmpty);
  });

  test('tr switches language and fills placeholders', () {
    addTearDown(() => currentLanguage = AppLanguage.zh);
    currentLanguage = AppLanguage.zh;
    expect(tr('已穿 {n} 次', {'n': 3}), '已穿 3 次');
    currentLanguage = AppLanguage.en;
    expect(tr('已穿 {n} 次', {'n': 3}), 'Worn 3 times');
    expect(tr('没有收录的文字'), '没有收录的文字');
  });
}
