import 'dart:async';

import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../api/api_client.dart';
import '../api/models.dart';
import '../state/app_state.dart';
import '../state/labels.dart';
import '../widgets/clothes_card.dart';
import '../widgets/common.dart';
import 'clothes_detail_screen.dart';
import 'parse_screen.dart';
import 'upload_screen.dart';
import '../theme.dart';
import '../l10n/l10n.dart';

/// 衣橱总览与检索（FR-08）：网格浏览，按类别/颜色/季节/使用频次筛选，关键字搜索。
class WardrobeScreen extends StatefulWidget {
  const WardrobeScreen({super.key});

  @override
  State<WardrobeScreen> createState() => _WardrobeScreenState();
}

class _WardrobeScreenState extends State<WardrobeScreen> {
  final _search = TextEditingController();
  final _scroll = ScrollController();
  String? _category, _color, _season, _frequency;
  bool _pendingOnly = false, _favOnly = false;
  String _sort = 'newest';
  final List<Clothes> _items = [];
  int _total = 0, _page = 1, _seenRevision = -1;
  bool _loading = false;
  String? _error;
  Timer? _debounce, _refreshTimer;

  static const _pageSize = 50;
  static Map<String, String> get _sorts => {'newest': tr('最新入库'), 'oldest': tr('最早入库'), 'most_worn': tr('穿着最多'), 'least_worn': tr('穿着最少'), 'name': tr('名称')};
  static Map<String, String> get _frequencies => {'never': tr('从未穿过'), 'rare': tr('1–3 次'), 'often': tr('4 次以上')};

  @override
  void initState() {
    super.initState();
    _scroll.addListener(() {
      if (_scroll.position.pixels > _scroll.position.maxScrollExtent - 400) _loadMore();
    });
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final rev = context.watch<AppState>().revision;
    if (rev != _seenRevision) {
      _seenRevision = rev;
      _reload();
    }
  }

  @override
  void dispose() {
    _debounce?.cancel();
    _refreshTimer?.cancel();
    _search.dispose();
    _scroll.dispose();
    super.dispose();
  }

  Map<String, dynamic> _query(int page) => {
        'page': page,
        'page_size': _pageSize,
        'sort': _sort,
        'category': _category,
        'color': _color,
        'season': _season,
        'q': _search.text.trim(),
        if (_pendingOnly) 'pending': true,
        if (_favOnly) 'favorite': true,
        if (_frequency == 'never') 'max_wear': 0,
        if (_frequency == 'rare') ...{'min_wear': 1, 'max_wear': 3},
        if (_frequency == 'often') 'min_wear': 4,
      };

  Future<void> _reload() async {
    _page = 1;
    await _fetch(replace: true);
  }

  Future<void> _loadMore() async {
    if (_loading || _items.length >= _total) return;
    _page++;
    await _fetch(replace: false);
  }

  Future<void> _fetch({required bool replace}) async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final res = await context.read<AppState>().api.listClothes(_query(_page));
      if (!mounted) return;
      setState(() {
        if (replace) _items.clear();
        _items.addAll(res.items);
        _total = res.total;
      });
      _scheduleRefreshIfProcessing();
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e.message);
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  /// 有衣物仍在处理时，定时刷新以显示结果。
  void _scheduleRefreshIfProcessing() {
    _refreshTimer?.cancel();
    if (_items.any((i) => i.isProcessing)) {
      _refreshTimer = Timer(const Duration(seconds: 3), () {
        if (mounted) _reload();
      });
    }
  }

  void _onSearch(String _) {
    _debounce?.cancel();
    _debounce = Timer(const Duration(milliseconds: 350), _reload);
  }

  Future<void> _openUpload() async {
    final changed = await Navigator.push<bool>(context, MaterialPageRoute(builder: (_) => const UploadScreen()));
    if (changed == true && mounted) context.read<AppState>().wardrobeChanged();
  }

  Future<void> _openDetail(Clothes c) async {
    await Navigator.push(context, MaterialPageRoute(builder: (_) => ClothesDetailScreen(clothesId: c.id)));
    if (mounted) _reload();
  }

  int get _activeFilters => [_category, _color, _season, _frequency].where((e) => e != null).length + (_pendingOnly ? 1 : 0) + (_favOnly ? 1 : 0);

  @override
  Widget build(BuildContext context) {
    final width = MediaQuery.sizeOf(context).width;
    final cols = (width / 190).floor().clamp(2, 8);
    return Scaffold(
      floatingActionButton: FloatingActionButton.extended(
        onPressed: _openUpload,
        icon: const Icon(Icons.add_a_photo_outlined),
        label: Text(tr('添加衣物')),
      ),
      body: SafeArea(
        bottom: false,
        child: RefreshIndicator(
          onRefresh: _reload,
          child: CustomScrollView(
            controller: _scroll,
            physics: const AlwaysScrollableScrollPhysics(),
            slivers: [
              SliverToBoxAdapter(child: _header()),
              ..._buildBody(cols),
            ],
          ),
        ),
      ),
    );
  }

  Widget _header() => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        DreamHeader(
          kicker: 'DREAMY CLOSET',
          title: tr('我的衣橱'),
          subtitle: _total > 0 ? tr('{n} 件 · 轻盈如蝶', {'n': _total}) : tr('轻盈如蝶'),
        ),
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 10, 16, 0),
          child: Row(children: [
            Expanded(
              child: SearchBar(
                controller: _search,
                hintText: tr('搜索名称、品牌或备注'),
                leading: const Icon(Icons.search),
                constraints: const BoxConstraints(minHeight: 48),
                onChanged: _onSearch,
                trailing: [
                  if (_search.text.isNotEmpty)
                    IconButton(icon: const Icon(Icons.clear), onPressed: () {
                      _search.clear();
                      _reload();
                    }),
                ],
              ),
            ),
            const SizedBox(width: 8),
            PopupMenuButton<String>(
              tooltip: tr('排序'),
              initialValue: _sort,
              onSelected: (v) {
                setState(() => _sort = v);
                _reload();
              },
              itemBuilder: (_) => [for (final e in _sorts.entries) PopupMenuItem(value: e.key, child: Text(e.value))],
              child: const _RoundIcon(Icons.sort),
            ),
            const SizedBox(width: 6),
            Badge(
              isLabelVisible: _activeFilters > 0,
              label: Text('$_activeFilters'),
              child: Tooltip(
                message: tr('筛选'),
                child: InkWell(customBorder: const CircleBorder(), onTap: _openFilters, child: const _RoundIcon(Icons.tune)),
              ),
            ),
          ]),
        ),
        SizedBox(
          height: 60,
          child: ListView(
            scrollDirection: Axis.horizontal,
            padding: const EdgeInsets.fromLTRB(16, 10, 16, 2),
            children: [
              _chip(tr('全部'), _category == null, () => _category = null),
              for (final e in categories.entries) _chip(e.value, _category == e.key, () => _category = _category == e.key ? null : e.key),
            ],
          ),
        ),
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 10, 16, 6),
          child: DreamBanner(
            icon: Icons.center_focus_strong_outlined,
            title: tr('AI 拆分穿搭照'),
            subtitle: tr('让每件衣服飞进衣橱'),
            onTap: _openParse,
          ),
        ),
      ]);

  Future<void> _openParse() async {
    final changed = await Navigator.push<bool>(context, MaterialPageRoute(builder: (_) => const ParseScreen()));
    if (changed == true && mounted) context.read<AppState>().wardrobeChanged();
  }

  Widget _chip(String label, bool selected, VoidCallback onTap) => Padding(
        padding: const EdgeInsets.only(right: 8),
        child: DreamPill(
          label: label,
          selected: selected,
          onTap: () {
            setState(onTap);
            _reload();
          },
        ),
      );

  List<Widget> _buildBody(int cols) {
    if (_error != null && _items.isEmpty) {
      return [SliverFillRemaining(hasScrollBody: false, child: ErrorRetry(message: _error!, onRetry: _reload))];
    }
    if (!_loading && _items.isEmpty) {
      final filtered = _activeFilters > 0 || _search.text.isNotEmpty;
      return [
        SliverFillRemaining(
          hasScrollBody: false,
          child: EmptyHint(
            icon: filtered ? Icons.filter_alt_off : Icons.checkroom,
            text: filtered ? tr('没有符合条件的衣物') : tr('衣橱还是空的\n拍一张衣物照片开始吧'),
            action: filtered
                ? TextButton(onPressed: _clearFilters, child: Text(tr('清除筛选')))
                : FilledButton.icon(onPressed: _openUpload, icon: const Icon(Icons.add_a_photo), label: Text(tr('添加衣物'))),
          ),
        ),
      ];
    }
    return [
      SliverPadding(
        padding: const EdgeInsets.fromLTRB(16, 8, 16, 96),
        sliver: SliverGrid.builder(
          gridDelegate: SliverGridDelegateWithFixedCrossAxisCount(
            crossAxisCount: cols,
            childAspectRatio: 0.76,
            mainAxisSpacing: 14,
            crossAxisSpacing: 14,
          ),
          itemCount: _items.length + (_loading ? 1 : 0),
          itemBuilder: (context, i) {
            if (i >= _items.length) return const Center(child: CircularProgressIndicator());
            final c = _items[i];
            return ClothesCard(item: c, onTap: () => _openDetail(c));
          },
        ),
      ),
    ];
  }

  void _clearFilters() {
    setState(() {
      _category = _color = _season = _frequency = null;
      _pendingOnly = _favOnly = false;
      _search.clear();
    });
    _reload();
  }

  Future<void> _openFilters() async {
    await showModalBottomSheet(
      context: context,
      isScrollControlled: true,
      showDragHandle: true,
      builder: (ctx) => StatefulBuilder(builder: (ctx, setSheet) {
        void set(VoidCallback f) {
          setSheet(f);
          setState(() {});
        }

        Widget section(String title, Widget child) => Padding(
              padding: const EdgeInsets.only(bottom: 16),
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text(title, style: Theme.of(ctx).textTheme.titleSmall),
                const SizedBox(height: 8),
                child,
              ]),
            );
        return SafeArea(
          child: SingleChildScrollView(
            padding: const EdgeInsets.fromLTRB(20, 0, 20, 20),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              section(tr('颜色'), Wrap(spacing: 6, runSpacing: 6, children: [
                for (final e in colors.entries)
                  FilterChip(
                    avatar: CircleAvatar(backgroundColor: e.value.$2, radius: 8),
                    label: Text(e.value.$1),
                    selected: _color == e.key,
                    onSelected: (_) => set(() => _color = _color == e.key ? null : e.key),
                  ),
              ])),
              section(tr('季节'), Wrap(spacing: 6, children: [
                for (final e in seasons.entries.where((e) => e.key != 'all'))
                  FilterChip(label: Text(e.value), selected: _season == e.key,
                      onSelected: (_) => set(() => _season = _season == e.key ? null : e.key)),
              ])),
              section(tr('使用频次'), Wrap(spacing: 6, children: [
                for (final e in _frequencies.entries)
                  FilterChip(label: Text(e.value), selected: _frequency == e.key,
                      onSelected: (_) => set(() => _frequency = _frequency == e.key ? null : e.key)),
              ])),
              SwitchListTile(
                contentPadding: EdgeInsets.zero,
                title: Text(tr('仅看有待确认标签的衣物')),
                value: _pendingOnly,
                onChanged: (v) => set(() => _pendingOnly = v),
              ),
              SwitchListTile(
                contentPadding: EdgeInsets.zero,
                title: Text(tr('仅看收藏')),
                value: _favOnly,
                onChanged: (v) => set(() => _favOnly = v),
              ),
              const SizedBox(height: 8),
              Row(children: [
                TextButton(onPressed: () {
                  Navigator.pop(ctx);
                  _clearFilters();
                }, child: Text(tr('重置'))),
                const Spacer(),
                FilledButton(onPressed: () => Navigator.pop(ctx), child: Text(tr('完成'))),
              ]),
            ]),
          ),
        );
      }),
    );
    _reload();
  }
}

class _RoundIcon extends StatelessWidget {
  const _RoundIcon(this.icon);
  final IconData icon;

  @override
  Widget build(BuildContext context) => Container(
        width: 48,
        height: 48,
        decoration: const BoxDecoration(color: Dream.card, shape: BoxShape.circle, border: Border.fromBorderSide(Dream.border)),
        child: Icon(icon, color: Dream.ink),
      );
}
