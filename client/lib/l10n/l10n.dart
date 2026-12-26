import 'package:material_ui/material_ui.dart';

import 'en.dart';

/// 界面语言。新增语言时：在这里加一项，并提供一份与 en.dart 同结构的翻译表。
enum AppLanguage {
  zh('zh', '简体中文'),
  en('en', 'English');

  const AppLanguage(this.code, this.nativeName);
  final String code;

  /// 用该语言自己的文字显示语言名称，方便看不懂当前语言的用户找到入口。
  final String nativeName;

  Locale get locale => Locale(code);

  static AppLanguage fromCode(String? code) =>
      AppLanguage.values.firstWhere((l) => l.code == code, orElse: () => AppLanguage.zh);
}

/// 当前语言（默认中文）。由 AppState 设置；请求后端时也会带上（Accept-Language）。
AppLanguage currentLanguage = AppLanguage.zh;

const _tables = <AppLanguage, Map<String, String>>{AppLanguage.en: en};

final _placeholder = RegExp(r'\{(\w+)\}');

/// 取当前语言的界面文字。以中文原文为键，`{name}` 为占位符：
///
///     tr('共 {n} 件', {'n': 3})
///
/// 未收录的文字原样显示中文，便于发现漏译。
String tr(String zh, [Map<String, Object?> args = const {}]) {
  final text = _tables[currentLanguage]?[zh] ?? zh;
  if (args.isEmpty) return text;
  return text.replaceAllMapped(_placeholder, (m) => '${args[m.group(1)] ?? ''}');
}

/// 当前语言是否需要在词与词之间加空格（用于拼接短语）。
bool get spacedLanguage => currentLanguage != AppLanguage.zh;
