import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';
import 'package:url_launcher/url_launcher.dart';

import '../api/api_client.dart';
import '../config.dart';
import '../state/app_state.dart';
import '../l10n/l10n.dart';
import '../theme.dart';

class LoginScreen extends StatefulWidget {
  const LoginScreen({super.key});

  @override
  State<LoginScreen> createState() => _LoginScreenState();
}

class _LoginScreenState extends State<LoginScreen> {
  final _form = GlobalKey<FormState>();
  final _email = TextEditingController();
  final _password = TextEditingController();
  bool _register = false, _busy = false, _obscure = true;
  String? _error;

  Future<void> _submit() async {
    if (!_form.currentState!.validate()) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await context.read<AppState>().login(_email.text.trim(), _password.text, register: _register);
    } on ApiException catch (e) {
      setState(() => _error = e.message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final cs = Theme.of(context).colorScheme;
    final app = context.watch<AppState>();
    return Scaffold(
      appBar: AppBar(
        backgroundColor: Colors.transparent,
        actions: [
          PopupMenuButton<AppLanguage>(
            tooltip: '语言 / Language',
            initialValue: app.language,
            onSelected: app.setLanguage,
            itemBuilder: (_) => [for (final l in AppLanguage.values) PopupMenuItem(value: l, child: Text(l.nativeName))],
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: 16),
              child: Row(mainAxisSize: MainAxisSize.min, children: [
                const Icon(Icons.translate, size: 20),
                const SizedBox(width: 6),
                Text(app.language.nativeName),
              ]),
            ),
          ),
        ],
      ),
      body: Center(
        child: SingleChildScrollView(
          padding: const EdgeInsets.all(24),
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 400),
            child: Form(
              key: _form,
              child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                const Center(
                  child: SizedBox(
                    width: 120,
                    height: 96,
                    child: Stack(children: [
                      Positioned(left: 24, top: 0, child: Butterfly(size: 84)),
                      Positioned(left: 0, bottom: 6, child: Sparkle(size: 18)),
                      Positioned(right: 0, top: 10, child: Sparkle(size: 14, color: Dream.blush)),
                    ]),
                  ),
                ),
                const SizedBox(height: 8),
                const Text('* DREAMY CLOSET *', textAlign: TextAlign.center,
                    style: TextStyle(fontSize: 11, letterSpacing: 2.4, fontWeight: FontWeight.w700, color: Dream.muted)),
                const SizedBox(height: 6),
                Text(tr('数字衣橱'), textAlign: TextAlign.center, style: Dream.display(32)),
                Text(tr('拍照整理衣物 · 智能标注 · 搭配推荐'), textAlign: TextAlign.center, style: TextStyle(color: cs.outline)),
                const SizedBox(height: 32),
                TextFormField(
                  controller: _email,
                  keyboardType: TextInputType.emailAddress,
                  autofillHints: const [AutofillHints.email],
                  decoration: InputDecoration(labelText: tr('邮箱'), prefixIcon: Icon(Icons.mail_outline)),
                  validator: (v) => (v == null || !v.contains('@')) ? tr('请输入有效邮箱') : null,
                ),
                const SizedBox(height: 12),
                TextFormField(
                  controller: _password,
                  obscureText: _obscure,
                  autofillHints: [_register ? AutofillHints.newPassword : AutofillHints.password],
                  onFieldSubmitted: (_) => _submit(),
                  decoration: InputDecoration(
                    labelText: tr('密码'),
                    prefixIcon: const Icon(Icons.lock_outline),
                    suffixIcon: IconButton(
                      icon: Icon(_obscure ? Icons.visibility : Icons.visibility_off),
                      onPressed: () => setState(() => _obscure = !_obscure),
                    ),
                  ),
                  validator: (v) => (v == null || v.length < 8) ? tr('密码至少 8 位') : null,
                ),
                if (_error != null) ...[
                  const SizedBox(height: 12),
                  Text(_error!, style: TextStyle(color: cs.error)),
                ],
                const SizedBox(height: 20),
                FilledButton(
                  onPressed: _busy ? null : _submit,
                  child: Padding(
                    padding: const EdgeInsets.symmetric(vertical: 12),
                    child: _busy
                        ? const SizedBox(width: 20, height: 20, child: CircularProgressIndicator(strokeWidth: 2))
                        : Text(_register ? tr('注册') : tr('登录')),
                  ),
                ),
                TextButton(
                  onPressed: () => setState(() {
                    _register = !_register;
                    _error = null;
                  }),
                  child: Text(_register ? tr('已有账号？去登录') : tr('没有账号？注册')),
                ),
                const SizedBox(height: 16),
                TextButton.icon(
                  icon: const Icon(Icons.privacy_tip_outlined, size: 18),
                  label: Text(tr('隐私说明')),
                  onPressed: () => launchUrl(Uri.parse('$apiBaseUrl/privacy?lang=${app.language.code}')),
                ),
              ]),
            ),
          ),
        ),
      ),
    );
  }
}
