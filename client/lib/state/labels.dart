import 'package:material_ui/material_ui.dart';

/// 标签词表（与后端 app/vocab.py 一致）。
const categories = <String, String>{
  'top': '上衣',
  'pants': '裤装',
  'skirt': '裙装',
  'outerwear': '外套',
  'dress': '连衣裙',
  'shoes': '鞋履',
  'bag': '包袋',
  'accessory': '配饰',
};

const seasons = <String, String>{'spring': '春', 'summer': '夏', 'autumn': '秋', 'winter': '冬', 'all': '四季'};

const colors = <String, (String, Color)>{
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

const fieldNames = {'category': '类别', 'color': '颜色', 'season': '季节'};

String categoryName(String? k) => categories[k] ?? '未分类';
String seasonName(String? k) => seasons[k] ?? '未知';
String colorName(String? k) => colors[k]?.$1 ?? '未知';
Color colorSwatch(String? k, [String? hex]) {
  if (hex != null && hex.length == 7) {
    final v = int.tryParse(hex.substring(1), radix: 16);
    if (v != null) return Color(0xFF000000 | v);
  }
  return colors[k]?.$2 ?? Colors.grey;
}

/// 质量分流状态（FR-04）。
(String, Color, IconData) qualityLabel(String status) => switch (status) {
      'pass' => ('质量达标', Colors.green, Icons.check_circle_outline),
      'enhance' => ('已建议增强', Colors.orange, Icons.auto_fix_high),
      'recapture' => ('建议重拍', Colors.red, Icons.camera_alt_outlined),
      _ => ('待判定', Colors.grey, Icons.hourglass_empty),
    };

/// 图像生成方式说明（6.4：必须如实告知，不得把未增强图标为已优化）。
String enhancementLabel(String? mode, [String? quality]) => switch (mode) {
      'none' when quality == 'pass' => '质量达标，无需增强（显示分割结果）',
      'none' when quality == 'recapture' => '未增强（建议重拍，不对残缺图做修复）',
      'full' => '已增强（基础增强 + 蒙版内局部复原）',
      'basic' => '已增强（去噪 / 光照均衡 / 锐化）',
      'basic_fallback' => '基础增强（局部复原未通过校验，已回退）',
      'none' => '未增强（显示原始分割结果）',
      _ => '处理中',
    };

String segmentationLabel(String? m) {
  if (m == null) return '处理中';
  final manual = m.endsWith('+box') ? '，手动框选' : '';
  final base = m.replaceAll('+box', '');
  final name = switch (base) {
    'sam' => 'SAM 提示式分割',
    'rembg' => 'U²-Net 显著性分割',
    'grabcut' => '传统方法（颜色+边缘+GrabCut）',
    'none' => '自动分割不可用',
    _ => base,
  };
  return '$name$manual';
}

const stageNames = {
  'validate': '接收与校验',
  'quality': '质量判定',
  'segmentation': '衣物分割',
  'enhancement': '增强修复',
  'recognition': '属性识别',
  'persist': '落库建档',
};
