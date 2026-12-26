import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../api/api_client.dart';
import '../api/models.dart';
import '../state/app_state.dart';
import '../state/labels.dart';
import '../widgets/auth_image.dart';
import '../widgets/clothes_card.dart';
import '../widgets/common.dart';
import 'clothes_detail_screen.dart';
import '../l10n/l10n.dart';

/// 穿搭组合与推荐（FR-10 / FR-11）。
class OutfitsScreen extends StatelessWidget {
  const OutfitsScreen({super.key});

  @override
  Widget build(BuildContext context) {
    return DefaultTabController(
      length: 2,
      child: Scaffold(
        appBar: AppBar(
          title: Text(tr('搭配')),
          bottom: TabBar(tabs: [Tab(text: tr('我的搭配')), Tab(text: tr('智能推荐'))]),
        ),
        body: const TabBarView(children: [_OutfitList(), RecommendView()]),
        floatingActionButton: Builder(
          builder: (context) => FloatingActionButton.extended(
            onPressed: () async {
              final ok = await Navigator.push<bool>(context, MaterialPageRoute(builder: (_) => const OutfitBuilderScreen()));
              if (ok == true && context.mounted) context.read<AppState>().wardrobeChanged();
            },
            icon: const Icon(Icons.add),
            label: Text(tr('自由组合')),
          ),
        ),
      ),
    );
  }
}

// ------------------------------------------------------------------ 我的搭配
class _OutfitList extends StatefulWidget {
  const _OutfitList();

  @override
  State<_OutfitList> createState() => _OutfitListState();
}

class _OutfitListState extends State<_OutfitList> {
  Future<List<Outfit>>? _future;
  int _rev = -1;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final rev = context.watch<AppState>().revision;
    if (rev != _rev) {
      _rev = rev;
      _future = context.read<AppState>().api.listOutfits();
    }
  }

  Future<void> _reload() async {
    setState(() => _future = context.read<AppState>().api.listOutfits());
    await _future;
  }

  @override
  Widget build(BuildContext context) {
    return FutureBuilder<List<Outfit>>(
      future: _future,
      builder: (context, snap) {
        if (snap.hasError) return ErrorRetry(message: '${snap.error}', onRetry: _reload);
        if (!snap.hasData) return const Center(child: CircularProgressIndicator());
        final list = snap.data!;
        if (list.isEmpty) {
          return EmptyHint(icon: Icons.style_outlined, text: tr('还没有保存的搭配\n可以自由组合，或在"智能推荐"中保存'));
        }
        return RefreshIndicator(
          onRefresh: _reload,
          child: ListView.builder(
            padding: const EdgeInsets.fromLTRB(12, 12, 12, 96),
            itemCount: list.length,
            itemBuilder: (context, i) => _OutfitCard(outfit: list[i], onChanged: _reload),
          ),
        );
      },
    );
  }
}

class _OutfitCard extends StatelessWidget {
  const _OutfitCard({required this.outfit, required this.onChanged});
  final Outfit outfit;
  final VoidCallback onChanged;

  @override
  Widget build(BuildContext context) {
    final api = context.read<AppState>().api;
    final cs = Theme.of(context).colorScheme;
    return Card(
      margin: const EdgeInsets.only(bottom: 12),
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Row(children: [
            Expanded(child: Text(outfit.name, style: Theme.of(context).textTheme.titleMedium)),
            if (outfit.source == 'recommended') Chip(label: Text(tr('推荐')), visualDensity: VisualDensity.compact, backgroundColor: cs.tertiaryContainer),
            if (outfit.season != null) ...[const SizedBox(width: 4), Chip(label: Text(seasonName(outfit.season)), visualDensity: VisualDensity.compact)],
          ]),
          if (outfit.description != null && outfit.description!.isNotEmpty)
            Padding(padding: const EdgeInsets.only(top: 4), child: Text(outfit.description!, style: TextStyle(color: cs.outline))),
          const SizedBox(height: 8),
          _ItemStrip(items: outfit.items),
          Row(mainAxisAlignment: MainAxisAlignment.end, children: [
            TextButton.icon(
              icon: const Icon(Icons.delete_outline, size: 18),
              label: Text(tr('删除')),
              onPressed: () async {
                if (await confirm(context, tr('删除搭配'), tr('确定删除"{name}"？衣物本身不会被删除。', {'name': outfit.name}), ok: tr('删除'), destructive: true)) {
                  if (!context.mounted) return;
                  await guard(context, () => api.deleteOutfit(outfit.id), success: tr('已删除'));
                  onChanged();
                }
              },
            ),
            FilledButton.tonalIcon(
              icon: const Icon(Icons.check, size: 18),
              label: Text(tr('今天穿这套')),
              onPressed: () async {
                await guard(context, () => api.logWear(outfitId: outfit.id, occasion: outfit.occasion), success: tr('已记录整套穿着'));
                if (context.mounted) context.read<AppState>().wardrobeChanged();
              },
            ),
          ]),
        ]),
      ),
    );
  }
}

class _ItemStrip extends StatelessWidget {
  const _ItemStrip({required this.items});
  final List<Clothes> items;

  @override
  Widget build(BuildContext context) => SizedBox(
        height: 112,
        child: ListView.separated(
          scrollDirection: Axis.horizontal,
          itemCount: items.length,
          separatorBuilder: (_, _) => const SizedBox(width: 8),
          itemBuilder: (context, i) {
            final c = items[i];
            return InkWell(
              borderRadius: BorderRadius.circular(10),
              onTap: () => Navigator.push(context, MaterialPageRoute(builder: (_) => ClothesDetailScreen(clothesId: c.id))),
              child: SizedBox(
                width: 88,
                child: Column(children: [
                  Expanded(
                    child: ClipRRect(
                      borderRadius: BorderRadius.circular(10),
                      child: AuthImage(c.displayImage, fit: BoxFit.cover, background: const Color(0xFFF6F5F2)),
                    ),
                  ),
                  const SizedBox(height: 2),
                  Text(categoryName(c.category), style: const TextStyle(fontSize: 11)),
                ]),
              ),
            );
          },
        ),
      );
}

// ------------------------------------------------------------------ 智能推荐
class RecommendScreen extends StatelessWidget {
  const RecommendScreen({super.key, this.anchor});
  final Clothes? anchor;

  @override
  Widget build(BuildContext context) => Scaffold(
        appBar: AppBar(title: Text(anchor == null ? tr('智能推荐') : tr('用「{name}」搭配', {'name': anchor!.name}))),
        body: RecommendView(anchor: anchor),
      );
}

class RecommendView extends StatefulWidget {
  const RecommendView({super.key, this.anchor});
  final Clothes? anchor;

  @override
  State<RecommendView> createState() => _RecommendViewState();
}

class _RecommendViewState extends State<RecommendView> with AutomaticKeepAliveClientMixin {
  String? _season;
  List<Recommendation>? _recs;
  bool _loading = false;
  String? _error;

  @override
  bool get wantKeepAlive => true;

  @override
  void initState() {
    super.initState();
    if (widget.anchor != null) {
      _season = widget.anchor!.season == 'all' ? null : widget.anchor!.season;
      WidgetsBinding.instance.addPostFrameCallback((_) => _run());
    }
  }

  Future<void> _run() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final r = await context.read<AppState>().api.recommend(season: _season, anchorId: widget.anchor?.id, count: 4);
      setState(() => _recs = r);
    } on ApiException catch (e) {
      setState(() => _error = e.message);
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _save(Recommendation r) async {
    final name = TextEditingController(text: tr('{season}季推荐搭配', {'season': seasonName(r.season)}));
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(tr('保存搭配')),
        content: TextField(controller: name, decoration: InputDecoration(labelText: tr('名称')), autofocus: true),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: Text(tr('取消'))),
          FilledButton(onPressed: () => Navigator.pop(ctx, true), child: Text(tr('保存'))),
        ],
      ),
    );
    if (ok != true || !mounted) return;
    final api = context.read<AppState>().api;
    final saved = await guard(
      context,
      () => api.createOutfit({
        'name': name.text.trim().isEmpty ? tr('推荐搭配') : name.text.trim(),
        'description': r.reasons.join('；'),
        'clothes_ids': [for (final c in r.items) c.id],
        'season': r.season,
        'source': 'recommended',
      }),
      success: tr('已保存到"我的搭配"'),
    );
    if (saved != null && mounted) context.read<AppState>().wardrobeChanged();
  }

  @override
  Widget build(BuildContext context) {
    super.build(context);
    final cs = Theme.of(context).colorScheme;
    return ListView(padding: const EdgeInsets.all(16), children: [
      Text(tr('按季节一致、色彩协调、使用频次均衡三条规则推荐，并给出理由。'), style: TextStyle(color: cs.outline)),
      const SizedBox(height: 12),
      Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
        ChoiceChip(label: Text(tr('当季')), selected: _season == null, onSelected: (_) => setState(() => _season = null)),
        for (final e in seasons.entries.where((e) => e.key != 'all'))
          ChoiceChip(label: Text(e.value), selected: _season == e.key, onSelected: (_) => setState(() => _season = e.key)),
        FilledButton.icon(
          onPressed: _loading ? null : _run,
          icon: _loading
              ? const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2))
              : const Icon(Icons.auto_awesome),
          label: Text(_recs == null ? tr('获取推荐') : tr('换一批')),
        ),
      ]),
      const SizedBox(height: 16),
      if (_error != null) Text(_error!, style: TextStyle(color: cs.error)),
      if (_recs != null && _recs!.isEmpty)
        EmptyHint(icon: Icons.search_off, text: tr('当前衣橱里凑不出符合条件的组合\n至少需要一件上衣+一件下装，或一条连衣裙')),
      for (final r in _recs ?? <Recommendation>[])
        Card(
          margin: const EdgeInsets.only(bottom: 12),
          child: Padding(
            padding: const EdgeInsets.all(12),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Row(children: [
                Text(tr('{season}季组合', {'season': seasonName(r.season)}), style: Theme.of(context).textTheme.titleMedium),
                const Spacer(),
                Text(tr('匹配度 {n}', {'n': (r.score * 100).round()}), style: TextStyle(color: cs.primary, fontWeight: FontWeight.w600)),
              ]),
              const SizedBox(height: 8),
              _ItemStrip(items: r.items),
              const SizedBox(height: 8),
              for (final reason in r.reasons)
                Padding(
                  padding: const EdgeInsets.symmetric(vertical: 2),
                  child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                    Icon(Icons.lightbulb_outline, size: 16, color: cs.tertiary),
                    const SizedBox(width: 6),
                    Expanded(child: Text(reason, style: const TextStyle(fontSize: 13))),
                  ]),
                ),
              Align(
                alignment: Alignment.centerRight,
                child: TextButton.icon(onPressed: () => _save(r), icon: const Icon(Icons.bookmark_add_outlined), label: Text(tr('保存'))),
              ),
            ]),
          ),
        ),
    ]);
  }
}

// ------------------------------------------------------------------ 自由组合
class OutfitBuilderScreen extends StatefulWidget {
  const OutfitBuilderScreen({super.key});

  @override
  State<OutfitBuilderScreen> createState() => _OutfitBuilderScreenState();
}

class _OutfitBuilderScreenState extends State<OutfitBuilderScreen> {
  List<Clothes>? _all;
  final Set<int> _selected = {};
  String? _category;
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final api = context.read<AppState>().api;
      final items = <Clothes>[];
      for (var page = 1;; page++) {
        final r = await api.listClothes({'page': page, 'page_size': 100, 'sort': 'name'});
        items.addAll(r.items);
        if (items.length >= r.total || r.items.isEmpty) break;
      }
      setState(() => _all = items);
    } on ApiException catch (e) {
      setState(() => _error = e.message);
    }
  }

  Future<void> _save() async {
    final name = TextEditingController();
    final desc = TextEditingController();
    String? season;
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, set) => AlertDialog(
          title: Text(tr('保存搭配')),
          content: Column(mainAxisSize: MainAxisSize.min, children: [
            TextField(controller: name, decoration: InputDecoration(labelText: tr('名称')), autofocus: true),
            TextField(controller: desc, decoration: InputDecoration(labelText: tr('描述（可选）'))),
            DropdownButtonFormField<String?>(
              initialValue: season,
              decoration: InputDecoration(labelText: tr('季节（可选）')),
              items: [
                DropdownMenuItem(value: null, child: Text(tr('不指定'))),
                for (final e in seasons.entries) DropdownMenuItem(value: e.key, child: Text(e.value)),
              ],
              onChanged: (v) => set(() => season = v),
            ),
          ]),
          actions: [
            TextButton(onPressed: () => Navigator.pop(ctx, false), child: Text(tr('取消'))),
            FilledButton(onPressed: () => Navigator.pop(ctx, true), child: Text(tr('保存'))),
          ],
        ),
      ),
    );
    if (ok != true || !mounted) return;
    final api = context.read<AppState>().api;
    final r = await guard(
      context,
      () => api.createOutfit({
        'name': name.text.trim().isEmpty ? tr('我的搭配') : name.text.trim(),
        if (desc.text.trim().isNotEmpty) 'description': desc.text.trim(),
        'clothes_ids': _selected.toList(),
        'season': ?season,
      }),
      success: tr('搭配已保存'),
    );
    if (r != null && mounted) Navigator.pop(context, true);
  }

  @override
  Widget build(BuildContext context) {
    final all = _all;
    final shown = all?.where((c) => _category == null || c.category == _category).toList();
    final cols = (MediaQuery.sizeOf(context).width / 150).floor().clamp(3, 8);
    return Scaffold(
      appBar: AppBar(
        title: Text(tr('自由组合（已选 {n}）', {'n': _selected.length})),
        actions: [
          FilledButton(onPressed: _selected.isEmpty ? null : _save, child: Text(tr('保存'))),
          const SizedBox(width: 12),
        ],
      ),
      body: _error != null
          ? ErrorRetry(message: _error!, onRetry: _load)
          : all == null
              ? const Center(child: CircularProgressIndicator())
              : Column(children: [
                  if (_selected.isNotEmpty)
                    Padding(
                      padding: const EdgeInsets.fromLTRB(12, 8, 12, 0),
                      child: _ItemStrip(items: all.where((c) => _selected.contains(c.id)).toList()),
                    ),
                  SizedBox(
                    height: 48,
                    child: ListView(
                      scrollDirection: Axis.horizontal,
                      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
                      children: [
                        Padding(padding: const EdgeInsets.only(right: 6), child: ChoiceChip(label: Text(tr('全部')), selected: _category == null, onSelected: (_) => setState(() => _category = null))),
                        for (final e in categories.entries)
                          Padding(
                            padding: const EdgeInsets.only(right: 6),
                            child: ChoiceChip(label: Text(e.value), selected: _category == e.key, onSelected: (_) => setState(() => _category = e.key)),
                          ),
                      ],
                    ),
                  ),
                  Expanded(
                    child: shown!.isEmpty
                        ? EmptyHint(icon: Icons.checkroom, text: tr('这个分类下还没有衣物'))
                        : GridView.builder(
                            padding: const EdgeInsets.all(12),
                            gridDelegate: SliverGridDelegateWithFixedCrossAxisCount(
                                crossAxisCount: cols, childAspectRatio: 0.78, mainAxisSpacing: 8, crossAxisSpacing: 8),
                            itemCount: shown.length,
                            itemBuilder: (context, i) {
                              final c = shown[i];
                              return ClothesCard(
                                item: c,
                                selected: _selected.contains(c.id),
                                onTap: () => setState(() => _selected.contains(c.id) ? _selected.remove(c.id) : _selected.add(c.id)),
                              );
                            },
                          ),
                  ),
                ]),
    );
  }
}
