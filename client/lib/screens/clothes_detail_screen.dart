import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../api/api_client.dart';
import '../api/models.dart';
import '../state/app_state.dart';
import '../state/labels.dart';
import '../widgets/auth_image.dart';
import '../widgets/common.dart';
import '../widgets/job_progress.dart';
import 'box_select_screen.dart';
import 'outfits_screen.dart';
import '../l10n/l10n.dart';
import '../theme.dart';

/// 衣物详情与维护（FR-09）+ 标签人工校正（FR-07）。
class ClothesDetailScreen extends StatefulWidget {
  const ClothesDetailScreen({super.key, required this.clothesId});
  final int clothesId;

  @override
  State<ClothesDetailScreen> createState() => _ClothesDetailScreenState();
}

class _ClothesDetailScreenState extends State<ClothesDetailScreen> {
  Clothes? _item;
  String? _error;
  String _view = 'best';
  int? _watchJob;

  ApiClient get _api => context.read<AppState>().api;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final c = await _api.getClothes(widget.clothesId);
      if (!mounted) return;
      setState(() {
        _item = c;
        _error = null;
        if (c.isProcessing) _watchJob = c.latestJobId;
      });
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e.message);
    }
  }

  void _changed() => context.read<AppState>().wardrobeChanged();

  @override
  Widget build(BuildContext context) {
    final c = _item;
    if (c == null) {
      return Scaffold(
        appBar: AppBar(),
        body: _error != null ? ErrorRetry(message: _error!, onRetry: _load) : const Center(child: CircularProgressIndicator()),
      );
    }
    final wide = MediaQuery.sizeOf(context).width >= 900;
    final info = _infoPanel(c);
    final viewer = _viewer(c);
    return Scaffold(
      appBar: AppBar(
        title: Text(c.name.isEmpty ? tr('衣物详情') : c.name),
        actions: [
          IconButton(
            tooltip: c.favorite ? tr('取消收藏') : tr('收藏'),
            icon: Icon(c.favorite ? Icons.favorite : Icons.favorite_border, color: c.favorite ? Colors.pinkAccent : null),
            onPressed: () => _patch({'favorite': !c.favorite}),
          ),
          _menu(c),
        ],
      ),
      body: RefreshIndicator(
        onRefresh: _load,
        child: wide
            ? Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Expanded(flex: 5, child: Padding(padding: const EdgeInsets.all(16), child: viewer)),
                Expanded(flex: 4, child: ListView(padding: const EdgeInsets.all(16), children: info)),
              ])
            : ListView(padding: const EdgeInsets.all(16), children: [
                SizedBox(height: MediaQuery.sizeOf(context).width.clamp(240, 520), child: viewer),
                const SizedBox(height: 12),
                ...info,
              ]),
      ),
    );
  }

  // ------------------------------------------------------------ 图片对照
  Widget _viewer(Clothes c) {
    final kinds = <String, String>{
      if (c.isAiGenerated && c.images.containsKey('cutout')) 'cutout': tr('商品图'),
      if (c.isAiGenerated && c.images.containsKey('source')) 'source': tr('原照片'),
      if (c.isAiGenerated && c.images.containsKey('source')) 'compare_src': tr('对照'),
      if (c.images.containsKey('enhanced')) 'enhanced': tr('增强图'),
      if (!c.isAiGenerated && c.images.containsKey('cutout')) 'cutout': tr('去背景'),
      if (!c.isAiGenerated && c.images.containsKey('original')) 'original': tr('原图'),
      if (!c.isAiGenerated && c.images.containsKey('original') && (c.images.containsKey('enhanced') || c.images.containsKey('cutout')))
        'compare': tr('对照'),
    };
    var view = _view;
    if (!kinds.containsKey(view)) view = kinds.keys.isEmpty ? 'none' : kinds.keys.first;
    Widget img(String kind) => ClipRRect(
          borderRadius: BorderRadius.circular(12),
          child: AuthImage(c.images[kind], background: Dream.tile),
        );
    Widget labeled(String kind, String label) => Column(children: [
          Expanded(child: img(kind)),
          const SizedBox(height: 4),
          Text(label, style: const TextStyle(fontSize: 12)),
        ]);
    final body = switch (view) {
      'none' => Center(child: Text(tr('暂无图片'))),
      'compare' => Row(children: [
          Expanded(child: labeled('original', tr('原图'))),
          const SizedBox(width: 8),
          Expanded(child: labeled(c.images.containsKey('enhanced') ? 'enhanced' : 'cutout',
              c.images.containsKey('enhanced') ? tr('增强后') : tr('去背景'))),
        ]),
      'compare_src' => Row(children: [
          Expanded(child: labeled('source', tr('原照片'))),
          const SizedBox(width: 8),
          Expanded(child: labeled('cutout', tr('AI 商品图'))),
        ]),
      _ => img(view),
    };
    return Column(children: [
      if (c.isAiGenerated)
        Padding(
          padding: const EdgeInsets.only(bottom: 8),
          child: Row(children: [
            Icon(Icons.auto_awesome, size: 16, color: Theme.of(context).colorScheme.primary),
            const SizedBox(width: 6),
            Expanded(
              child: Text(tr('AI 根据照片生成的商品图，被遮挡部分为推测，可点"原照片"查看真实样子'),
                  style: TextStyle(fontSize: 12, color: Theme.of(context).colorScheme.outline)),
            ),
          ]),
        ),
      Expanded(child: body),
      if (kinds.length > 1) ...[
        const SizedBox(height: 8),
        SegmentedButton<String>(
          segments: [for (final e in kinds.entries) ButtonSegment(value: e.key, label: Text(e.value))],
          selected: {view},
          onSelectionChanged: (s) => setState(() => _view = s.first),
          showSelectedIcon: false,
        ),
      ],
    ]);
  }

  // ------------------------------------------------------------ 信息面板
  List<Widget> _infoPanel(Clothes c) {
    final cs = Theme.of(context).colorScheme;
    final (qText, qColor, qIcon) = qualityLabel(c.qualityStatus);
    return [
      if (_watchJob != null)
        Card(
          child: Padding(
            padding: const EdgeInsets.all(12),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text(tr('正在处理'), style: TextStyle(fontWeight: FontWeight.w600)),
              const SizedBox(height: 8),
              JobProgress(
                key: ValueKey(_watchJob),
                jobId: _watchJob!,
                onDone: (_) {
                  setState(() => _watchJob = null);
                  _load();
                  _changed();
                },
              ),
            ]),
          ),
        ),
      if (!c.isProcessing)
        Card(
          color: qColor.withValues(alpha: 0.08),
          elevation: 0,
          child: Padding(
            padding: const EdgeInsets.all(12),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Row(children: [
                Icon(qIcon, color: qColor),
                const SizedBox(width: 8),
                Text(qText, style: TextStyle(color: qColor, fontWeight: FontWeight.w600)),
                if (c.qualityMetrics?['total_score'] != null) ...[
                  const Spacer(),
                  Text(tr('质量分 {n}', {'n': ((c.qualityMetrics!['total_score'] as num) * 100).round()}),
                      style: TextStyle(color: cs.outline, fontSize: 12)),
                ],
              ]),
              const SizedBox(height: 6),
              Text(tr('图像：{v}', {'v': enhancementLabel(c.enhancementMode, c.qualityStatus)}), style: const TextStyle(fontSize: 13)),
              Text(tr('分割：{v}', {'v': segmentationLabel(c.segmentationMethod)}), style: const TextStyle(fontSize: 13)),
              if (c.processingNotice != null) ...[
                const Divider(),
                Text(c.processingNotice!, style: const TextStyle(fontSize: 13)),
              ],
              if (c.qualityStatus == 'recapture') ...[
                const SizedBox(height: 8),
                Wrap(spacing: 8, children: [
                  FilledButton.tonalIcon(
                    onPressed: () => _manualBox(c),
                    icon: const Icon(Icons.crop_free),
                    label: Text(tr('手动框选')),
                  ),
                ]),
              ],
            ]),
          ),
        ),
      const SizedBox(height: 8),
      Row(children: [
        Text(tr('标签'), style: Theme.of(context).textTheme.titleMedium),
        const Spacer(),
        if (c.pendingFields.isNotEmpty)
          TextButton(onPressed: () => _patch({'confirm': c.pendingFields}, msg: tr('已确认')), child: Text(tr('全部确认'))),
        TextButton.icon(onPressed: () => _edit(c), icon: const Icon(Icons.edit_outlined, size: 18), label: Text(tr('编辑'))),
      ]),
      _labelTile(c, 'category', categoryName(c.category)),
      _labelTile(c, 'color', colorName(c.color),
          leading: CircleAvatar(radius: 10, backgroundColor: colorSwatch(c.color, c.colorHex))),
      _labelTile(c, 'season', seasonName(c.season)),
      ListTile(dense: true, title: Text(tr('品牌')), trailing: Text(c.brand ?? '—')),
      if (c.note != null && c.note!.isNotEmpty) ListTile(dense: true, title: Text(tr('备注')), subtitle: Text(c.note!)),
      const Divider(),
      ListTile(
        leading: const Icon(Icons.event_available_outlined),
        title: Text(tr('已穿 {n} 次', {'n': c.wearCount})),
        subtitle: Text(c.lastWorn == null ? tr('还没有穿过') : tr('上次：{date}', {'date': _fmt(c.lastWorn!)})),
        trailing: FilledButton.tonal(onPressed: () => _wear(c), child: Text(tr('今天穿了'))),
      ),
      ListTile(
        leading: const Icon(Icons.auto_awesome_outlined),
        title: Text(tr('用它搭配')),
        subtitle: Text(tr('以这件为核心推荐组合')),
        trailing: const Icon(Icons.chevron_right),
        onTap: () => Navigator.push(context,
            MaterialPageRoute(builder: (_) => RecommendScreen(anchor: c))),
      ),
      ListTile(
        dense: true,
        leading: const Icon(Icons.schedule),
        title: Text(tr('入库：{date}', {'date': _fmt(c.createdAt)})),
      ),
    ];
  }

  Widget _labelTile(Clothes c, String field, String value, {Widget? leading}) {
    final pending = c.pendingFields.contains(field);
    final conf = c.confidence[field];
    final cs = Theme.of(context).colorScheme;
    return ListTile(
      dense: true,
      leading: leading,
      title: Text(fieldNames[field]!),
      subtitle: conf == null ? null : Text(conf >= 1 ? tr('用户指定') : tr('置信度 {n}%', {'n': (conf * 100).round()})),
      trailing: Row(mainAxisSize: MainAxisSize.min, children: [
        Text(value, style: const TextStyle(fontWeight: FontWeight.w600)),
        if (pending) ...[
          const SizedBox(width: 6),
          ActionChip(
            avatar: Icon(Icons.help_outline, size: 16, color: cs.tertiary),
            label: Text(tr('待确认')),
            tooltip: tr('置信度较低，点此确认或修改'),
            onPressed: () => _quickFix(c, field),
          ),
        ],
      ]),
      onTap: () => _quickFix(c, field),
    );
  }

  String _fmt(DateTime d) {
    final l = d.toLocal();
    return '${l.year}-${l.month.toString().padLeft(2, '0')}-${l.day.toString().padLeft(2, '0')}';
  }

  // ------------------------------------------------------------ 操作
  Future<void> _patch(Map<String, dynamic> body, {String? msg}) async {
    final r = await guard(context, () => _api.updateClothes(widget.clothesId, body), success: msg);
    if (r != null && mounted) {
      setState(() => _item = r);
      _changed();
    }
  }

  Future<void> _quickFix(Clothes c, String field) async {
    final options = switch (field) {
      'category' => categories,
      'season' => seasons,
      _ => {for (final e in colors.entries) e.key: e.value.$1},
    };
    final current = switch (field) { 'category' => c.category, 'season' => c.season, _ => c.color };
    final picked = await showModalBottomSheet<String>(
      context: context,
      showDragHandle: true,
      builder: (ctx) => SafeArea(
        child: SingleChildScrollView(
          padding: const EdgeInsets.fromLTRB(20, 0, 20, 20),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text(tr('选择{field}', {'field': fieldNames[field]}), style: Theme.of(ctx).textTheme.titleMedium),
            const SizedBox(height: 12),
            Wrap(spacing: 8, runSpacing: 8, children: [
              for (final e in options.entries)
                ChoiceChip(
                  avatar: field == 'color' ? CircleAvatar(backgroundColor: colors[e.key]!.$2, radius: 8) : null,
                  label: Text(e.value),
                  selected: e.key == current,
                  onSelected: (_) => Navigator.pop(ctx, e.key),
                ),
            ]),
            if (c.pendingFields.contains(field)) ...[
              const SizedBox(height: 16),
              FilledButton.tonal(onPressed: () => Navigator.pop(ctx, '__confirm__'), child: Text(tr('识别正确（{v}）', {'v': options[current] ?? ''}))),
            ],
          ]),
        ),
      ),
    );
    if (picked == null) return;
    if (picked == '__confirm__' || picked == current) {
      await _patch({'confirm': [field]}, msg: tr('已确认'));
    } else {
      await _patch({field: picked}, msg: tr('已更新{field}', {'field': fieldNames[field]}));
    }
  }

  Future<void> _edit(Clothes c) async {
    final name = TextEditingController(text: c.name);
    final brand = TextEditingController(text: c.brand ?? '');
    final note = TextEditingController(text: c.note ?? '');
    String? cat = c.category, color = c.color, season = c.season;
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, set) => AlertDialog(
          title: Text(tr('编辑衣物')),
          content: SizedBox(
            width: 420,
            child: SingleChildScrollView(
              child: Column(mainAxisSize: MainAxisSize.min, children: [
                TextField(controller: name, decoration: InputDecoration(labelText: tr('名称'))),
                const SizedBox(height: 8),
                DropdownButtonFormField<String>(
                  initialValue: cat,
                  decoration: InputDecoration(labelText: tr('类别')),
                  items: [for (final e in categories.entries) DropdownMenuItem(value: e.key, child: Text(e.value))],
                  onChanged: (v) => set(() => cat = v),
                ),
                DropdownButtonFormField<String>(
                  initialValue: color,
                  decoration: InputDecoration(labelText: tr('颜色')),
                  items: [
                    for (final e in colors.entries)
                      DropdownMenuItem(
                        value: e.key,
                        child: Row(children: [CircleAvatar(radius: 7, backgroundColor: e.value.$2), const SizedBox(width: 8), Text(e.value.$1)]),
                      ),
                  ],
                  onChanged: (v) => set(() => color = v),
                ),
                DropdownButtonFormField<String>(
                  initialValue: season,
                  decoration: InputDecoration(labelText: tr('季节')),
                  items: [for (final e in seasons.entries) DropdownMenuItem(value: e.key, child: Text(e.value))],
                  onChanged: (v) => set(() => season = v),
                ),
                TextField(controller: brand, decoration: InputDecoration(labelText: tr('品牌'))),
                TextField(controller: note, decoration: InputDecoration(labelText: tr('备注')), maxLines: 3, minLines: 1),
              ]),
            ),
          ),
          actions: [
            TextButton(onPressed: () => Navigator.pop(ctx, false), child: Text(tr('取消'))),
            FilledButton(onPressed: () => Navigator.pop(ctx, true), child: Text(tr('保存'))),
          ],
        ),
      ),
    );
    if (ok != true) return;
    final body = <String, dynamic>{
      if (name.text.trim() != c.name) 'name': name.text.trim(),
      if (cat != c.category) 'category': cat,
      if (color != c.color) 'color': color,
      if (season != c.season) 'season': season,
      if (brand.text.trim() != (c.brand ?? '')) 'brand': brand.text.trim(),
      if (note.text.trim() != (c.note ?? '')) 'note': note.text.trim(),
    };
    if (body.isNotEmpty) await _patch(body, msg: tr('已保存'));
  }

  Future<void> _wear(Clothes c) async {
    final ok = await guard(context, () => _api.logWear(clothesIds: [c.id]).then((_) => true), success: tr('已记录今日穿着'));
    if (ok == true && mounted) {
      _load();
      _changed();
    }
  }

  Future<void> _reprocess({List<String> stages = const ['segmentation'], List<int>? box, String? tier}) async {
    final job = await guard(context, () => _api.reprocess(widget.clothesId, stages: stages, box: box, tier: tier));
    if (job != null && mounted) setState(() => _watchJob = job.id);
  }

  Future<void> _manualBox(Clothes c) async {
    final path = c.images['original'];
    if (path == null) return showMessage(context, tr('原图已删除，无法框选'), error: true);
    final box = await Navigator.push<List<int>>(
        context, MaterialPageRoute(builder: (_) => BoxSelectScreen(imagePath: path)));
    if (box != null) await _reprocess(box: box);
  }

  Widget _menu(Clothes c) => PopupMenuButton<String>(
        onSelected: (v) async {
          switch (v) {
            case 'reseg':
              await _reprocess();
            case 'box':
              await _manualBox(c);
            case 'enh_basic':
              await _reprocess(stages: ['enhancement'], tier: 'basic');
            case 'enh_full':
              await _reprocess(stages: ['enhancement'], tier: 'full');
            case 'del_enhanced':
            case 'del_cutout':
            case 'del_original':
              final kind = v.substring(4);
              final label = {'enhanced': tr('增强图'), 'cutout': tr('去背景图'), 'original': tr('原图')}[kind];
              if (!mounted) return;
              if (await confirm(context, tr('删除{label}', {'label': label}), tr('删除后无法恢复。确定删除这张{label}吗？', {'label': label}), ok: tr('删除'), destructive: true)) {
                if (!mounted) return;
                final r = await guard(context, () => _api.deleteImage(c.id, kind), success: tr('已删除{label}', {'label': label}));
                if (r != null && mounted) setState(() => _item = r);
              }
            case 'delete':
              if (!mounted) return;
              if (await confirm(context, tr('删除衣物'), tr('将同时删除原图、去背景图、增强图及相关穿着记录，且无法恢复。'),
                  ok: tr('删除'), destructive: true)) {
                if (!mounted) return;
                final ok = await guard(context, () => _api.deleteClothes(c.id).then((_) => true), success: tr('已删除'));
                if (ok == true && mounted) {
                  _changed();
                  Navigator.pop(context);
                }
              }
          }
        },
        itemBuilder: (_) {
          final busy = c.isProcessing || _watchJob != null;
          final hasOriginal = c.images.containsKey('original');
          return [
            PopupMenuItem(value: 'reseg', enabled: !busy && hasOriginal, child: ListTile(leading: Icon(Icons.refresh), title: Text(tr('重新自动分割')))),
            PopupMenuItem(value: 'box', enabled: !busy && hasOriginal, child: ListTile(leading: Icon(Icons.crop_free), title: Text(tr('手动框选后分割')))),
            PopupMenuItem(value: 'enh_basic', enabled: !busy && c.images.containsKey('mask'), child: ListTile(leading: Icon(Icons.tune), title: Text(tr('重新增强（基础档）')))),
            PopupMenuItem(value: 'enh_full', enabled: !busy && c.images.containsKey('mask'), child: ListTile(leading: Icon(Icons.auto_fix_high), title: Text(tr('重新增强（完整档）')))),
            const PopupMenuDivider(),
            if (c.images.containsKey('enhanced'))
              PopupMenuItem(value: 'del_enhanced', child: ListTile(leading: Icon(Icons.hide_image_outlined), title: Text(tr('删除增强图')))),
            if (c.images.containsKey('cutout'))
              PopupMenuItem(value: 'del_cutout', child: ListTile(leading: Icon(Icons.hide_image_outlined), title: Text(tr('删除去背景图')))),
            if (hasOriginal)
              PopupMenuItem(value: 'del_original', child: ListTile(leading: Icon(Icons.hide_image_outlined), title: Text(tr('删除原图')))),
            PopupMenuItem(value: 'delete', child: ListTile(leading: Icon(Icons.delete_outline, color: Colors.red), title: Text(tr('删除衣物'), style: TextStyle(color: Colors.red)))),
          ];
        },
      );
}
