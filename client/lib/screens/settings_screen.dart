import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';
import 'package:url_launcher/url_launcher.dart';

import '../api/api_client.dart';
import '../config.dart';
import '../platform/file_saver.dart';
import '../state/app_state.dart';
import '../widgets/auth_image.dart';
import '../widgets/common.dart';

/// 账户与数据隐私管理（FR-14）、演示数据导入（FR-15）。
class SettingsScreen extends StatelessWidget {
  const SettingsScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final s = context.watch<AppState>();
    return Scaffold(
      appBar: AppBar(title: const Text('我的')),
      body: ListView(children: [
        ListTile(
          leading: const CircleAvatar(child: Icon(Icons.person)),
          title: Text(s.email ?? '已登录'),
          subtitle: Text('服务地址：$apiBaseUrl'),
        ),
        const Divider(),
        _header(context, '演示'),
        ListTile(
          leading: const Icon(Icons.auto_awesome_motion_outlined),
          title: const Text('导入示例衣物与穿搭'),
          subtitle: const Text('12 件示例衣物、3 套搭配与穿着记录，用于快速演示'),
          onTap: () async {
            if (!await confirm(context, '导入示例数据', '将向当前账户添加 12 件示例衣物（会走完整的图像处理流程）。')) return;
            if (!context.mounted) return;
            final r = await guard(context, () => s.api.importDemo());
            if (r != null && context.mounted) {
              showMessage(context, '已导入 ${r['imported_items']} 件衣物，正在后台处理图片');
              s.wardrobeChanged();
            }
          },
        ),
        const Divider(),
        _header(context, '数据与隐私'),
        ListTile(
          leading: const Icon(Icons.download_outlined),
          title: const Text('导出我的数据'),
          subtitle: const Text('ZIP：全部衣物信息、穿搭、记录与图片'),
          onTap: () async {
            showMessage(context, '正在打包…');
            final bytes = await guard(context, () => s.api.exportData());
            if (bytes == null || !context.mounted) return;
            try {
              final msg = await saveBytes('wardrobe-export.zip', bytes, 'application/zip');
              if (context.mounted) showMessage(context, msg);
            } catch (e) {
              if (context.mounted) showMessage(context, '保存失败：$e', error: true);
            }
          },
        ),
        ListTile(
          leading: const Icon(Icons.privacy_tip_outlined),
          title: const Text('隐私说明'),
          subtitle: const Text('数据用途与保存期限'),
          trailing: const Icon(Icons.open_in_new, size: 18),
          onTap: () => launchUrl(Uri.parse('$apiBaseUrl/privacy')),
        ),
        ListTile(
          leading: const Icon(Icons.logout),
          title: const Text('退出登录'),
          onTap: () async {
            if (await confirm(context, '退出登录', '确定退出当前账户？')) {
              AuthImage.clearCache();
              await s.logout();
            }
          },
        ),
        ListTile(
          leading: Icon(Icons.delete_forever_outlined, color: Theme.of(context).colorScheme.error),
          title: Text('注销账户', style: TextStyle(color: Theme.of(context).colorScheme.error)),
          subtitle: const Text('永久删除账户及全部衣物、图片与记录'),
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
          title: const Text('注销账户'),
          content: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
            const Text('此操作将立即、永久删除你的账户、全部衣物、原图与处理结果、穿搭及穿着记录，无法恢复。\n\n请输入密码确认：'),
            const SizedBox(height: 8),
            TextField(controller: pw, obscureText: true, decoration: InputDecoration(labelText: '密码', errorText: error)),
          ]),
          actions: [
            TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('取消')),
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
              child: const Text('永久删除'),
            ),
          ],
        ),
      ),
    );
  }
}
