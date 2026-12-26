import 'dart:typed_data';

import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../state/app_state.dart';
import '../l10n/l10n.dart';

/// 鉴权图片：携带令牌请求图片接口（后端不提供公开直链，NFR-03）。
/// 内存 LRU 缓存；路径中带版本号，重新处理后自动刷新。
class AuthImage extends StatefulWidget {
  const AuthImage(this.path, {super.key, this.fit = BoxFit.contain, this.background});
  final String? path;
  final BoxFit fit;
  final Color? background;

  static final _cache = <String, Uint8List>{}; // 插入有序，用作 LRU
  static const _maxEntries = 300;

  static void clearCache() => _cache.clear();

  @override
  State<AuthImage> createState() => _AuthImageState();
}

class _AuthImageState extends State<AuthImage> {
  Future<Uint8List>? _future;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void didUpdateWidget(AuthImage old) {
    super.didUpdateWidget(old);
    if (old.path != widget.path) _load();
  }

  void _load() {
    final p = widget.path;
    if (p == null) {
      _future = null;
      return;
    }
    final cached = AuthImage._cache.remove(p);
    if (cached != null) {
      AuthImage._cache[p] = cached;
      _future = Future.value(cached);
      return;
    }
    final api = context.read<AppState>().api;
    _future = api.getBytes(p).then((b) {
      AuthImage._cache[p] = b;
      while (AuthImage._cache.length > AuthImage._maxEntries) {
        AuthImage._cache.remove(AuthImage._cache.keys.first);
      }
      return b;
    });
  }

  @override
  Widget build(BuildContext context) {
    final bg = widget.background ?? Theme.of(context).colorScheme.surfaceContainerHighest;
    if (_future == null) {
      return Container(color: bg, child: const Center(child: Icon(Icons.image_not_supported_outlined)));
    }
    return FutureBuilder<Uint8List>(
      future: _future,
      builder: (context, snap) {
        if (snap.hasData) {
          return Container(
            color: bg,
            child: Image.memory(snap.data!, fit: widget.fit, gaplessPlayback: true),
          );
        }
        if (snap.hasError) {
          return Container(
            color: bg,
            child: Center(
              child: IconButton(
                tooltip: tr('加载失败，点击重试'),
                icon: const Icon(Icons.refresh),
                onPressed: () => setState(_load),
              ),
            ),
          );
        }
        return Container(color: bg, child: const Center(child: CircularProgressIndicator(strokeWidth: 2)));
      },
    );
  }
}
