import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../api/api_client.dart';
import '../platform/image_source.dart';
import '../state/app_state.dart';
import '../state/labels.dart';
import '../widgets/common.dart';
import '../widgets/job_progress.dart';
import 'clothes_detail_screen.dart';
import '../l10n/l10n.dart';

/// 衣物拍照与上传（FR-02）：相机或相册，单张或批量；上传前校验格式与大小。
class UploadScreen extends StatefulWidget {
  const UploadScreen({super.key});

  @override
  State<UploadScreen> createState() => _UploadScreenState();
}

class _UploadScreenState extends State<UploadScreen> {
  final List<PickedImage> _picked = [];
  String? _category;
  bool _uploading = false;
  List<({String name, int clothesId, int jobId})>? _accepted;
  List<String> _rejected = [];

  Future<void> _pick(bool camera) async {
    try {
      final imgs = await pickImages(camera: camera);
      if (!mounted || imgs.isEmpty) return;
      setState(() => _picked.addAll(imgs));
      final bad = imgs.where((i) => validateImage(i) != null).length;
      if (bad > 0) showMessage(context, tr('{n} 张图片未通过校验，将不会上传', {'n': bad}), error: true);
    } catch (e) {
      if (mounted) showMessage(context, camera ? tr('无法打开相机，请检查权限设置') : tr('无法打开相册，请检查权限设置'), error: true);
    }
  }

  Future<void> _upload() async {
    final valid = _picked.where((i) => validateImage(i) == null).toList();
    if (valid.isEmpty) return;
    setState(() => _uploading = true);
    final state = context.read<AppState>();
    try {
      final res = await state.api.upload(valid, category: _category);
      setState(() {
        _accepted = [
          for (final a in res.accepted)
            (name: (a['filename'] as String?) ?? tr('图片'), clothesId: a['clothes_id'] as int, jobId: a['job_id'] as int)
        ];
        _rejected = [for (final r in res.rejected) '${r['filename']}：${r['error']}'];
      });
      state.wardrobeChanged();
    } on ApiException catch (e) {
      if (mounted) {
        showMessage(context, e.message, error: true);
      }
    } finally {
      if (mounted) setState(() => _uploading = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final accepted = _accepted;
    return PopScope(
      canPop: !_uploading,
      onPopInvokedWithResult: (didPop, _) {},
      child: Scaffold(
        appBar: AppBar(
          title: Text(accepted == null ? tr('添加衣物') : tr('处理进度')),
          leading: IconButton(
            icon: const Icon(Icons.close),
            onPressed: _uploading ? null : () => Navigator.pop(context, accepted != null),
          ),
        ),
        body: accepted == null ? _pickView() : _progressView(accepted),
      ),
    );
  }

  Widget _pickView() {
    final cs = Theme.of(context).colorScheme;
    final validCount = _picked.where((i) => validateImage(i) == null).length;
    return Column(children: [
      Expanded(
        child: ListView(padding: const EdgeInsets.all(16), children: [
          Row(children: [
            Expanded(
              child: _bigButton(Icons.photo_camera_outlined, tr('拍照'), () => _pick(true)),
            ),
            const SizedBox(width: 12),
            Expanded(
              child: _bigButton(Icons.photo_library_outlined, tr('从相册选择\n（可多选）'), () => _pick(false)),
            ),
          ]),
          const SizedBox(height: 12),
          Card(
            color: cs.secondaryContainer.withValues(alpha: 0.5),
            elevation: 0,
            child: Padding(
              padding: EdgeInsets.all(12),
              child: Text(tr('拍摄建议：衣物平铺或挂起，完整入镜，背景尽量简洁，光线充足。系统会自动去背景、判定画质、必要时增强，并识别类别、颜色与季节。'),
                  style: TextStyle(fontSize: 13)),
            ),
          ),
          if (_picked.isNotEmpty) ...[
            const SizedBox(height: 16),
            Text(tr('已选 {n} 张', {'n': _picked.length}), style: Theme.of(context).textTheme.titleSmall),
            const SizedBox(height: 8),
            GridView.count(
              crossAxisCount: (MediaQuery.sizeOf(context).width / 130).floor().clamp(3, 8),
              shrinkWrap: true,
              physics: const NeverScrollableScrollPhysics(),
              mainAxisSpacing: 8,
              crossAxisSpacing: 8,
              children: [
                for (var i = 0; i < _picked.length; i++) _thumb(i),
              ],
            ),
            const SizedBox(height: 16),
            DropdownButtonFormField<String?>(
              initialValue: _category,
              decoration: InputDecoration(
                labelText: tr('类别（可选）'),
                helperText: tr('已知类别可直接指定；不填则由系统自动识别'),
                border: OutlineInputBorder(),
              ),
              items: [
                DropdownMenuItem(value: null, child: Text(tr('自动识别'))),
                for (final e in categories.entries) DropdownMenuItem(value: e.key, child: Text(e.value)),
              ],
              onChanged: (v) => setState(() => _category = v),
            ),
          ],
        ]),
      ),
      SafeArea(
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: SizedBox(
            width: double.infinity,
            child: FilledButton.icon(
              onPressed: validCount == 0 || _uploading ? null : _upload,
              icon: _uploading
                  ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2))
                  : const Icon(Icons.cloud_upload_outlined),
              label: Padding(
                padding: const EdgeInsets.symmetric(vertical: 12),
                child: Text(_uploading ? tr('上传中…') : tr('上传 {n} 张', {'n': validCount})),
              ),
            ),
          ),
        ),
      ),
    ]);
  }

  Widget _bigButton(IconData icon, String label, VoidCallback onTap) => OutlinedButton(
        style: OutlinedButton.styleFrom(
          padding: const EdgeInsets.symmetric(vertical: 24),
          shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16)),
        ),
        onPressed: _uploading ? null : onTap,
        child: Column(children: [Icon(icon, size: 36), const SizedBox(height: 8), Text(label, textAlign: TextAlign.center)]),
      );

  Widget _thumb(int i) {
    final img = _picked[i];
    final err = validateImage(img);
    return Stack(fit: StackFit.expand, children: [
      ClipRRect(
        borderRadius: BorderRadius.circular(10),
        child: err == null
            ? Image.memory(img.bytes, fit: BoxFit.cover)
            : Container(color: Colors.grey.shade300, child: const Icon(Icons.broken_image_outlined)),
      ),
      if (err != null)
        Positioned(
          left: 0, right: 0, bottom: 0,
          child: Container(
            color: Colors.red.withValues(alpha: 0.85),
            padding: const EdgeInsets.all(2),
            child: Text(err, style: const TextStyle(color: Colors.white, fontSize: 10), maxLines: 2),
          ),
        ),
      Positioned(
        right: 2, top: 2,
        child: IconButton.filledTonal(
          visualDensity: VisualDensity.compact,
          iconSize: 16,
          icon: const Icon(Icons.close),
          onPressed: _uploading ? null : () => setState(() => _picked.removeAt(i)),
        ),
      ),
    ]);
  }

  Widget _progressView(List<({String name, int clothesId, int jobId})> accepted) {
    return ListView(padding: const EdgeInsets.all(16), children: [
      Text(tr('已提交 {n} 张，按顺序排队处理。可以离开此页面，处理会在后台继续。', {'n': accepted.length}),
          style: TextStyle(color: Theme.of(context).colorScheme.outline)),
      const SizedBox(height: 12),
      for (final a in accepted)
        Card(
          child: ExpansionTile(
            initiallyExpanded: accepted.length == 1,
            title: Text(a.name, maxLines: 1, overflow: TextOverflow.ellipsis),
            subtitle: JobProgress(jobId: a.jobId, dense: true),
            childrenPadding: const EdgeInsets.fromLTRB(16, 0, 16, 12),
            children: [
              JobProgress(jobId: a.jobId),
              Align(
                alignment: Alignment.centerRight,
                child: TextButton(
                  onPressed: () => Navigator.push(
                      context, MaterialPageRoute(builder: (_) => ClothesDetailScreen(clothesId: a.clothesId))),
                  child: Text(tr('查看衣物')),
                ),
              ),
            ],
          ),
        ),
      for (final r in _rejected)
        Card(
          color: Theme.of(context).colorScheme.errorContainer,
          child: ListTile(leading: const Icon(Icons.error_outline), title: Text(r)),
        ),
      const SizedBox(height: 12),
      FilledButton.tonal(
        onPressed: () => setState(() {
          _accepted = null;
          _picked.clear();
          _rejected = [];
        }),
        child: Text(tr('继续添加')),
      ),
    ]);
  }
}
