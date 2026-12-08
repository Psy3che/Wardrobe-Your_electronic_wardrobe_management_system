import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../api/api_client.dart';

/// 全局状态：登录状态与"衣橱已变化"的通知（用于各页面刷新）。
class AppState extends ChangeNotifier {
  AppState(this.api) {
    api.onTokensChanged = _onTokens;
  }

  final ApiClient api;
  bool ready = false;
  String? email;
  int revision = 0;

  bool get loggedIn => api.tokens != null;

  static const _kAccess = 'access_token', _kRefresh = 'refresh_token';

  Future<void> restore() async {
    final p = await SharedPreferences.getInstance();
    final a = p.getString(_kAccess), r = p.getString(_kRefresh);
    if (a != null && r != null) {
      api.tokens = (access: a, refresh: r);
      try {
        email = (await api.me())['email'] as String?;
      } on ApiException catch (e) {
        if (!e.isNetwork) api.tokens = null; // 令牌失效则回到登录页；断网时保留
      }
    }
    ready = true;
    notifyListeners();
  }

  Future<void> _onTokens(TokenPair? t) async {
    final p = await SharedPreferences.getInstance();
    if (t == null) {
      await p.remove(_kAccess);
      await p.remove(_kRefresh);
      email = null;
    } else {
      await p.setString(_kAccess, t.access);
      await p.setString(_kRefresh, t.refresh);
    }
    notifyListeners();
  }

  Future<void> login(String email, String password, {bool register = false}) async {
    register ? await api.register(email, password) : await api.login(email, password);
    this.email = email.trim().toLowerCase();
    notifyListeners();
  }

  Future<void> logout() => api.logout();

  /// 衣物或穿搭发生增删改后调用，通知列表与统计刷新。
  void wardrobeChanged() {
    revision++;
    notifyListeners();
  }
}
