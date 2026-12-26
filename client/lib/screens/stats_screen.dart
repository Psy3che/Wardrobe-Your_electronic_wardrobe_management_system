import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../api/api_client.dart';
import '../api/models.dart';
import '../state/app_state.dart';
import '../state/labels.dart';
import '../widgets/auth_image.dart';
import '../widgets/common.dart';
import 'clothes_detail_screen.dart';
import '../l10n/l10n.dart';
import '../theme.dart';

/// 使用记录与统计（FR-12）+ 闲置提醒（FR-13）。
class StatsScreen extends StatefulWidget {
  const StatsScreen({super.key});

  @override
  State<StatsScreen> createState() => _StatsScreenState();
}

class _StatsScreenState extends State<StatsScreen> {
  Map<String, dynamic>? _data;
  String? _error;
  int _rev = -1;
  int _idleDays = 60;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final rev = context.watch<AppState>().revision;
    if (rev != _rev) {
      _rev = rev;
      _load();
    }
  }

  Future<void> _load() async {
    try {
      final d = await context.read<AppState>().api.stats(idleDays: _idleDays);
      if (mounted) {
        setState(() {
          _data = d;
          _error = null;
        });
      }
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e.message);
    }
  }

  @override
  Widget build(BuildContext context) {
    final d = _data;
    return Scaffold(
      appBar: AppBar(title: Text(tr('统计'))),
      body: d == null
          ? (_error != null ? ErrorRetry(message: _error!, onRetry: _load) : const Center(child: CircularProgressIndicator()))
          : RefreshIndicator(
              onRefresh: _load,
              child: LayoutBuilder(builder: (context, c) {
                final wide = c.maxWidth > 900;
                final sections = _sections(d);
                return ListView(
                  padding: const EdgeInsets.all(16),
                  children: [
                    _summary(d),
                    const SizedBox(height: 12),
                    if (wide)
                      Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                        Expanded(child: Column(children: sections.sublist(0, (sections.length / 2).ceil()))),
                        const SizedBox(width: 12),
                        Expanded(child: Column(children: sections.sublist((sections.length / 2).ceil()))),
                      ])
                    else
                      ...sections,
                  ],
                );
              }),
            ),
    );
  }

  Widget _summary(Map<String, dynamic> d) {
    Widget tile(String label, Object value, IconData icon) => Expanded(
          child: Card(
            elevation: 0,
            color: Theme.of(context).colorScheme.surfaceContainerHigh,
            child: Padding(
              padding: const EdgeInsets.symmetric(vertical: 14, horizontal: 12),
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Icon(icon, size: 20, color: Theme.of(context).colorScheme.primary),
                const SizedBox(height: 6),
                Text('$value', style: Theme.of(context).textTheme.headlineSmall),
                Text(label, style: TextStyle(fontSize: 12, color: Theme.of(context).colorScheme.outline)),
              ]),
            ),
          ),
        );
    return Row(children: [
      tile(tr('件衣物'), d['total_items'], Icons.checkroom),
      tile(tr('套搭配'), d['total_outfits'], Icons.style),
      tile(tr('近 30 天穿着'), d['wear_logs_last_30_days'], Icons.event_available),
    ]);
  }

  List<Widget> _sections(Map<String, dynamic> d) {
    final rec = d['recognition'] as Map<String, dynamic>;
    return [
      _card(tr('使用频次排行'), _rankList(d['most_worn'] as List, (e) => tr('{n} 次', {'n': e['wear_count']})),
          empty: (d['most_worn'] as List).isEmpty ? tr('还没有穿着记录，在衣物详情或搭配中打卡吧') : null),
      _card(tr('分类分布'), _bars(Map<String, dynamic>.from(d['by_category'] as Map), categoryName)),
      _card(tr('季节分布'), _bars(Map<String, dynamic>.from(d['by_season'] as Map), seasonName)),
      _card(tr('上传数量（按月）'), _bars(Map<String, dynamic>.from(d['uploads_by_month'] as Map), (k) => k ?? '')),
      _card(
        tr('闲置提醒'),
        Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Row(children: [
            Text(tr('未穿超过')),
            const SizedBox(width: 8),
            DropdownButton<int>(
              value: _idleDays,
              items: [for (final n in [30, 60, 90, 180]) DropdownMenuItem(value: n, child: Text(tr('{n} 天', {'n': n})))],
              onChanged: (v) {
                setState(() => _idleDays = v!);
                _load();
              },
            ),
          ]),
          if ((d['idle_items'] as List).isEmpty)
            Text(tr('没有长期闲置的衣物'), style: TextStyle(color: Theme.of(context).colorScheme.outline))
          else
            _rankList(d['idle_items'] as List, (e) => tr('{n} 天未穿', {'n': e['idle_days']})),
        ]),
      ),
      _card(tr('最少穿着'), _rankList(d['least_worn'] as List, (e) => tr('{n} 次', {'n': e['wear_count']}))),
      _card(
        tr('自动标注质量'),
        Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(tr('已识别 {a} 件；待确认 {b} 件；人工校正 {c} 件（校正率 {r}%）', {
            'a': rec['recognized_items'],
            'b': rec['pending_items'],
            'c': rec['corrected_items'],
            'r': ((rec['correction_rate'] as num) * 100).toStringAsFixed(1),
          })),
          const SizedBox(height: 8),
          _bars(Map<String, dynamic>.from(d['by_quality'] as Map), (k) => qualityLabel(k ?? '').$1),
        ]),
      ),
    ];
  }

  Widget _card(String title, Widget child, {String? empty}) => Card(
        margin: const EdgeInsets.only(bottom: 12),
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text(title, style: Theme.of(context).textTheme.titleMedium),
            const SizedBox(height: 12),
            if (empty != null) Text(empty, style: TextStyle(color: Theme.of(context).colorScheme.outline)) else child,
          ]),
        ),
      );

  Widget _bars(Map<String, dynamic> data, String Function(String?) label) {
    if (data.isEmpty) return Text(tr('暂无数据'), style: TextStyle(color: Theme.of(context).colorScheme.outline));
    final maxV = data.values.fold<num>(1, (a, b) => (b as num) > a ? b : a);
    final cs = Theme.of(context).colorScheme;
    return Column(children: [
      for (final e in data.entries)
        Padding(
          padding: const EdgeInsets.symmetric(vertical: 3),
          child: Row(children: [
            SizedBox(width: 72, child: Text(label(e.key), style: const TextStyle(fontSize: 13))),
            Expanded(
              child: LayoutBuilder(
                builder: (_, c) => Align(
                  alignment: Alignment.centerLeft,
                  child: Container(
                    height: 16,
                    width: c.maxWidth * ((e.value as num) / maxV),
                    decoration: BoxDecoration(color: cs.primary.withValues(alpha: 0.75), borderRadius: BorderRadius.circular(4)),
                  ),
                ),
              ),
            ),
            SizedBox(width: 32, child: Text('${e.value}', textAlign: TextAlign.right, style: const TextStyle(fontSize: 13))),
          ]),
        ),
    ]);
  }

  Widget _rankList(List entries, String Function(Map) trailing) {
    if (entries.isEmpty) return const SizedBox.shrink();
    return Column(children: [
      for (final (i, e) in entries.indexed)
        ListTile(
          contentPadding: EdgeInsets.zero,
          dense: true,
          leading: SizedBox(
            width: 64,
            child: Row(children: [
              SizedBox(width: 18, child: Text('${i + 1}', style: const TextStyle(fontWeight: FontWeight.w600))),
              Expanded(
                child: ClipRRect(
                  borderRadius: BorderRadius.circular(6),
                  child: AspectRatio(
                    aspectRatio: 1,
                    child: AuthImage(Clothes.fromJson(e['item'] as Map<String, dynamic>).displayImage,
                        fit: BoxFit.cover, background: Dream.tile),
                  ),
                ),
              ),
            ]),
          ),
          title: Text((e['item'] as Map)['name'] as String? ?? '', maxLines: 1, overflow: TextOverflow.ellipsis),
          subtitle: Text(categoryName((e['item'] as Map)['category'] as String?)),
          trailing: Text(trailing(e as Map)),
          onTap: () => Navigator.push(context,
              MaterialPageRoute(builder: (_) => ClothesDetailScreen(clothesId: (e['item'] as Map)['id'] as int))),
        ),
    ]);
  }
}
