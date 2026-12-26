import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import 'api/api_client.dart';
import 'screens/home_shell.dart';
import 'screens/login_screen.dart';
import 'state/app_state.dart';
import 'l10n/l10n.dart';

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  final state = AppState(ApiClient())..restore();
  runApp(ChangeNotifierProvider.value(value: state, child: const WardrobeApp()));
}

class WardrobeApp extends StatelessWidget {
  const WardrobeApp({super.key});

  @override
  Widget build(BuildContext context) {
    final seed = const Color(0xFF8B6F4E);
    final lang = context.watch<AppState>().language;
    return MaterialApp(
      locale: lang.locale,
      supportedLocales: [for (final l in AppLanguage.values) l.locale],
      // Material / Cupertino / Widgets 内置文字（日期选择器、"粘贴"等）随语言切换
      localizationsDelegates: GlobalMaterialLocalizations.delegates,
      onGenerateTitle: (_) => tr('数字衣橱'),
      debugShowCheckedModeBanner: false,
      theme: ThemeData(
        colorScheme: ColorScheme.fromSeed(seedColor: seed),
        useMaterial3: true,
        scaffoldBackgroundColor: const Color(0xFFFAF8F5),
      ),
      darkTheme: ThemeData(colorScheme: ColorScheme.fromSeed(seedColor: seed, brightness: Brightness.dark)),
      // 切换语言时整体重建界面，所有文字立即换成新语言
      home: KeyedSubtree(key: ValueKey(lang), child: const _Root()),
    );
  }
}

class _Root extends StatelessWidget {
  const _Root();

  @override
  Widget build(BuildContext context) {
    final s = context.watch<AppState>();
    if (!s.ready) return const Scaffold(body: Center(child: CircularProgressIndicator()));
    return s.loggedIn ? const HomeShell() : const LoginScreen();
  }
}
