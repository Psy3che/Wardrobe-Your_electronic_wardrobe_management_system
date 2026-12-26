import 'dart:async';

import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../api/api_client.dart';
import '../api/models.dart';
import '../l10n/l10n.dart';
import '../platform/image_source.dart';
import '../state/app_state.dart';
import '../state/labels.dart';
import '../widgets/auth_image.dart';
import '../widgets/common.dart';
import 'upload_screen.dart' show AcceptedUpload;

/// 穿搭照 / 平铺图拆分：一张照片 -> 自动拆出多件单品 -> 勾选后批量入库。
/// 返回已入库单品的处理任务列表（交给上传页显示进度）。
class ParseScreen extends StatefulWidget {
  const ParseScreen({super.key});

  @override
  State<ParseScreen> createState() => _ParseScreenState();
}

class _ParseScreenState extends State<ParseScreen> with SingleTickerProviderStateMixin {
  late final TabController _tabs = TabController(length: 2, vsync: this)..addListener(_onTab);
  PickedImage? _photo;
  ParseResult? _result;
  final Set<int> _selected = {};
  bool _parsing = false, _saving = false;
  String? _error;
  Timer? _poll;

  String get _mode => _tabs.index == 0 ? 'outfit' : 'flat';

  void _onTab() {
    if (_tabs.indexIsChanging || _parsing || _saving) return;
    _reset();
  }

  @override
  void dispose() {
    _poll?.cancel();
    _discardDraft();
    _tabs.dispose();
    super.dispose();
  }

  /// 放弃尚未确认的拆分结果（服务器上的草稿随之删除）。
  late final ApiClient _api = context.read<AppState>().api;

  void _discardDraft() {
    final r = _result;
    _result = null;
    if (r != null) _api.discardParse(r.parseId).catchError((_) {});
  }

  void _reset() {
    _poll?.cancel();
    _discardDraft();
    setState(() {
      _photo = null;
      _result = null;
      _selected.clear();
      _error = null;
    });
  }

  Future<void> _pick(bool camera) async {
    List<PickedImage> imgs;
    try {
      imgs = await pickImages(camera: camera);
    } catch (_) {
      if (mounted) showMessage(context, camera ? tr('无法打开相机，请检查权限设置') : tr('无法打开相册，请检查权限设置'), error: true);
      return;
    }
    if (!mounted || imgs.isEmpty) return;
    final img = imgs.first;
    final err = validateImage(img);
    if (err != null) {
      showMessage(context, err, error: true);
      return;
    }
    _discardDraft();
    setState(() {
      _photo = img;
      _result = null;
      _selected.clear();
      _error = null;
      _parsing = true;
    });
    final api = context.read<AppState>().api;
    try {
      final r = await api.parsePhoto(img, mode: _mode);
      if (!mounted) {
        api.discardParse(r.parseId).catchError((_) {});
        return;
      }
      setState(() {
        _result = r;
        _selected.addAll(r.items.map((e) => e.index));
      });
      _startPolling();
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e.message);
    } finally {
      if (mounted) setState(() => _parsing = false);
    }
  }

  /// AI 商品图在服务器后台逐件生成，这里定时刷新进度。
  void _startPolling() {
    _poll?.cancel();
    if (!(_result?.generating ?? false)) return;
    _poll = Timer.periodic(const Duration(seconds: 2), (_) async {
      final r = _result;
      if (r == null || !mounted) return _poll?.cancel();
      try {
        final fresh = await _api.getParse(r.parseId);
        if (!mounted || _result?.parseId != r.parseId) return;
        setState(() => _result = fresh);
        if (!fresh.generating) _poll?.cancel();
      } on ApiException catch (e) {
        if (e.statusCode == 404) _poll?.cancel();
      }
    });
  }

  Future<void> _confirm() async {
    final r = _result;
    if (r == null || _selected.isEmpty) return;
    setState(() => _saving = true);
    final state = context.read<AppState>();
    try {
      final chosen = _selected.toList()..sort();
      final res = await state.api.confirmParse(r.parseId, chosen);
      _result = null; // 草稿已在服务器上转为衣物，不再删除
      state.wardrobeChanged();
      if (!mounted) return;
      final byIndex = {for (final p in r.items) p.index: p};
      final accepted = <AcceptedUpload>[
        for (var i = 0; i < res.accepted.length; i++)
          (
            name: i < chosen.length && byIndex[chosen[i]] != null ? _label(byIndex[chosen[i]]!) : tr('图片'),
            clothesId: res.accepted[i]['clothes_id'] as int,
            jobId: res.accepted[i]['job_id'] as int,
          )
      ];
      Navigator.pop(context, accepted);
    } on ApiException catch (e) {
      if (mounted) showMessage(context, e.message, error: true);
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return PopScope(
      canPop: !_saving,
      child: Scaffold(
        appBar: AppBar(
          title: Text(tr('AI 拆分单品')),
          bottom: TabBar(
            controller: _tabs,
            tabs: [Tab(text: tr('穿搭照')), Tab(text: tr('平铺图'))],
          ),
        ),
        body: AnimatedSwitcher(
          duration: const Duration(milliseconds: 250),
          child: _result != null
              ? _resultView(_result!)
              : (_photo != null && (_parsing || _error != null))
                  ? _parsingView(_photo!)
                  : _introView(),
        ),
      ),
    );
  }

  // ------------------------------------------------------------ 说明与选图
  Widget _introView() {
    final cs = Theme.of(context).colorScheme;
    final outfit = _mode == 'outfit';
    final steps = outfit
        ? [tr('上传一张自己的穿搭照（全身或半身都可以）'), tr('AI 自动识别照片中人物身上的每一件单品'), tr('拆分成单品并分别抠图'), tr('勾选需要的单品，批量加入衣橱')]
        : [tr('上传一张多件衣物平铺或挂放在一起的照片'), tr('自动找出每一件单品并分别抠图'), tr('勾选需要的单品，批量加入衣橱')];
    return ListView(key: ValueKey('intro-$_mode'), padding: const EdgeInsets.all(20), children: [
      Text(outfit ? tr('AI 批量拆分：穿搭照') : tr('AI 批量拆分：平铺图'),
          style: Theme.of(context).textTheme.headlineSmall?.copyWith(fontWeight: FontWeight.w800)),
      const SizedBox(height: 16),
      Card(
        elevation: 0,
        color: cs.surfaceContainerHighest.withValues(alpha: 0.6),
        child: Padding(
          padding: const EdgeInsets.all(20),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Center(
              child: Container(
                height: 160,
                width: 160,
                decoration: BoxDecoration(color: cs.surface, borderRadius: BorderRadius.circular(20)),
                child: Icon(outfit ? Icons.accessibility_new : Icons.grid_view_rounded, size: 88, color: cs.primary),
              ),
            ),
            const SizedBox(height: 20),
            for (final s in steps)
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 4),
                child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Padding(
                    padding: const EdgeInsets.only(top: 7, right: 10),
                    child: CircleAvatar(radius: 3, backgroundColor: cs.onSurface),
                  ),
                  Expanded(child: Text(s, style: const TextStyle(fontSize: 15))),
                ]),
              ),
          ]),
        ),
      ),
      const SizedBox(height: 12),
      Text(
        outfit
            ? tr('提示：人物尽量完整入镜、光线充足；被手、包带挡住的部分不会凭空补全。')
            : tr('提示：单品之间留出空隙，背景尽量是纯色。'),
        style: TextStyle(color: cs.outline, fontSize: 13),
      ),
      const SizedBox(height: 28),
      FilledButton.icon(
        onPressed: () => _pick(false),
        icon: const Icon(Icons.photo_library_outlined),
        label: Padding(
          padding: const EdgeInsets.symmetric(vertical: 14),
          child: Text(outfit ? tr('上传穿搭照') : tr('上传平铺图')),
        ),
      ),
      const SizedBox(height: 8),
      OutlinedButton.icon(
        onPressed: () => _pick(true),
        icon: const Icon(Icons.photo_camera_outlined),
        label: Padding(padding: const EdgeInsets.symmetric(vertical: 12), child: Text(tr('拍照'))),
      ),
    ]);
  }

  // ------------------------------------------------------------ 解析中
  Widget _parsingView(PickedImage photo) {
    final cs = Theme.of(context).colorScheme;
    return ListView(key: const ValueKey('parsing'), padding: const EdgeInsets.all(20), children: [
      Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxHeight: 460),
          child: ClipRRect(
            borderRadius: BorderRadius.circular(16),
            child: Stack(children: [
              Image.memory(photo.bytes, fit: BoxFit.contain),
              if (_parsing) const Positioned.fill(child: _ScanOverlay()),
            ]),
          ),
        ),
      ),
      const SizedBox(height: 20),
      if (_parsing) ...[
        Row(mainAxisAlignment: MainAxisAlignment.center, children: [
          const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2)),
          const SizedBox(width: 10),
          Text(tr('正在识别照片里的单品…'), style: Theme.of(context).textTheme.titleMedium),
        ]),
        const SizedBox(height: 6),
        Text(tr('通常需要 10–30 秒'), textAlign: TextAlign.center, style: TextStyle(color: cs.outline)),
      ] else if (_error != null) ...[
        Text(_error!, textAlign: TextAlign.center, style: TextStyle(color: cs.error)),
        const SizedBox(height: 12),
        FilledButton.tonal(onPressed: _reset, child: Text(tr('换一张照片'))),
      ],
    ]);
  }

  // ------------------------------------------------------------ 结果
  Widget _resultView(ParseResult r) {
    final cs = Theme.of(context).colorScheme;
    final all = r.items.isNotEmpty && _selected.length == r.items.length;
    final cross = (MediaQuery.sizeOf(context).width / 170).floor().clamp(3, 6);
    return Column(key: ValueKey('result-${r.parseId}'), children: [
      Expanded(
        child: ListView(padding: const EdgeInsets.fromLTRB(16, 16, 16, 8), children: [
          Row(children: [
            ClipRRect(
              borderRadius: BorderRadius.circular(10),
              child: SizedBox(width: 56, height: 72, child: Image.memory(_photo!.bytes, fit: BoxFit.cover)),
            ),
            const SizedBox(width: 12),
            Expanded(
              child: Text(
                r.items.isEmpty ? tr('没有拆分出单品') : tr('以下是拆分出的 {n} 件单品，可批量选择入库', {'n': r.items.length}),
                style: Theme.of(context).textTheme.titleMedium,
              ),
            ),
          ]),
          for (final n in r.notes)
            Padding(
              padding: const EdgeInsets.only(top: 10),
              child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Icon(Icons.info_outline, size: 16, color: cs.outline),
                const SizedBox(width: 6),
                Expanded(child: Text(n, style: TextStyle(fontSize: 13, color: cs.outline))),
              ]),
            ),
          if (r.imagegen != null)
            Padding(
              padding: const EdgeInsets.only(top: 10),
              child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Icon(Icons.auto_awesome, size: 16, color: cs.primary),
                const SizedBox(width: 6),
                Expanded(
                  child: Text(
                    r.generating
                        ? tr('正在用 {s} 生成商品图，每件约需几十秒', {'s': r.imagegen!})
                        : tr('商品图由 {s} 生成', {'s': r.imagegen!}),
                    style: TextStyle(fontSize: 13, color: cs.primary),
                  ),
                ),
              ]),
            ),
          for (final f in r.items.where((e) => e.genStatus == 'failed'))
            Padding(
              padding: const EdgeInsets.only(top: 10),
              child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Icon(Icons.error_outline, size: 16, color: cs.error),
                const SizedBox(width: 6),
                Expanded(
                  child: Text(tr('「{name}」商品图生成失败，已改用照片抠图：{e}', {'name': _label(f), 'e': f.genError ?? ''}),
                      style: TextStyle(fontSize: 13, color: cs.error)),
                ),
                TextButton(
                  style: TextButton.styleFrom(visualDensity: VisualDensity.compact),
                  onPressed: () => _regenerate(r, f),
                  child: Text(tr('重试')),
                ),
              ]),
            ),
          const SizedBox(height: 16),
          GridView.count(
            crossAxisCount: cross,
            shrinkWrap: true,
            physics: const NeverScrollableScrollPhysics(),
            mainAxisSpacing: 10,
            crossAxisSpacing: 10,
            childAspectRatio: 0.82,
            children: [for (final p in r.items) _pieceTile(r, p)],
          ),
          if (r.items.isEmpty) ...[
            const SizedBox(height: 24),
            FilledButton.tonal(onPressed: _reset, child: Text(tr('换一张照片'))),
          ],
        ]),
      ),
      if (r.items.isNotEmpty)
        SafeArea(
          top: false,
          child: Container(
            padding: const EdgeInsets.fromLTRB(8, 10, 16, 10),
            decoration: BoxDecoration(color: cs.surface, border: Border(top: BorderSide(color: cs.outlineVariant))),
            child: Row(children: [
              InkWell(
                borderRadius: BorderRadius.circular(8),
                onTap: _saving
                    ? null
                    : () => setState(() => all ? _selected.clear() : _selected.addAll(r.items.map((e) => e.index))),
                child: Padding(
                  padding: const EdgeInsets.all(8),
                  child: Row(children: [
                    Icon(all ? Icons.check_circle : Icons.radio_button_unchecked,
                        color: all ? cs.primary : cs.outline),
                    const SizedBox(width: 6),
                    Text(tr('全选')),
                  ]),
                ),
              ),
              const Spacer(),
              OutlinedButton(onPressed: _saving ? null : _reset, child: Text(tr('取消'))),
              const SizedBox(width: 10),
              FilledButton(
                onPressed: _selected.isEmpty || _saving || _pendingSelected(r) > 0 ? null : _confirm,
                child: _saving
                    ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2))
                    : Text(_pendingSelected(r) > 0
                        ? tr('生成中（{n}）', {'n': _pendingSelected(r)})
                        : tr('确定（{n} 件）', {'n': _selected.length})),
              ),
            ]),
          ),
        ),
    ]);
  }

  /// 单品的显示名：AI 给出的中文描述，否则"颜色 + 类别"，都没有时显示"待识别"。
  String _label(ParsedPiece p) {
    if (p.description.isNotEmpty && currentLanguage == AppLanguage.zh) return p.description;
    if (p.category == null) return tr('待识别');
    final sep = spacedLanguage ? ' ' : '';
    return p.color != null ? '${colorName(p.color)}$sep${categoryName(p.category)}' : categoryName(p.category);
  }

  Future<void> _regenerate(ParseResult r, ParsedPiece p) async {
    try {
      final fresh = await _api.regenerateParse(r.parseId, p.index);
      if (!mounted || _result?.parseId != r.parseId) return;
      setState(() => _result = fresh);
      _startPolling();
    } on ApiException catch (e) {
      if (mounted) showMessage(context, e.message, error: true);
    }
  }

  int _pendingSelected(ParseResult r) => r.items.where((e) => e.generating && _selected.contains(e.index)).length;

  Widget _pieceTile(ParseResult r, ParsedPiece p) {
    final cs = Theme.of(context).colorScheme;
    final on = _selected.contains(p.index);
    final label = _label(p);
    return InkWell(
      borderRadius: BorderRadius.circular(12),
      onTap: _saving ? null : () => setState(() => on ? _selected.remove(p.index) : _selected.add(p.index)),
      child: Container(
        decoration: BoxDecoration(
          borderRadius: BorderRadius.circular(12),
          border: Border.all(color: on ? cs.primary : cs.outlineVariant, width: on ? 2 : 1),
          color: Colors.white,
        ),
        clipBehavior: Clip.antiAlias,
        child: Column(children: [
          Expanded(
            child: Stack(fit: StackFit.expand, children: [
              Padding(
                padding: const EdgeInsets.all(6),
                child: AnimatedSwitcher(
                  duration: const Duration(milliseconds: 400),
                  child: AuthImage(r.previewPath(p), key: ValueKey(p.genStatus), background: Colors.white),
                ),
              ),
              if (p.generating) const Positioned.fill(child: _Generating()),
              if (p.genStatus == 'failed')
                Positioned(
                  left: 6,
                  top: 6,
                  child: Tooltip(
                    message: tr('商品图生成失败，使用照片抠图：{e}', {'e': p.genError ?? ''}),
                    child: Icon(Icons.info_outline, size: 18, color: cs.error),
                  ),
                ),
              if (p.genStatus == 'done')
                Positioned(
                  left: 6,
                  top: 6,
                  child: Container(
                    padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
                    decoration: BoxDecoration(color: cs.primary.withValues(alpha: 0.85), borderRadius: BorderRadius.circular(8)),
                    child: const Text('AI', style: TextStyle(color: Colors.white, fontSize: 10, fontWeight: FontWeight.w700)),
                  ),
                ),
              Positioned(
                right: 6,
                bottom: 6,
                child: Icon(on ? Icons.check_circle : Icons.radio_button_unchecked,
                    color: on ? cs.primary : cs.outline.withValues(alpha: 0.6), size: 26),
              ),
            ]),
          ),
          Container(
            width: double.infinity,
            color: cs.surfaceContainerHighest.withValues(alpha: 0.5),
            padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 6),
            child: Text(label, maxLines: 1, overflow: TextOverflow.ellipsis, style: const TextStyle(fontSize: 12)),
          ),
        ]),
      ),
    );
  }
}

/// 单品商品图生成中：半透明遮罩 + 流光。
class _Generating extends StatefulWidget {
  const _Generating();

  @override
  State<_Generating> createState() => _GeneratingState();
}

class _GeneratingState extends State<_Generating> with SingleTickerProviderStateMixin {
  late final AnimationController _c = AnimationController(vsync: this, duration: const Duration(milliseconds: 1400))
    ..repeat();

  @override
  void dispose() {
    _c.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final cs = Theme.of(context).colorScheme;
    return AnimatedBuilder(
      animation: _c,
      builder: (_, _) => Container(
        decoration: BoxDecoration(
          gradient: LinearGradient(
            begin: Alignment(-1.5 + 3 * _c.value, -0.4),
            end: Alignment(-0.5 + 3 * _c.value, 0.4),
            colors: [Colors.white.withValues(alpha: 0.55), cs.primaryContainer.withValues(alpha: 0.85), Colors.white.withValues(alpha: 0.55)],
          ),
        ),
        alignment: Alignment.center,
        child: Column(mainAxisSize: MainAxisSize.min, children: [
          Icon(Icons.auto_awesome, color: cs.primary),
          const SizedBox(height: 4),
          Text(tr('AI 生成中…'), style: TextStyle(fontSize: 12, color: cs.primary)),
        ]),
      ),
    );
  }
}

/// 解析中的扫描动画：一道光带在照片上来回扫过。
class _ScanOverlay extends StatefulWidget {
  const _ScanOverlay();

  @override
  State<_ScanOverlay> createState() => _ScanOverlayState();
}

class _ScanOverlayState extends State<_ScanOverlay> with SingleTickerProviderStateMixin {
  late final AnimationController _c =
      AnimationController(vsync: this, duration: const Duration(milliseconds: 1800))..repeat(reverse: true);

  @override
  void dispose() {
    _c.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final color = Theme.of(context).colorScheme.primary;
    return IgnorePointer(
      child: AnimatedBuilder(
        animation: _c,
        builder: (_, _) => LayoutBuilder(builder: (_, box) {
          final y = Curves.easeInOut.transform(_c.value) * box.maxHeight;
          return Stack(children: [
            Positioned.fill(child: ColoredBox(color: Colors.black.withValues(alpha: 0.12))),
            Positioned(
              left: 0,
              right: 0,
              top: y - 40,
              height: 80,
              child: DecoratedBox(
                decoration: BoxDecoration(
                  gradient: LinearGradient(
                    begin: Alignment.topCenter,
                    end: Alignment.bottomCenter,
                    colors: [color.withValues(alpha: 0), color.withValues(alpha: 0.45), color.withValues(alpha: 0)],
                  ),
                ),
              ),
            ),
            Positioned(left: 0, right: 0, top: y - 1, height: 2, child: ColoredBox(color: color.withValues(alpha: 0.9))),
          ]);
        }),
      ),
    );
  }
}
