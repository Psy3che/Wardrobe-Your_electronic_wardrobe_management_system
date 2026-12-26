import 'package:material_ui/material_ui.dart';

import 'package:provider/provider.dart';

import '../state/app_state.dart';
import 'outfits_screen.dart';
import 'settings_screen.dart';
import 'stats_screen.dart';
import 'wardrobe_screen.dart';
import '../l10n/l10n.dart';

/// 主框架：窄屏用底部导航（iOS/手机浏览器），宽屏用侧边导航（桌面浏览器）。
class HomeShell extends StatefulWidget {
  const HomeShell({super.key});

  @override
  State<HomeShell> createState() => _HomeShellState();
}

class _HomeShellState extends State<HomeShell> {
  late int _index = context.read<AppState>().tab;

  void _go(int i) {
    setState(() => _index = i);
    context.read<AppState>().tab = i;
  }
  static const _pages = [WardrobeScreen(), OutfitsScreen(), StatsScreen(), SettingsScreen()];
  static List<(IconData, IconData, String)> get _dest => [
    (Icons.checkroom_outlined, Icons.checkroom, tr('衣橱')),
    (Icons.style_outlined, Icons.style, tr('搭配')),
    (Icons.insights_outlined, Icons.insights, tr('统计')),
    (Icons.person_outline, Icons.person, tr('我的')),
  ];

  @override
  Widget build(BuildContext context) {
    final wide = MediaQuery.sizeOf(context).width >= 840;
    final body = IndexedStack(index: _index, children: _pages);
    if (wide) {
      return Scaffold(
        body: Row(children: [
          NavigationRail(
            selectedIndex: _index,
            onDestinationSelected: _go,
            labelType: NavigationRailLabelType.all,
            leading: Padding(
              padding: const EdgeInsets.symmetric(vertical: 16),
              child: Icon(Icons.checkroom, color: Theme.of(context).colorScheme.primary, size: 32),
            ),
            destinations: [
              for (final d in _dest) NavigationRailDestination(icon: Icon(d.$1), selectedIcon: Icon(d.$2), label: Text(d.$3)),
            ],
          ),
          const VerticalDivider(width: 1),
          Expanded(child: body),
        ]),
      );
    }
    return Scaffold(
      body: body,
      bottomNavigationBar: NavigationBar(
        selectedIndex: _index,
        onDestinationSelected: _go,
        destinations: [for (final d in _dest) NavigationDestination(icon: Icon(d.$1), selectedIcon: Icon(d.$2), label: d.$3)],
      ),
    );
  }
}
