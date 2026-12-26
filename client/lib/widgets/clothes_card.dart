import 'package:material_ui/material_ui.dart';

import '../api/models.dart';
import '../state/labels.dart';
import 'auth_image.dart';
import '../l10n/l10n.dart';
import '../theme.dart';

class ClothesCard extends StatelessWidget {
  const ClothesCard({super.key, required this.item, this.onTap, this.selected = false, this.compact = false});
  final Clothes item;
  final VoidCallback? onTap;
  final bool selected;
  final bool compact;

  @override
  Widget build(BuildContext context) {
    final cs = Theme.of(context).colorScheme;
    final (qText, qColor, qIcon) = qualityLabel(item.qualityStatus);
    return Card(
      clipBehavior: Clip.antiAlias,
      elevation: 0,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(Dream.radius),
        side: BorderSide(color: selected ? cs.primary : Dream.ink, width: selected ? 3 : 2),
      ),
      child: InkWell(
        onTap: onTap,
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Expanded(
            child: Stack(fit: StackFit.expand, children: [
              AuthImage(item.displayImage, fit: BoxFit.contain, background: Dream.tile),
              if (item.isProcessing)
                Container(
                  color: Colors.black.withValues(alpha: 0.35),
                  child: Center(
                    child: Column(mainAxisSize: MainAxisSize.min, children: [
                      SizedBox(width: 22, height: 22, child: CircularProgressIndicator(strokeWidth: 2.5, color: Colors.white)),
                      SizedBox(height: 6),
                      Text(tr('处理中…'), style: TextStyle(color: Colors.white, fontSize: 12)),
                    ]),
                  ),
                ),
              if (!compact && !item.isProcessing && item.qualityStatus != 'pass')
                Positioned(left: 6, top: 6, child: _Badge(icon: qIcon, color: qColor, tooltip: qText)),
              if (!compact && item.pendingFields.isNotEmpty && !item.isProcessing)
                Positioned(right: 6, top: 6, child: _Badge(icon: Icons.help_outline, color: Dream.violet, tooltip: tr('有待确认的标签'))),
              if (item.favorite)
                const Positioned(right: 6, bottom: 6, child: Icon(Icons.favorite, color: Color(0xFFE0479E), size: 18)),
              if (selected)
                Positioned(left: 6, bottom: 6, child: Icon(Icons.check_circle, color: cs.primary)),
            ]),
          ),
          if (!compact)
            Padding(
              padding: const EdgeInsets.fromLTRB(14, 10, 14, 12),
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text(item.name.isEmpty ? categoryName(item.category) : item.name,
                    maxLines: 1, overflow: TextOverflow.ellipsis, style: const TextStyle(fontWeight: FontWeight.w700, color: Dream.ink)),
                const SizedBox(height: 2),
                Row(children: [
                  Container(
                    width: 10,
                    height: 10,
                    decoration: BoxDecoration(
                      color: colorSwatch(item.color, item.colorHex),
                      shape: BoxShape.circle,
                      border: Border.all(color: cs.outlineVariant),
                    ),
                  ),
                  const SizedBox(width: 4),
                  Expanded(
                    child: Text('${categoryName(item.category)} · ${seasonName(item.season)}',
                        maxLines: 1, overflow: TextOverflow.ellipsis, style: TextStyle(fontSize: 12, color: cs.outline)),
                  ),
                  Text(tr('{n}次', {'n': item.wearCount}), style: TextStyle(fontSize: 12, color: cs.outline)),
                ]),
              ]),
            ),
        ]),
      ),
    );
  }
}

class _Badge extends StatelessWidget {
  const _Badge({required this.icon, required this.color, required this.tooltip});
  final IconData icon;
  final Color color;
  final String tooltip;

  @override
  Widget build(BuildContext context) => Tooltip(
        message: tooltip,
        child: Container(
          padding: const EdgeInsets.all(3),
          decoration: BoxDecoration(color: Colors.white.withValues(alpha: 0.92), shape: BoxShape.circle),
          child: Icon(icon, size: 16, color: color),
        ),
      );
}
