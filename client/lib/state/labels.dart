import 'package:material_ui/material_ui.dart';

import '../l10n/l10n.dart';

/// 标签词表（键与后端 app/vocab.py 一致）。显示名称按当前语言取，所以都是 getter。
Map<String, String> get categories => {
      'top': tr('上衣'),
      'pants': tr('裤装'),
      'skirt': tr('裙装'),
      'outerwear': tr('外套'),
      'dress': tr('连衣裙'),
      'shoes': tr('鞋履'),
      'bag': tr('包袋'),
      'accessory': tr('配饰'),
    };

Map<String, String> get seasons =>
    {'spring': tr('春'), 'summer': tr('夏'), 'autumn': tr('秋'), 'winter': tr('冬'), 'all': tr('四季')};

const _colorValues = <String, (String, Color)>{
  'black': ('黑色', Color(0xFF191919)),
  'white': ('白色', Color(0xFFF5F5F2)),
  'gray': ('灰色', Color(0xFF8C8C8C)),
  'beige': ('米色', Color(0xFFE1CDAA)),
  'khaki': ('卡其色', Color(0xFFBEA578)),
  'brown': ('棕色', Color(0xFF785032)),
  'red': ('红色', Color(0xFFC8232D)),
  'burgundy': ('酒红色', Color(0xFF78192D)),
  'pink': ('粉色', Color(0xFFF0A0B4)),
  'orange': ('橙色', Color(0xFFF08228)),
  'yellow': ('黄色', Color(0xFFF0D23C)),
  'green': ('绿色', Color(0xFF3C9646)),
  'olive': ('军绿色', Color(0xFF6E733C)),
  'blue': ('蓝色', Color(0xFF2864C8)),
  'navy': ('藏青色', Color(0xFF1E2850)),
  'lightblue': ('浅蓝色', Color(0xFF96BEE6)),
  'purple': ('紫色', Color(0xFF783CA0)),
};

Map<String, (String, Color)> get colors => {for (final e in _colorValues.entries) e.key: (tr(e.value.$1), e.value.$2)};

Map<String, String> get fieldNames => {'category': tr('类别'), 'color': tr('颜色'), 'season': tr('季节')};

String categoryName(String? k) => categories[k] ?? tr('未分类');
String seasonName(String? k) => seasons[k] ?? tr('未知');
String colorName(String? k) => colors[k]?.$1 ?? tr('未知');
Color colorSwatch(String? k, [String? hex]) {
  if (hex != null && hex.length == 7) {
    final v = int.tryParse(hex.substring(1), radix: 16);
    if (v != null) return Color(0xFF000000 | v);
  }
  return _colorValues[k]?.$2 ?? Colors.grey;
}

/// 质量分流状态（FR-04）。
(String, Color, IconData) qualityLabel(String status) => switch (status) {
      'pass' => (tr('质量达标'), Colors.green, Icons.check_circle_outline),
      'enhance' => (tr('已建议增强'), Colors.orange, Icons.auto_fix_high),
      'recapture' => (tr('建议重拍'), Colors.red, Icons.camera_alt_outlined),
      _ => (tr('待判定'), Colors.grey, Icons.hourglass_empty),
    };

/// 图像生成方式说明（6.4：必须如实告知，不得把未增强图标为已优化）。
String enhancementLabel(String? mode, [String? quality]) => switch (mode) {
      'none' when quality == 'pass' => tr('质量达标，无需增强（显示分割结果）'),
      'none' when quality == 'recapture' => tr('未增强（建议重拍，不对残缺图做修复）'),
      'full' => tr('已增强（基础增强 + 蒙版内局部复原）'),
      'basic' => tr('已增强（去噪 / 光照均衡 / 锐化）'),
      'basic_fallback' => tr('基础增强（局部复原未通过校验，已回退）'),
      'none' => tr('未增强（显示原始分割结果）'),
      _ => tr('处理中'),
    };

String segmentationLabel(String? m) {
  if (m == null) return tr('处理中');
  final manual = m.endsWith('+box') ? tr('，手动框选') : '';
  final base = m.replaceAll('+box', '');
  final name = switch (base) {
    'sam' => tr('SAM 提示式分割'),
    'rembg' => tr('U²-Net 显著性分割'),
    'grabcut' => tr('传统方法（颜色+边缘+GrabCut）'),
    'none' => tr('自动分割不可用'),
    'outfit' => tr('从穿搭照拆分（服装解析）'),
    'flatlay' => tr('从平铺图拆分'),
    _ => base,
  };
  return '$name$manual';
}

Map<String, String> get stageNames => {
      'validate': tr('接收与校验'),
      'quality': tr('质量判定'),
      'segmentation': tr('衣物分割'),
      'enhancement': tr('增强修复'),
      'recognition': tr('属性识别'),
      'persist': tr('落库建档'),
    };
