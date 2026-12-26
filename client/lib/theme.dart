import 'dart:math' as math;

import 'package:material_ui/material_ui.dart';

/// 「蝴蝶梦」主题（设计方案 25）：淡紫底、深紫粗描边、大圆角、胶囊按钮、蝴蝶与星星装饰。
class Dream {
  static const bg = Color(0xFFEAE4FF);
  static const ink = Color(0xFF2A1650);
  static const muted = Color(0xFF5D4A8A);
  static const card = Color(0xFFFFFFFF);
  static const tile = Color(0xFFF4F0FF);
  static const lavender = Color(0xFFA98BFF);
  static const violet = Color(0xFF5B2FD0);
  static const sky = Color(0xFFB9E2FF);
  static const blush = Color(0xFFFFB8E1);
  static const butter = Color(0xFFFFD9A8);
  static const border = BorderSide(color: ink, width: 2);
  static const radius = 24.0;

  /// 标题用 Unbounded 粗体；中文字符回退到系统字体（苹方 / 思源黑体）。
  static TextStyle display(double size, {Color color = ink}) => TextStyle(
    fontFamily: 'Unbounded',
    fontSize: size,
    fontWeight: FontWeight.w800,
    fontVariations: const [FontVariation('wght', 800)],
    letterSpacing: -0.4,
    height: 1.15,
    color: color,
  );

  /// 带描边的圆角卡片外形。
  static ShapeBorder cardShape([double r = radius]) => RoundedRectangleBorder(
    borderRadius: BorderRadius.circular(r),
    side: border,
  );
}

ThemeData buildDreamTheme() {
  const cs = ColorScheme(
    brightness: Brightness.light,
    primary: Dream.violet,
    onPrimary: Colors.white,
    primaryContainer: Dream.lavender,
    onPrimaryContainer: Dream.ink,
    secondary: Dream.lavender,
    onSecondary: Dream.ink,
    secondaryContainer: Color(0xFFDCD2FF),
    onSecondaryContainer: Dream.ink,
    tertiary: Color(0xFFC2367F),
    onTertiary: Colors.white,
    tertiaryContainer: Dream.blush,
    onTertiaryContainer: Dream.ink,
    error: Color(0xFFC0264B),
    onError: Colors.white,
    errorContainer: Color(0xFFFFD9E0),
    onErrorContainer: Color(0xFF5C0A1F),
    surface: Dream.card,
    onSurface: Dream.ink,
    onSurfaceVariant: Dream.muted,
    surfaceContainerLowest: Colors.white,
    surfaceContainerLow: Dream.tile,
    surfaceContainer: Dream.tile,
    surfaceContainerHigh: Color(0xFFEDE7FF),
    surfaceContainerHighest: Color(0xFFE4DCFF),
    outline: Dream.muted,
    outlineVariant: Color(0xFFCFC4F2),
    inverseSurface: Dream.ink,
    onInverseSurface: Colors.white,
    inversePrimary: Dream.lavender,
    shadow: Colors.black,
    scrim: Colors.black,
  );
  final stadium = const StadiumBorder(side: Dream.border);
  final base = ThemeData(colorScheme: cs, useMaterial3: true);
  final text = base.textTheme
      .apply(bodyColor: Dream.ink, displayColor: Dream.ink)
      .copyWith(
        headlineLarge: Dream.display(32),
        headlineMedium: Dream.display(28),
        headlineSmall: Dream.display(22),
        titleLarge: Dream.display(20),
      );
  return base.copyWith(
    scaffoldBackgroundColor: Dream.bg,
    textTheme: text,
    appBarTheme: AppBarTheme(
      backgroundColor: Dream.bg,
      surfaceTintColor: Colors.transparent,
      foregroundColor: Dream.ink,
      elevation: 0,
      scrolledUnderElevation: 0,
      centerTitle: false,
      titleTextStyle: Dream.display(20),
    ),
    cardTheme: CardThemeData(
      color: Dream.card,
      elevation: 0,
      surfaceTintColor: Colors.transparent,
      shape: Dream.cardShape(),
      margin: EdgeInsets.zero,
    ),
    chipTheme: ChipThemeData(
      shape: const StadiumBorder(),
      side: Dream.border,
      backgroundColor: Dream.card,
      selectedColor: Dream.ink,
      checkmarkColor: Colors.white,
      labelStyle: const TextStyle(color: Dream.ink),
      secondaryLabelStyle: const TextStyle(color: Colors.white),
      showCheckmark: false,
    ),
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(
        backgroundColor: Dream.lavender,
        foregroundColor: Dream.ink,
        disabledBackgroundColor: const Color(0xFFDCD2FF),
        shape: stadium,
        textStyle: const TextStyle(fontWeight: FontWeight.w700, fontSize: 15),
        padding: const EdgeInsets.symmetric(horizontal: 22, vertical: 14),
      ),
    ),
    outlinedButtonTheme: OutlinedButtonThemeData(
      style: OutlinedButton.styleFrom(
        foregroundColor: Dream.ink,
        backgroundColor: Dream.card,
        side: Dream.border,
        shape: const StadiumBorder(),
        textStyle: const TextStyle(fontWeight: FontWeight.w600),
        padding: const EdgeInsets.symmetric(horizontal: 18, vertical: 12),
      ),
    ),
    textButtonTheme: TextButtonThemeData(
      style: TextButton.styleFrom(
        foregroundColor: Dream.violet,
        textStyle: const TextStyle(fontWeight: FontWeight.w600),
      ),
    ),
    floatingActionButtonTheme: const FloatingActionButtonThemeData(
      backgroundColor: Dream.ink,
      foregroundColor: Colors.white,
      elevation: 0,
      highlightElevation: 0,
      shape: StadiumBorder(),
      extendedTextStyle: TextStyle(fontWeight: FontWeight.w700),
    ),
    inputDecorationTheme: InputDecorationTheme(
      filled: true,
      fillColor: Dream.card,
      labelStyle: const TextStyle(color: Dream.muted),
      border: OutlineInputBorder(
        borderRadius: BorderRadius.circular(18),
        borderSide: Dream.border,
      ),
      enabledBorder: OutlineInputBorder(
        borderRadius: BorderRadius.circular(18),
        borderSide: Dream.border,
      ),
      focusedBorder: OutlineInputBorder(
        borderRadius: BorderRadius.circular(18),
        borderSide: const BorderSide(color: Dream.violet, width: 2.5),
      ),
    ),
    searchBarTheme: SearchBarThemeData(
      backgroundColor: const WidgetStatePropertyAll(Dream.card),
      elevation: const WidgetStatePropertyAll(0),
      side: const WidgetStatePropertyAll(Dream.border),
      shape: const WidgetStatePropertyAll(StadiumBorder()),
      hintStyle: const WidgetStatePropertyAll(TextStyle(color: Dream.muted)),
    ),
    navigationBarTheme: NavigationBarThemeData(
      backgroundColor: Dream.card,
      surfaceTintColor: Colors.transparent,
      indicatorColor: const Color(0xFFDCD2FF),
      elevation: 0,
      labelTextStyle: WidgetStateProperty.resolveWith(
        (s) => TextStyle(
          fontSize: 12,
          fontWeight: s.contains(WidgetState.selected)
              ? FontWeight.w700
              : FontWeight.w500,
          color: s.contains(WidgetState.selected) ? Dream.violet : Dream.muted,
        ),
      ),
      iconTheme: WidgetStateProperty.resolveWith(
        (s) => IconThemeData(
          color: s.contains(WidgetState.selected) ? Dream.violet : Dream.muted,
        ),
      ),
    ),
    navigationRailTheme: const NavigationRailThemeData(
      backgroundColor: Dream.card,
      indicatorColor: Color(0xFFDCD2FF),
      selectedIconTheme: IconThemeData(color: Dream.violet),
      unselectedIconTheme: IconThemeData(color: Dream.muted),
      selectedLabelTextStyle: TextStyle(
        color: Dream.violet,
        fontWeight: FontWeight.w700,
      ),
      unselectedLabelTextStyle: TextStyle(color: Dream.muted),
    ),
    dividerTheme: const DividerThemeData(
      color: Color(0xFFCFC4F2),
      thickness: 1,
    ),
    dialogTheme: DialogThemeData(
      backgroundColor: Dream.card,
      surfaceTintColor: Colors.transparent,
      shape: Dream.cardShape(28),
      titleTextStyle: Dream.display(18),
    ),
    bottomSheetTheme: const BottomSheetThemeData(
      backgroundColor: Dream.card,
      surfaceTintColor: Colors.transparent,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(28)),
        side: Dream.border,
      ),
    ),
    snackBarTheme: SnackBarThemeData(
      backgroundColor: Dream.ink,
      contentTextStyle: const TextStyle(color: Colors.white),
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16)),
    ),
    segmentedButtonTheme: SegmentedButtonThemeData(
      style: SegmentedButton.styleFrom(
        side: Dream.border,
        selectedBackgroundColor: Dream.ink,
        selectedForegroundColor: Colors.white,
        foregroundColor: Dream.ink,
        backgroundColor: Dream.card,
      ),
    ),
    switchTheme: SwitchThemeData(
      trackColor: WidgetStateProperty.resolveWith(
        (s) => s.contains(WidgetState.selected) ? Dream.violet : Dream.card,
      ),
      trackOutlineColor: const WidgetStatePropertyAll(Dream.ink),
      thumbColor: WidgetStateProperty.resolveWith(
        (s) => s.contains(WidgetState.selected) ? Colors.white : Dream.ink,
      ),
    ),
    listTileTheme: const ListTileThemeData(iconColor: Dream.ink),
    progressIndicatorTheme: const ProgressIndicatorThemeData(
      color: Dream.violet,
    ),
  );
}

/// 蝴蝶装饰（与设计稿同一造型）。
class Butterfly extends StatelessWidget {
  const Butterfly({super.key, this.size = 64});
  final double size;

  @override
  Widget build(BuildContext context) => ExcludeSemantics(
    child: CustomPaint(size: Size.square(size), painter: _ButterflyPainter()),
  );
}

class _ButterflyPainter extends CustomPainter {
  @override
  void paint(Canvas canvas, Size size) {
    canvas.scale(size.width / 48);
    final stroke = Paint()
      ..color = Dream.ink
      ..style = PaintingStyle.stroke
      ..strokeWidth = 1.5
      ..strokeJoin = StrokeJoin.round;
    void wing(Path p, Color c) {
      canvas.drawPath(p, Paint()..color = c);
      canvas.drawPath(p, stroke);
    }

    wing(
      Path()
        ..moveTo(24, 24)
        ..cubicTo(14, 6, 2, 8, 4, 18)
        ..cubicTo(5, 26, 16, 26, 24, 24),
      Dream.sky,
    );
    wing(
      Path()
        ..moveTo(24, 24)
        ..cubicTo(34, 6, 46, 8, 44, 18)
        ..cubicTo(43, 26, 32, 26, 24, 24),
      Dream.sky,
    );
    wing(
      Path()
        ..moveTo(24, 24)
        ..cubicTo(16, 30, 8, 40, 14, 42)
        ..cubicTo(19, 43, 22, 34, 24, 24),
      Dream.blush,
    );
    wing(
      Path()
        ..moveTo(24, 24)
        ..cubicTo(32, 30, 40, 40, 34, 42)
        ..cubicTo(29, 43, 26, 34, 24, 24),
      Dream.blush,
    );
    canvas.drawLine(
      const Offset(24, 14),
      const Offset(24, 34),
      stroke..strokeWidth = 2,
    );
  }

  @override
  bool shouldRepaint(covariant CustomPainter oldDelegate) => false;
}

/// 四角星装饰。
class Sparkle extends StatelessWidget {
  const Sparkle({super.key, this.size = 18, this.color = Dream.lavender});
  final double size;
  final Color color;

  @override
  Widget build(BuildContext context) => ExcludeSemantics(
    child: CustomPaint(
      size: Size.square(size),
      painter: _SparklePainter(color),
    ),
  );
}

class _SparklePainter extends CustomPainter {
  _SparklePainter(this.color);
  final Color color;

  @override
  void paint(Canvas canvas, Size size) {
    final s = size.width / 24;
    final p = Path()
      ..moveTo(12 * s, 1 * s)
      ..lineTo(14 * s, 10 * s)
      ..lineTo(23 * s, 12 * s)
      ..lineTo(14 * s, 14 * s)
      ..lineTo(12 * s, 23 * s)
      ..lineTo(10 * s, 14 * s)
      ..lineTo(1 * s, 12 * s)
      ..lineTo(10 * s, 10 * s)
      ..close();
    canvas.drawPath(p, Paint()..color = color);
    canvas.drawPath(
      p,
      Paint()
        ..color = Dream.ink
        ..style = PaintingStyle.stroke
        ..strokeWidth = math.max(1, s),
    );
  }

  @override
  bool shouldRepaint(covariant _SparklePainter old) => old.color != color;
}

/// 页面顶部的大标题：小号大写引语 + Unbounded 粗体标题 + 副标题，右侧蝴蝶与星星。
class DreamHeader extends StatelessWidget {
  const DreamHeader({
    super.key,
    required this.kicker,
    required this.title,
    this.subtitle,
    this.trailing,
  });
  final String kicker;
  final String title;
  final String? subtitle;
  final Widget? trailing;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.fromLTRB(20, 8, 12, 4),
    child: Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Expanded(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                '* $kicker *',
                style: const TextStyle(
                  fontSize: 11,
                  letterSpacing: 2.4,
                  fontWeight: FontWeight.w700,
                  color: Dream.muted,
                ),
              ),
              const SizedBox(height: 6),
              Text(title, style: Dream.display(32)),
              if (subtitle != null) ...[
                const SizedBox(height: 4),
                Text(
                  subtitle!,
                  style: const TextStyle(fontSize: 13, color: Dream.muted),
                ),
              ],
            ],
          ),
        ),
        SizedBox(
          width: 86,
          height: 84,
          child: Stack(
            children: [
              const Positioned(right: 4, top: 0, child: Butterfly(size: 62)),
              const Positioned(left: 0, bottom: 0, child: Sparkle(size: 16)),
              if (trailing != null)
                Positioned(right: 0, bottom: 0, child: trailing!),
            ],
          ),
        ),
      ],
    ),
  );
}

/// 设计稿里的 AI 入口横幅：薰衣草紫胶囊、粗描边。
class DreamBanner extends StatelessWidget {
  const DreamBanner({
    super.key,
    required this.icon,
    required this.title,
    required this.subtitle,
    required this.onTap,
  });
  final IconData icon;
  final String title;
  final String subtitle;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) => Material(
    color: Dream.lavender,
    shape: Dream.cardShape(999),
    clipBehavior: Clip.antiAlias,
    child: InkWell(
      onTap: onTap,
      child: Padding(
        padding: const EdgeInsets.fromLTRB(20, 14, 16, 14),
        child: Row(
          children: [
            Icon(icon, color: Dream.ink),
            const SizedBox(width: 14),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    title,
                    style: const TextStyle(
                      fontWeight: FontWeight.w800,
                      fontSize: 15,
                      color: Dream.ink,
                    ),
                  ),
                  const SizedBox(height: 2),
                  Text(
                    subtitle,
                    style: const TextStyle(fontSize: 12, color: Dream.ink),
                  ),
                ],
              ),
            ),
            const Icon(Icons.chevron_right, color: Dream.ink),
          ],
        ),
      ),
    ),
  );
}

/// 设计稿里的胶囊分类按钮：选中为深紫底白字，未选中为白底深紫描边。
class DreamPill extends StatelessWidget {
  const DreamPill({
    super.key,
    required this.label,
    required this.selected,
    required this.onTap,
  });
  final String label;
  final bool selected;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) => Semantics(
    button: true,
    selected: selected,
    child: Material(
      color: selected ? Dream.ink : Dream.card,
      shape: const StadiumBorder(side: Dream.border),
      clipBehavior: Clip.antiAlias,
      child: InkWell(
        onTap: onTap,
        child: ConstrainedBox(
          constraints: const BoxConstraints(minWidth: 56, minHeight: 40),
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: 16),
            child: Center(
              widthFactor: 1,
              child: Text(
                label,
                maxLines: 1,
                softWrap: false,
                style: TextStyle(
                  fontSize: 14,
                  fontWeight: FontWeight.w600,
                  color: selected ? Colors.white : Dream.ink,
                ),
              ),
            ),
          ),
        ),
      ),
    ),
  );
}

/// 小标签（季节、来源等），白底或彩色底、细描边。
class DreamTag extends StatelessWidget {
  const DreamTag(this.label, {super.key, this.color = Dream.tile});
  final String label;
  final Color color;

  @override
  Widget build(BuildContext context) => Container(
    padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 5),
    decoration: ShapeDecoration(
      color: color,
      shape: const StadiumBorder(
        side: BorderSide(color: Dream.ink, width: 1.5),
      ),
    ),
    child: Text(
      label,
      maxLines: 1,
      softWrap: false,
      style: const TextStyle(
        fontSize: 12,
        fontWeight: FontWeight.w600,
        color: Dream.ink,
      ),
    ),
  );
}
