import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';
import 'package:url_launcher/url_launcher.dart';

import '../api/api_client.dart';
import '../config.dart';
import '../platform/file_saver.dart';
import '../state/app_state.dart';
import '../widgets/auth_image.dart';
import '../widgets/common.dart';
import '../l10n/l10n.dart';

/// 账户与数据隐私管理（FR-14）、演示数据导入（FR-15）。
class SettingsScreen extends StatelessWidget {
  const SettingsScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final s = context.watch<AppState>();
    return Scaffold(
      appBar: AppBar(title: Text(tr('我的'))),
      body: ListView(children: [
        ListTile(
          leading: const CircleAvatar(child: Icon(Icons.person)),
          title: Text(s.email ?? tr('已登录')),
          subtitle: Text(tr('服务地址：{url}', {'url': apiBaseUrl})),
        ),
        const Divider(),
        _header(context, tr('通用')),
        ListTile(
          leading: const Icon(Icons.translate),
          // 固定双语，切错语言时也能找回来
          title: const Text('语言 / Language'),
          trailing: DropdownButton<AppLanguage>(
            value: s.language,
            underline: const SizedBox.shrink(),
            items: [for (final l in AppLanguage.values) DropdownMenuItem(value: l, child: Text(l.nativeName))],
            onChanged: (l) {
              if (l != null) s.setLanguage(l);
            },
          ),
        ),
        const Divider(),
        _header(context, tr('演示')),
        ListTile(
          leading: const Icon(Icons.auto_awesome_motion_outlined),
          title: Text(tr('导入示例衣物与穿搭')),
          subtitle: Text(tr('12 件示例衣物、3 套搭配与穿着记录，用于快速演示')),
          onTap: () async {
            if (!await confirm(context, tr('导入示例数据'), tr('将向当前账户添加 12 件示例衣物（会走完整的图像处理流程）。'))) return;
            if (!context.mounted) return;
            final r = await guard(context, () => s.api.importDemo());
            if (r != null && context.mounted) {
              showMessage(context, tr('已导入 {n} 件衣物，正在后台处理图片', {'n': r['imported_items']}));
              s.wardrobeChanged();
            }
          },
        ),
        const Divider(),
        _header(context, tr('数据与隐私')),
        ListTile(
          leading: const Icon(Icons.download_outlined),
          title: Text(tr('导出我的数据')),
          subtitle: Text(tr('ZIP：全部衣物信息、穿搭、记录与图片')),
          onTap: () async {
            showMessage(context, tr('正在打包…'));
            final bytes = await guard(context, () => s.api.exportData());
            if (bytes == null || !context.mounted) return;
            try {
              final msg = await saveBytes('wardrobe-export.zip', bytes, 'application/zip');
              if (context.mounted) showMessage(context, msg);
            } catch (e) {
              if (context.mounted) showMessage(context, tr('保存失败：{e}', {'e': e}), error: true);
            }
          },
        ),
        ListTile(
          leading: const Icon(Icons.privacy_tip_outlined),
          title: Text(tr('隐私说明')),
          subtitle: Text(tr('数据用途与保存期限')),
          trailing: const Icon(Icons.open_in_new, size: 18),
          onTap: () => launchUrl(Uri.parse('$apiBaseUrl/privacy?lang=${s.language.code}')),
        ),
        ListTile(
          leading: const Icon(Icons.logout),
          title: Text(tr('退出登录')),
          onTap: () async {
            if (await confirm(context, tr('退出登录'), tr('确定退出当前账户？'))) {
              AuthImage.clearCache();
              await s.logout();
            }
          },
        ),
        ListTile(
          leading: Icon(Icons.delete_forever_outlined, color: Theme.of(context).colorScheme.error),
          title: Text(tr('注销账户'), style: TextStyle(color: Theme.of(context).colorScheme.error)),
          subtitle: Text(tr('永久删除账户及全部衣物、图片与记录')),
          onTap: () => _deleteAccount(context, s),
        ),
        const SizedBox(height: 24),
        Center(
          child: Text('Digital Wardrobe · University of Debrecen',
              style: TextStyle(fontSize: 12, color: Theme.of(context).colorScheme.outline)),
        ),
        const SizedBox(height: 24),
      ]),
    );
  }

  Widget _header(BuildContext context, String text) => Padding(
        padding: const EdgeInsets.fromLTRB(16, 12, 16, 4),
        child: Text(text, style: TextStyle(color: Theme.of(context).colorScheme.primary, fontWeight: FontWeight.w600)),
      );

  Future<void> _deleteAccount(BuildContext context, AppState s) async {
    final pw = TextEditingController();
    String? error;
    await showDialog<void>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, set) => AlertDialog(
          title: Text(tr('注销账户')),
          content: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text(tr('此操作将立即、永久删除你的账户、全部衣物、原图与处理结果、穿搭及穿着记录，无法恢复。\n\n请输入密码确认：')),
            const SizedBox(height: 8),
            TextField(controller: pw, obscureText: true, decoration: InputDecoration(labelText: tr('密码'), errorText: error)),
          ]),
          actions: [
            TextButton(onPressed: () => Navigator.pop(ctx), child: Text(tr('取消'))),
            FilledButton(
              style: FilledButton.styleFrom(backgroundColor: Theme.of(ctx).colorScheme.error),
              onPressed: () async {
                try {
                  await s.api.deleteAccount(pw.text);
                  AuthImage.clearCache();
                  if (ctx.mounted) Navigator.pop(ctx);
                  await s.logout();
                } on ApiException catch (e) {
                  set(() => error = e.message);
                }
              },
              child: Text(tr('永久删除')),
            ),
          ],
        ),
      ),
    );
  }
}
