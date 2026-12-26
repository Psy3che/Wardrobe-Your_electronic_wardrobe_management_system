import 'dart:typed_data';
import 'dart:ui' as ui;

import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../state/app_state.dart';
import '../l10n/l10n.dart';

/// 手动框选衣物区域（FR-03：主体残缺或自动分割错误时的兜底）。
/// 返回原图像素坐标 [x0, y0, x1, y1]。
class BoxSelectScreen extends StatefulWidget {
  const BoxSelectScreen({super.key, required this.imagePath});
  final String imagePath;

  @override
  State<BoxSelectScreen> createState() => _BoxSelectScreenState();
}

class _BoxSelectScreenState extends State<BoxSelectScreen> {
  Uint8List? _bytes;
  Size? _natural;
  Offset? _start, _end;
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final b = await context.read<AppState>().api.getBytes(widget.imagePath);
      final codec = await ui.instantiateImageCodec(b);
      final frame = await codec.getNextFrame();
      setState(() {
        _bytes = b;
        _natural = Size(frame.image.width.toDouble(), frame.image.height.toDouble());
      });
    } catch (e) {
      setState(() => _error = tr('原图加载失败'));
    }
  }

  Rect? get _rect => (_start == null || _end == null) ? null : Rect.fromPoints(_start!, _end!);

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: Text(tr('框选衣物')),
        actions: [
          TextButton(
            onPressed: (_rect == null || _rect!.width < 12 || _rect!.height < 12) ? null : _done,
            child: Text(tr('重新分割')),
          ),
        ],
      ),
      body: _error != null
          ? Center(child: Text(_error!))
          : _bytes == null
              ? const Center(child: CircularProgressIndicator())
              : Column(children: [
                  Padding(
                    padding: EdgeInsets.all(12),
                    child: Text(tr('在图片上拖动，框住要保留的那件衣物（尽量贴合边缘）。')),
                  ),
                  Expanded(child: LayoutBuilder(builder: (context, c) {
                    final fitted = applyBoxFit(BoxFit.contain, _natural!, c.biggest).destination;
                    final offset = Offset((c.maxWidth - fitted.width) / 2, (c.maxHeight - fitted.height) / 2);
                    _layout = (offset, fitted.width / _natural!.width, fitted);
                    return GestureDetector(
                      onPanStart: (d) => setState(() {
                        _start = _clamp(d.localPosition);
                        _end = _start;
                      }),
                      onPanUpdate: (d) => setState(() => _end = _clamp(d.localPosition)),
                      child: Stack(children: [
                        Positioned(
                          left: offset.dx, top: offset.dy, width: fitted.width, height: fitted.height,
                          child: Image.memory(_bytes!, fit: BoxFit.fill),
                        ),
                        if (_rect != null)
                          Positioned.fromRect(
                            rect: _rect!,
                            child: Container(
                              decoration: BoxDecoration(
                                border: Border.all(color: Colors.amber, width: 2.5),
                                color: Colors.amber.withValues(alpha: 0.12),
                              ),
                            ),
                          ),
                      ]),
                    );
                  })),
                ]),
    );
  }

  (Offset, double, Size)? _layout;

  Offset _clamp(Offset p) {
    final (o, _, s) = _layout!;
    return Offset(p.dx.clamp(o.dx, o.dx + s.width), p.dy.clamp(o.dy, o.dy + s.height));
  }

  void _done() {
    final (o, scale, _) = _layout!;
    final r = _rect!;
    final box = [
      ((r.left - o.dx) / scale).round(),
      ((r.top - o.dy) / scale).round(),
      ((r.right - o.dx) / scale).round(),
      ((r.bottom - o.dy) / scale).round(),
    ];
    Navigator.pop(context, box);
  }
}
