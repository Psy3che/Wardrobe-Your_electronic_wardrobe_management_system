import 'dart:math' as math;
import 'dart:typed_data';
import 'dart:ui' as ui;

import 'package:flutter/rendering.dart' show RenderRepaintBoundary;
import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../api/api_client.dart';
import '../api/models.dart';
import '../l10n/l10n.dart';
import '../platform/image_source.dart';
import '../state/app_state.dart';
import '../state/labels.dart';
import '../theme.dart';
import '../widgets/auth_image.dart';
import '../widgets/common.dart';

/// 搭配画布：从衣橱挑单品放到画布上，拖动、双指缩放旋转、调整层级，
/// 加贴纸、换背景、对照参考图，保存为一套搭配并生成封面图。
class OutfitCanvasScreen extends StatefulWidget {
  const OutfitCanvasScreen({super.key, this.outfit});

  /// 传入时编辑已有搭配（恢复其画布布局）。
  final Outfit? outfit;

  @override
  State<OutfitCanvasScreen> createState() => _OutfitCanvasScreenState();
}

/// 画布上的一个元素。位置按画布宽高的比例保存，换屏幕尺寸后布局不变。
class _Element {
  _Element.clothes(Clothes c)
      : kind = 'clothes',
        clothes = c,
        clothesId = c.id,
        sticker = null,
        text = null;
  _Element.sticker(this.sticker, {this.text})
      : kind = 'sticker',
        clothes = null,
        clothesId = null,
        scale = 0.18;

  final String kind;
  final Clothes? clothes;
  final int? clothesId;
  final String? sticker;
  final String? text;
  double x = 0.5, y = 0.5, scale = 0.42, rotation = 0;
  bool flipped = false;
  final key = UniqueKey();

  Map<String, dynamic> toJson() => {
        'kind': kind,
        if (clothesId != null) 'clothes_id': clothesId,
        if (sticker != null) 'sticker': sticker,
        if (text != null) 'text': text,
        'x': x,
        'y': y,
        'scale': scale,
        'rotation': rotation,
        if (flipped) 'flipped': true,
      };

  static _Element? fromJson(Map<String, dynamic> j, Map<int, Clothes> byId) {
    final _Element e;
    if (j['kind'] == 'clothes') {
      final c = byId[j['clothes_id']];
      if (c == null) return null; // 衣物已删除
      e = _Element.clothes(c);
    } else {
      e = _Element.sticker(j['sticker'] as String? ?? 'sparkle', text: j['text'] as String?);
    }
    e
      ..x = (j['x'] as num?)?.toDouble() ?? 0.5
      ..y = (j['y'] as num?)?.toDouble() ?? 0.5
      ..scale = (j['scale'] as num?)?.toDouble() ?? e.scale
      ..rotation = (j['rotation'] as num?)?.toDouble() ?? 0
      ..flipped = j['flipped'] == true;
    return e;
  }
}

/// 画布的类别入口（与设计参考一致：上衣、裤子、半身裙、连体装、鞋、包，另加外套、配饰）。
List<(String, IconData, String)> get _tabs => [
      ('top', Icons.checkroom, tr('上衣')),
      ('outerwear', Icons.dry_cleaning_outlined, tr('外套')),
      ('pants', Icons.straighten, tr('裤子')),
      ('skirt', Icons.change_history, tr('半身裙')),
      ('dress', Icons.woman_outlined, tr('连体装')),
      ('shoes', Icons.ice_skating_outlined, tr('鞋')),
      ('bag', Icons.shopping_bag_outlined, tr('包')),
      ('accessory', Icons.diamond_outlined, tr('配饰')),
    ];

const _backgrounds = <String>[
  '#FFFFFF', '#EAE4FF', '#F4F0FF', '#FFE5F1', '#DCEBFF', '#D8F8EE', '#FFF4D6', '#F2ECDF', '#2A1650',
];
const _patterns = <String>['plain', 'dots', 'grid', 'stripes'];
const _stickers = <String>['butterfly', 'sparkle', 'heart', 'star', 'cloud', 'flower'];

Color _hex(String h) => Color(0xFF000000 | int.parse(h.substring(1), radix: 16));

class _OutfitCanvasScreenState extends State<OutfitCanvasScreen> {
  final _boundary = GlobalKey();
  final List<_Element> _elements = [];
  _Element? _selected;
  String _bg = '#FFFFFF';
  String _pattern = 'plain';
  List<Clothes>? _all;
  String? _error;
  bool _saving = false;
  Uint8List? _reference;
  bool _showReference = true;
  double _referenceOpacity = 1;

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
        final r = await api.listClothes({'page': page, 'page_size': 100, 'sort': 'most_worn'});
        items.addAll(r.items);
        if (items.length >= r.total || r.items.isEmpty) break;
      }
      if (!mounted) return;
      setState(() {
        _all = items;
        _restore(items);
      });
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e.message);
    }
  }

  void _restore(List<Clothes> items) {
    final o = widget.outfit;
    if (o == null || _elements.isNotEmpty) return;
    final byId = {for (final c in [...items, ...o.items]) c.id: c};
    final canvas = o.canvas;
    if (canvas != null) {
      _bg = canvas['background'] as String? ?? _bg;
      _pattern = canvas['pattern'] as String? ?? _pattern;
      for (final j in (canvas['elements'] as List? ?? const [])) {
        final e = _Element.fromJson(Map<String, dynamic>.from(j as Map), byId);
        if (e != null) _elements.add(e);
      }
    }
    // 没有画布记录的旧搭配：把单品自动排开
    if (_elements.isEmpty) {
      for (final c in o.items) {
        _place(_Element.clothes(c));
      }
    }
  }

  /// 新元素按类别放到大致合理的位置（上衣在上、鞋在下），并稍作错开。
  void _place(_Element e) {
    final cat = e.clothes?.category;
    final (x, y) = switch (cat) {
      'top' || 'outerwear' => (0.42, 0.28),
      'pants' || 'skirt' => (0.42, 0.62),
      'dress' => (0.42, 0.45),
      'shoes' => (0.72, 0.84),
      'bag' => (0.76, 0.48),
      'accessory' => (0.78, 0.18),
      _ => (0.5, 0.5),
    };
    final n = _elements.length % 5;
    e
      ..x = (x + n * 0.03).clamp(0.1, 0.9)
      ..y = (y + n * 0.02).clamp(0.1, 0.9);
    if (cat == 'shoes' || cat == 'accessory' || cat == 'bag') e.scale = 0.3;
    _elements.add(e);
    _selected = e;
  }

  int get _clothesCount => _elements.where((e) => e.kind == 'clothes').length;

  // ---------------------------------------------------------------- 选单品

  Future<void> _pickClothes(String category, String label) async {
    final all = _all;
    if (all == null) return;
    final list = all.where((c) => c.category == category).toList();
    final chosen = await showModalBottomSheet<Clothes>(
      context: context,
      showDragHandle: true,
      isScrollControlled: true,
      builder: (ctx) => SafeArea(
        child: SizedBox(
          height: MediaQuery.sizeOf(ctx).height * 0.6,
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(20, 0, 20, 8),
              child: Text(tr('选择{c}（{n} 件）', {'c': label, 'n': list.length}), style: Dream.display(18)),
            ),
            Expanded(
              child: list.isEmpty
                  ? EmptyHint(icon: Icons.checkroom, text: tr('这个分类下还没有衣物'))
                  : GridView.builder(
                      padding: const EdgeInsets.fromLTRB(16, 4, 16, 16),
                      gridDelegate: const SliverGridDelegateWithMaxCrossAxisExtent(
                          maxCrossAxisExtent: 120, mainAxisSpacing: 10, crossAxisSpacing: 10),
                      itemCount: list.length,
                      itemBuilder: (_, i) {
                        final c = list[i];
                        final used = _elements.any((e) => e.clothesId == c.id);
                        return Tooltip(
                          message: c.name.isEmpty ? categoryName(c.category) : c.name,
                          child: Material(
                            color: Dream.tile,
                            shape: RoundedRectangleBorder(
                              borderRadius: BorderRadius.circular(18),
                              side: BorderSide(color: used ? Dream.violet : Dream.ink, width: used ? 3 : 1.5),
                            ),
                            clipBehavior: Clip.antiAlias,
                            child: InkWell(
                              onTap: () => Navigator.pop(ctx, c),
                              child: Stack(fit: StackFit.expand, children: [
                                Padding(padding: const EdgeInsets.all(6), child: AuthImage(_imageOf(c), background: Colors.transparent)),
                                if (used)
                                  const Positioned(right: 4, top: 4, child: Icon(Icons.check_circle, color: Dream.violet, size: 20)),
                              ]),
                            ),
                          ),
                        );
                      },
                    ),
            ),
          ]),
        ),
      ),
    );
    if (chosen == null || !mounted) return;
    final existing = _elements.where((e) => e.clothesId == chosen.id).firstOrNull;
    setState(() {
      if (existing != null) {
        _bringToFront(existing);
      } else if (_clothesCount >= 12) {
        showMessage(context, tr('一套搭配最多 12 件单品'), error: true);
      } else {
        _place(_Element.clothes(chosen));
      }
    });
  }

  /// 画布优先用透明底抠图，没有时用主图。
  String? _imageOf(Clothes c) => c.images['cutout'] ?? c.displayImage;

  void _bringToFront(_Element e) {
    _elements
      ..remove(e)
      ..add(e);
    _selected = e;
  }

  // ---------------------------------------------------------------- 贴纸、背景、参考

  Future<void> _openStickers() async {
    final text = TextEditingController();
    final chosen = await showModalBottomSheet<(String, String?)>(
      context: context,
      showDragHandle: true,
      isScrollControlled: true,
      builder: (ctx) => Padding(
        padding: EdgeInsets.only(bottom: MediaQuery.viewInsetsOf(ctx).bottom),
        child: SafeArea(
          child: Padding(
            padding: const EdgeInsets.fromLTRB(20, 0, 20, 20),
            child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text(tr('贴纸'), style: Dream.display(18)),
              const SizedBox(height: 12),
              Wrap(spacing: 12, runSpacing: 12, children: [
                for (final s in _stickers)
                  Semantics(
                    button: true,
                    label: s,
                    child: InkWell(
                      borderRadius: BorderRadius.circular(18),
                      onTap: () => Navigator.pop(ctx, (s, null)),
                      child: Container(
                        width: 64,
                        height: 64,
                        padding: const EdgeInsets.all(10),
                        decoration: BoxDecoration(
                            color: Dream.tile, borderRadius: BorderRadius.circular(18), border: Border.all(color: Dream.ink, width: 1.5)),
                        child: StickerArt(s),
                      ),
                    ),
                  ),
              ]),
              const SizedBox(height: 16),
              Row(children: [
                Expanded(
                  child: TextField(
                    controller: text,
                    maxLength: 20,
                    decoration: InputDecoration(labelText: tr('文字贴纸'), counterText: ''),
                    onSubmitted: (v) => v.trim().isEmpty ? null : Navigator.pop(ctx, ('text', v.trim())),
                  ),
                ),
                const SizedBox(width: 10),
                FilledButton(
                  onPressed: () => text.text.trim().isEmpty ? null : Navigator.pop(ctx, ('text', text.text.trim())),
                  child: Text(tr('添加')),
                ),
              ]),
            ]),
          ),
        ),
      ),
    );
    if (chosen == null || !mounted) return;
    setState(() {
      final e = _Element.sticker(chosen.$1, text: chosen.$2)
        ..x = 0.5 + (_elements.length % 4) * 0.05
        ..y = 0.2 + (_elements.length % 4) * 0.05;
      if (chosen.$1 == 'text') e.scale = 0.4;
      _elements.add(e);
      _selected = e;
    });
  }

  Future<void> _openBackground() async {
    await showModalBottomSheet<void>(
      context: context,
      showDragHandle: true,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setSheet) {
          void set(VoidCallback f) {
            setSheet(f);
            setState(() {});
          }

          return SafeArea(
            child: Padding(
              padding: const EdgeInsets.fromLTRB(20, 0, 20, 20),
              child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text(tr('背景颜色'), style: Dream.display(18)),
                const SizedBox(height: 12),
                Wrap(spacing: 10, runSpacing: 10, children: [
                  for (final c in _backgrounds)
                    Semantics(
                      button: true,
                      selected: _bg == c,
                      label: c,
                      child: InkWell(
                        customBorder: const CircleBorder(),
                        onTap: () => set(() => _bg = c),
                        child: Container(
                          width: 44,
                          height: 44,
                          decoration: BoxDecoration(
                            color: _hex(c),
                            shape: BoxShape.circle,
                            border: Border.all(color: _bg == c ? Dream.violet : Dream.ink, width: _bg == c ? 4 : 1.5),
                          ),
                        ),
                      ),
                    ),
                ]),
                const SizedBox(height: 18),
                Text(tr('底纹'), style: Dream.display(16)),
                const SizedBox(height: 10),
                Wrap(spacing: 8, runSpacing: 8, children: [
                  for (final p in _patterns)
                    DreamPill(
                      label: switch (p) { 'dots' => tr('圆点'), 'grid' => tr('格子'), 'stripes' => tr('条纹'), _ => tr('纯色') },
                      selected: _pattern == p,
                      onTap: () => set(() => _pattern = p),
                    ),
                ]),
              ]),
            ),
          );
        },
      ),
    );
  }

  Future<void> _openReference() async {
    if (_reference == null) {
      await _pickReference();
      return;
    }
    await showModalBottomSheet<void>(
      context: context,
      showDragHandle: true,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setSheet) {
          void set(VoidCallback f) {
            setSheet(f);
            setState(() {});
          }

          return SafeArea(
            child: Padding(
              padding: const EdgeInsets.fromLTRB(20, 0, 20, 20),
              child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                Text(tr('参考图'), style: Dream.display(18)),
                const SizedBox(height: 4),
                Text(tr('参考图只用来对照，不会保存进搭配'), style: const TextStyle(color: Dream.muted, fontSize: 13)),
                SwitchListTile(
                  contentPadding: EdgeInsets.zero,
                  title: Text(tr('显示参考图')),
                  value: _showReference,
                  onChanged: (v) => set(() => _showReference = v),
                ),
                Row(children: [
                  Text(tr('透明度')),
                  Expanded(
                    child: Slider(value: _referenceOpacity, min: 0.2, max: 1, onChanged: (v) => set(() => _referenceOpacity = v)),
                  ),
                ]),
                const SizedBox(height: 8),
                Row(children: [
                  Expanded(
                    child: OutlinedButton.icon(
                      icon: const Icon(Icons.delete_outline),
                      label: Text(tr('移除')),
                      onPressed: () {
                        set(() => _reference = null);
                        Navigator.pop(ctx);
                      },
                    ),
                  ),
                  const SizedBox(width: 10),
                  Expanded(
                    child: FilledButton.icon(
                      icon: const Icon(Icons.photo_library_outlined),
                      label: Text(tr('更换')),
                      onPressed: () {
                        Navigator.pop(ctx);
                        _pickReference();
                      },
                    ),
                  ),
                ]),
              ]),
            ),
          );
        },
      ),
    );
  }

  Future<void> _pickReference() async {
    final files = await pickImages(camera: false);
    if (files.isEmpty || !mounted) return;
    final err = validateImage(files.first);
    if (err != null) {
      showMessage(context, err, error: true);
      return;
    }
    setState(() {
      _reference = files.first.bytes;
      _showReference = true;
    });
  }

  // ---------------------------------------------------------------- 保存

  Future<Uint8List?> _renderCover() async {
    setState(() => _selected = null);
    await WidgetsBinding.instance.endOfFrame;
    final boundary = _boundary.currentContext?.findRenderObject() as RenderRepaintBoundary?;
    if (boundary == null) return null;
    final ratio = (1200 / boundary.size.width).clamp(1.0, 3.0);
    final image = await boundary.toImage(pixelRatio: ratio);
    final data = await image.toByteData(format: ui.ImageByteFormat.png);
    image.dispose();
    return data?.buffer.asUint8List();
  }

  Future<void> _save() async {
    if (_clothesCount == 0) {
      showMessage(context, tr('先从上方选几件衣物放到画布上'), error: true);
      return;
    }
    final o = widget.outfit;
    final name = TextEditingController(text: o?.name ?? '');
    final desc = TextEditingController(text: o?.description ?? '');
    String? season = o?.season;
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, set) => AlertDialog(
          title: Text(tr('保存搭配')),
          content: Column(mainAxisSize: MainAxisSize.min, children: [
            TextField(controller: name, decoration: InputDecoration(labelText: tr('名称')), autofocus: true),
            const SizedBox(height: 10),
            TextField(controller: desc, decoration: InputDecoration(labelText: tr('描述（可选）'))),
            const SizedBox(height: 10),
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
    setState(() => _saving = true);
    try {
      final png = await _renderCover();
      if (!mounted) return;
      final api = context.read<AppState>().api;
      final body = {
        'name': name.text.trim().isEmpty ? tr('我的搭配') : name.text.trim(),
        'description': desc.text.trim().isEmpty ? null : desc.text.trim(),
        'clothes_ids': [for (final e in _elements) if (e.clothesId != null) e.clothesId!],
        'season': season,
        'canvas': {
          'version': 1,
          'background': _bg,
          'pattern': _pattern,
          'elements': [for (final e in _elements) e.toJson()],
        },
      };
      final saved = await guard(context, () async {
        final out = o == null ? await api.createOutfit(body) : await api.updateOutfit(o.id, body);
        if (png != null) await api.uploadOutfitCover(out.id, png);
        return out;
      }, success: tr('搭配已保存'));
      if (saved != null && mounted) Navigator.pop(context, true);
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  // ---------------------------------------------------------------- 界面

  @override
  Widget build(BuildContext context) {
    return PopScope(
      canPop: _elements.isEmpty || _saving,
      onPopInvokedWithResult: (didPop, _) async {
        if (didPop) return;
        final leave = await confirm(context, tr('离开画布'), tr('画布上的内容还没保存，确定离开？'), ok: tr('离开'), destructive: true);
        if (leave && context.mounted) Navigator.pop(context);
      },
      child: Scaffold(
        backgroundColor: Dream.card,
        appBar: AppBar(
          backgroundColor: Dream.card,
          title: Text(widget.outfit == null ? tr('搭配画布') : widget.outfit!.name),
          actions: [
            Padding(
              padding: const EdgeInsets.only(right: 12),
              child: FilledButton(
                style: FilledButton.styleFrom(
                  backgroundColor: Dream.violet,
                  foregroundColor: Colors.white,
                  padding: const EdgeInsets.symmetric(horizontal: 22, vertical: 10),
                ),
                onPressed: _saving || _all == null ? null : _save,
                child: _saving
                    ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2, color: Colors.white))
                    : Text(tr('保存')),
              ),
            ),
          ],
        ),
        body: _error != null
            ? ErrorRetry(message: _error!, onRetry: _load)
            : Column(children: [
                _categoryBar(),
                const Divider(height: 1),
                Expanded(child: _all == null ? const Center(child: CircularProgressIndicator()) : _canvasArea()),
                _toolBar(),
              ]),
      ),
    );
  }

  Widget _categoryBar() {
    final counts = <String, int>{};
    for (final c in _all ?? const <Clothes>[]) {
      counts[c.category ?? ''] = (counts[c.category ?? ''] ?? 0) + 1;
    }
    return SizedBox(
      height: 84,
      child: ListView(
        scrollDirection: Axis.horizontal,
        padding: const EdgeInsets.symmetric(horizontal: 8),
        children: [
          for (final (key, icon, label) in _tabs)
            Opacity(
              opacity: (counts[key] ?? 0) > 0 ? 1 : 0.4,
              child: InkWell(
                borderRadius: BorderRadius.circular(16),
                onTap: _all == null ? null : () => _pickClothes(key, label),
                child: SizedBox(
                  width: math.max(60, MediaQuery.sizeOf(context).width / 6.5),
                  child: Column(mainAxisAlignment: MainAxisAlignment.center, children: [
                    Icon(icon, color: Dream.ink, size: 28),
                    const SizedBox(height: 6),
                    Text(label, style: const TextStyle(fontSize: 13, color: Dream.ink, fontWeight: FontWeight.w600)),
                  ]),
                ),
              ),
            ),
        ],
      ),
    );
  }

  Widget _toolBar() {
    final sel = _selected;
    Widget tool(IconData icon, String label, VoidCallback? onTap) => Expanded(
          child: InkWell(
            onTap: onTap,
            child: Padding(
              padding: const EdgeInsets.symmetric(vertical: 10),
              child: Column(mainAxisSize: MainAxisSize.min, children: [
                Icon(icon, color: onTap == null ? Dream.muted : Dream.ink),
                const SizedBox(height: 4),
                Text(label, style: TextStyle(fontSize: 12, color: onTap == null ? Dream.muted : Dream.ink)),
              ]),
            ),
          ),
        );
    return Material(
      color: Dream.card,
      child: SafeArea(
        top: false,
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 12),
          child: sel == null
              ? Row(children: [
                  tool(Icons.auto_awesome_outlined, tr('贴纸'), _openStickers),
                  tool(Icons.texture, tr('背景'), _openBackground),
                  tool(Icons.photo_outlined, tr('参考'), _openReference),
                ])
              : Row(children: [
                  tool(Icons.flip_to_front, tr('置顶'), () => setState(() => _bringToFront(sel))),
                  tool(Icons.flip_to_back, tr('置底'), () => setState(() {
                        _elements
                          ..remove(sel)
                          ..insert(0, sel);
                      })),
                  tool(Icons.flip, tr('翻转'), () => setState(() => sel.flipped = !sel.flipped)),
                  tool(Icons.copy_all_outlined, tr('复制'), sel.kind == 'sticker'
                      ? () => setState(() {
                            final c = _Element.sticker(sel.sticker, text: sel.text)
                              ..x = (sel.x + 0.05).clamp(0.05, 0.95)
                              ..y = (sel.y + 0.05).clamp(0.05, 0.95)
                              ..scale = sel.scale
                              ..rotation = sel.rotation
                              ..flipped = sel.flipped;
                            _elements.add(c);
                            _selected = c;
                          })
                      : null),
                  tool(Icons.delete_outline, tr('删除'), () => setState(() {
                        _elements.remove(sel);
                        _selected = null;
                      })),
                ]),
        ),
      ),
    );
  }

  Widget _canvasArea() {
    return Container(
      color: const Color(0xFFF6F4FB),
      padding: const EdgeInsets.all(12),
      child: Center(
        child: AspectRatio(
          aspectRatio: 3 / 4,
          child: LayoutBuilder(builder: (context, box) {
            final size = box.biggest;
            return Stack(clipBehavior: Clip.none, children: [
              Positioned.fill(
                child: DecoratedBox(
                  decoration: BoxDecoration(
                    borderRadius: BorderRadius.circular(4),
                    boxShadow: const [BoxShadow(color: Color(0x1A2A1650), blurRadius: 12, offset: Offset(0, 4))],
                  ),
                  child: RepaintBoundary(
                    key: _boundary,
                    child: ClipRect(
                      child: GestureDetector(
                        behavior: HitTestBehavior.opaque,
                        onTap: () => setState(() => _selected = null),
                        child: Stack(clipBehavior: Clip.hardEdge, children: [
                          Positioned.fill(child: CustomPaint(painter: _BackgroundPainter(_hex(_bg), _pattern))),
                          for (final e in _elements) _elementWidget(e, size),
                        ]),
                      ),
                    ),
                  ),
                ),
              ),
              if (_elements.isEmpty)
                IgnorePointer(
                  child: Center(
                    child: Padding(
                      padding: const EdgeInsets.all(24),
                      child: Text(
                        tr('点上方的类别挑选衣物，放到画布上自由搭配\n拖动移动 · 双指缩放旋转 · 拖右下角圆点也能缩放旋转'),
                        textAlign: TextAlign.center,
                        style: const TextStyle(color: Dream.muted, height: 1.6),
                      ),
                    ),
                  ),
                ),
              if (_reference != null && _showReference) _ReferenceThumb(bytes: _reference!, opacity: _referenceOpacity),
              if (_selected != null) _selectionHandles(_selected!, size),
            ]);
          }),
        ),
      ),
    );
  }

  double _widthOf(_Element e, Size canvas) => e.scale * canvas.width;

  Widget _content(_Element e) {
    final Widget child = e.kind == 'clothes'
        ? AuthImage(_imageOf(e.clothes!), background: Colors.transparent)
        : e.sticker == 'text'
            ? FittedBox(
                child: Padding(
                  padding: const EdgeInsets.symmetric(horizontal: 4),
                  child: Text(e.text ?? '', style: Dream.display(40)),
                ),
              )
            : StickerArt(e.sticker!);
    return Transform.flip(flipX: e.flipped, child: child);
  }

  Widget _elementWidget(_Element e, Size canvas) {
    final w = _widthOf(e, canvas);
    final h = e.kind == 'clothes' ? w * 1.2 : (e.sticker == 'text' ? w * 0.4 : w);
    double startScale = e.scale, startRotation = e.rotation;
    return Positioned(
      key: e.key,
      left: e.x * canvas.width - w / 2,
      top: e.y * canvas.height - h / 2,
      width: w,
      height: h,
      child: Transform.rotate(
        angle: e.rotation,
        child: GestureDetector(
          behavior: HitTestBehavior.translucent,
          onTap: () => setState(() => _bringToFront(e)),
          onScaleStart: (_) {
            startScale = e.scale;
            startRotation = e.rotation;
            setState(() => _selected = e);
          },
          onScaleUpdate: (d) => setState(() {
            e.x = (e.x + d.focalPointDelta.dx / canvas.width).clamp(0.0, 1.0);
            e.y = (e.y + d.focalPointDelta.dy / canvas.height).clamp(0.0, 1.0);
            if (d.pointerCount > 1) {
              e.scale = (startScale * d.scale).clamp(0.08, 1.6);
              e.rotation = startRotation + d.rotation;
            }
          }),
          child: _content(e),
        ),
      ),
    );
  }

  /// 选中框：虚线边框；右下角圆点拖动可缩放和旋转（鼠标操作时用）。
  Widget _selectionHandles(_Element e, Size canvas) {
    final w = _widthOf(e, canvas);
    final h = e.kind == 'clothes' ? w * 1.2 : (e.sticker == 'text' ? w * 0.4 : w);
    final cx = e.x * canvas.width, cy = e.y * canvas.height;
    const handle = 26.0;
    // 右下角在旋转后的位置
    final corner = Offset(w / 2, h / 2);
    final rotated = Offset(
      corner.dx * math.cos(e.rotation) - corner.dy * math.sin(e.rotation),
      corner.dx * math.sin(e.rotation) + corner.dy * math.cos(e.rotation),
    );
    final baseDist = corner.distance;
    final baseAngle = math.atan2(corner.dy, corner.dx);
    return Stack(clipBehavior: Clip.none, children: [
      Positioned(
        left: cx - w / 2,
        top: cy - h / 2,
        width: w,
        height: h,
        child: IgnorePointer(
          child: Transform.rotate(angle: e.rotation, child: CustomPaint(painter: _DashedBoxPainter())),
        ),
      ),
      Positioned(
        left: cx + rotated.dx - handle / 2,
        top: cy + rotated.dy - handle / 2,
        child: Tooltip(
          message: tr('拖动缩放、旋转'),
          child: GestureDetector(
            onPanUpdate: (d) {
              final stackBox = _boundary.currentContext?.findRenderObject() as RenderBox?;
              if (stackBox == null) return;
              final local = stackBox.globalToLocal(d.globalPosition) - Offset(cx, cy);
              setState(() {
                e.scale = (e.scale * local.distance / (rotated.distance == 0 ? baseDist : rotated.distance)).clamp(0.08, 1.6);
                e.rotation = math.atan2(local.dy, local.dx) - baseAngle;
              });
            },
            child: Container(
              width: handle,
              height: handle,
              decoration: BoxDecoration(color: Dream.violet, shape: BoxShape.circle, border: Border.all(color: Colors.white, width: 3)),
              child: const Icon(Icons.open_in_full, size: 12, color: Colors.white),
            ),
          ),
        ),
      ),
    ]);
  }
}

class _ReferenceThumb extends StatefulWidget {
  const _ReferenceThumb({required this.bytes, required this.opacity});
  final Uint8List bytes;
  final double opacity;

  @override
  State<_ReferenceThumb> createState() => _ReferenceThumbState();
}

class _ReferenceThumbState extends State<_ReferenceThumb> {
  Offset _pos = const Offset(8, 8);

  @override
  Widget build(BuildContext context) => Positioned(
        left: _pos.dx,
        top: _pos.dy,
        child: GestureDetector(
          onPanUpdate: (d) => setState(() => _pos += d.delta),
          child: Opacity(
            opacity: widget.opacity,
            child: Container(
              width: 96,
              height: 128,
              decoration: BoxDecoration(
                borderRadius: BorderRadius.circular(12),
                border: Border.all(color: Dream.ink, width: 2),
                color: Colors.white,
              ),
              clipBehavior: Clip.antiAlias,
              child: Stack(fit: StackFit.expand, children: [
                Image.memory(widget.bytes, fit: BoxFit.cover),
                Positioned(
                  left: 0,
                  right: 0,
                  bottom: 0,
                  child: Container(
                    color: const Color(0xCC2A1650),
                    padding: const EdgeInsets.symmetric(vertical: 2),
                    child: Text(tr('参考'), textAlign: TextAlign.center, style: const TextStyle(color: Colors.white, fontSize: 11)),
                  ),
                ),
              ]),
            ),
          ),
        ),
      );
}

class _DashedBoxPainter extends CustomPainter {
  @override
  void paint(Canvas canvas, Size size) {
    final p = Paint()
      ..color = Dream.violet
      ..strokeWidth = 1.6
      ..style = PaintingStyle.stroke;
    const dash = 6.0, gap = 4.0;
    void line(Offset a, Offset b) {
      final len = (b - a).distance;
      final dir = (b - a) / len;
      for (var t = 0.0; t < len; t += dash + gap) {
        canvas.drawLine(a + dir * t, a + dir * math.min(t + dash, len), p);
      }
    }

    final r = Offset.zero & size;
    line(r.topLeft, r.topRight);
    line(r.topRight, r.bottomRight);
    line(r.bottomRight, r.bottomLeft);
    line(r.bottomLeft, r.topLeft);
  }

  @override
  bool shouldRepaint(covariant CustomPainter oldDelegate) => false;
}

class _BackgroundPainter extends CustomPainter {
  _BackgroundPainter(this.color, this.pattern);
  final Color color;
  final String pattern;

  @override
  void paint(Canvas canvas, Size size) {
    canvas.drawRect(Offset.zero & size, Paint()..color = color);
    final dark = color.computeLuminance() < 0.3;
    final ink = Paint()
      ..color = (dark ? Colors.white : Dream.ink).withValues(alpha: 0.08)
      ..strokeWidth = 1.2;
    final step = size.width / 14;
    switch (pattern) {
      case 'dots':
        for (var y = step / 2; y < size.height; y += step) {
          for (var x = step / 2; x < size.width; x += step) {
            canvas.drawCircle(Offset(x, y), step * 0.09, ink);
          }
        }
      case 'grid':
        for (var x = 0.0; x <= size.width; x += step) {
          canvas.drawLine(Offset(x, 0), Offset(x, size.height), ink);
        }
        for (var y = 0.0; y <= size.height; y += step) {
          canvas.drawLine(Offset(0, y), Offset(size.width, y), ink);
        }
      case 'stripes':
        ink.strokeWidth = step * 0.35;
        for (var x = -size.height; x < size.width; x += step) {
          canvas.drawLine(Offset(x, size.height), Offset(x + size.height, 0), ink);
        }
    }
  }

  @override
  bool shouldRepaint(covariant _BackgroundPainter old) => old.color != color || old.pattern != pattern;
}

/// 贴纸图案：沿用蝴蝶梦主题的描边插画风格。
class StickerArt extends StatelessWidget {
  const StickerArt(this.kind, {super.key});
  final String kind;

  @override
  Widget build(BuildContext context) => switch (kind) {
        'butterfly' => const FittedBox(child: Butterfly(size: 64)),
        'sparkle' => const FittedBox(child: Sparkle(size: 64, color: Dream.lavender)),
        _ => CustomPaint(painter: _StickerPainter(kind), child: const SizedBox.expand()),
      };
}

class _StickerPainter extends CustomPainter {
  _StickerPainter(this.kind);
  final String kind;

  @override
  void paint(Canvas canvas, Size size) {
    final s = math.min(size.width, size.height) / 24;
    canvas.translate((size.width - 24 * s) / 2, (size.height - 24 * s) / 2);
    canvas.scale(s);
    final stroke = Paint()
      ..color = Dream.ink
      ..style = PaintingStyle.stroke
      ..strokeWidth = 1.3
      ..strokeJoin = StrokeJoin.round;
    void draw(Path p, Color c) {
      canvas.drawPath(p, Paint()..color = c);
      canvas.drawPath(p, stroke);
    }

    switch (kind) {
      case 'heart':
        draw(
            Path()
              ..moveTo(12, 21)
              ..cubicTo(4, 14, 2, 10, 4, 6.5)
              ..cubicTo(6, 3.5, 10, 4, 12, 7)
              ..cubicTo(14, 4, 18, 3.5, 20, 6.5)
              ..cubicTo(22, 10, 20, 14, 12, 21)
              ..close(),
            Dream.blush);
      case 'star':
        final p = Path();
        for (var i = 0; i < 10; i++) {
          final r = i.isEven ? 10.5 : 4.5;
          final a = -math.pi / 2 + i * math.pi / 5;
          final pt = Offset(12 + r * math.cos(a), 12.5 + r * math.sin(a));
          i == 0 ? p.moveTo(pt.dx, pt.dy) : p.lineTo(pt.dx, pt.dy);
        }
        draw(p..close(), Dream.butter);
      case 'cloud':
        draw(
            Path()
              ..moveTo(6, 18)
              ..cubicTo(1.5, 18, 1.5, 12, 6, 12)
              ..cubicTo(6.5, 7, 12, 5.5, 14.5, 9)
              ..cubicTo(18, 7, 22, 10, 21, 13.5)
              ..cubicTo(23.5, 15, 22, 18, 19.5, 18)
              ..close(),
            Colors.white);
      case 'flower':
        for (var i = 0; i < 5; i++) {
          final a = -math.pi / 2 + i * 2 * math.pi / 5;
          final c = Offset(12 + 5.5 * math.cos(a), 12 + 5.5 * math.sin(a));
          draw(Path()..addOval(Rect.fromCircle(center: c, radius: 4.6)), Dream.blush);
        }
        draw(Path()..addOval(Rect.fromCircle(center: const Offset(12, 12), radius: 3.4)), Dream.butter);
    }
  }

  @override
  bool shouldRepaint(covariant _StickerPainter old) => old.kind != kind;
}
