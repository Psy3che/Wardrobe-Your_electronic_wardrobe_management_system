import 'dart:async';

import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../api/api_client.dart';
import '../api/models.dart';
import '../state/app_state.dart';
import '../state/labels.dart';
import '../l10n/l10n.dart';

/// 轮询任务状态，按步骤展示进度（6.1：前端按步骤展示进度与状态）。
class JobProgress extends StatefulWidget {
  const JobProgress({super.key, required this.jobId, this.onDone, this.dense = false});
  final int jobId;
  final void Function(Job job)? onDone;
  final bool dense;

  @override
  State<JobProgress> createState() => _JobProgressState();
}

class _JobProgressState extends State<JobProgress> {
  Job? _job;
  String? _error;
  Timer? _timer;

  @override
  void initState() {
    super.initState();
    _poll();
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  Future<void> _poll() async {
    try {
      final job = await context.read<AppState>().api.getJob(widget.jobId);
      if (!mounted) return;
      setState(() {
        _job = job;
        _error = null;
      });
      if (job.done) {
        widget.onDone?.call(job);
        return;
      }
    } on ApiException catch (e) {
      if (!mounted) return;
      setState(() => _error = e.isNetwork ? tr('网络不稳定，正在重试…') : e.message);
      if (!e.isNetwork) return;
    }
    _timer = Timer(const Duration(milliseconds: 1200), _poll);
  }

  @override
  Widget build(BuildContext context) {
    final job = _job;
    final cs = Theme.of(context).colorScheme;
    if (job == null) {
      return Row(children: [
        const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2)),
        const SizedBox(width: 8),
        Text(_error ?? tr('排队中…')),
      ]);
    }
    final stages = job.stageResults.keys.isEmpty ? <String>[] : stageNames.keys.toList();
    final planned = job.stageResults.containsKey('segmentation') || job.status != 'succeeded'
        ? stages
        : stages.where((s) => job.stageResults.containsKey(s)).toList();
    if (widget.dense) {
      final text = switch (job.status) {
        'queued' => tr('排队中'),
        'running' => '${stageNames[job.stage] ?? job.stage}…',
        'succeeded' => job.error == null ? tr('处理完成') : tr('完成（{e}）', {'e': job.error}),
        _ => tr('失败：{e}', {'e': job.error ?? ''}),
      };
      return Row(children: [
        if (!job.done) const SizedBox(width: 14, height: 14, child: CircularProgressIndicator(strokeWidth: 2)),
        if (job.done) Icon(job.status == 'succeeded' ? Icons.check_circle : Icons.error, size: 16,
            color: job.status == 'succeeded' ? Colors.green : cs.error),
        const SizedBox(width: 6),
        Expanded(child: Text(text, style: const TextStyle(fontSize: 13), overflow: TextOverflow.ellipsis)),
      ]);
    }
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      for (final s in (planned.isEmpty ? stageNames.keys.toList() : planned))
        Padding(
          padding: const EdgeInsets.symmetric(vertical: 3),
          child: Row(children: [
            _icon(job, s, cs),
            const SizedBox(width: 8),
            Text(stageNames[s]!),
            const Spacer(),
            if (job.stageResults[s] is Map && job.stageResults[s]['duration_ms'] != null)
              Text('${job.stageResults[s]['duration_ms']} ms', style: TextStyle(fontSize: 12, color: cs.outline)),
          ]),
        ),
      if (job.status == 'failed')
        Padding(
          padding: const EdgeInsets.only(top: 6),
          child: Text(job.error ?? tr('处理失败'), style: TextStyle(color: cs.error)),
        ),
    ]);
  }

  Widget _icon(Job job, String stage, ColorScheme cs) {
    final r = job.stageResults[stage];
    if (r is Map) {
      if (r['status'] == 'failed') return Icon(Icons.error_outline, size: 18, color: cs.error);
      if (r['skipped'] != null) return Icon(Icons.remove_circle_outline, size: 18, color: cs.outline);
      return const Icon(Icons.check_circle, size: 18, color: Colors.green);
    }
    if (job.stage == stage && !job.done) {
      return const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2));
    }
    return Icon(Icons.radio_button_unchecked, size: 18, color: cs.outlineVariant);
  }
}
