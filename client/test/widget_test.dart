import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:wardrobe_client/api/api_client.dart';
import 'package:wardrobe_client/main.dart';
import 'package:wardrobe_client/platform/image_source.dart';
import 'package:wardrobe_client/state/app_state.dart';

http.Response _json(Object body, int status) =>
    http.Response.bytes(utf8.encode(jsonEncode(body)), status, headers: {'content-type': 'application/json; charset=utf-8'});

void main() {
  setUp(() => SharedPreferences.setMockInitialValues({}));

  testWidgets('未登录时显示登录页，可切换注册', (tester) async {
    final state = AppState(ApiClient(baseUrl: 'http://test', client: MockClient((_) async => http.Response('{}', 404))));
    await state.restore();
    await tester.pumpWidget(ChangeNotifierProvider.value(value: state, child: const WardrobeApp()));
    await tester.pumpAndSettle();
    expect(find.text('数字衣橱'), findsOneWidget);
    expect(find.widgetWithText(FilledButton, '登录'), findsOneWidget);
    await tester.tap(find.text('没有账号？注册'));
    await tester.pumpAndSettle();
    expect(find.widgetWithText(FilledButton, '注册'), findsOneWidget);
    // 表单校验
    await tester.tap(find.widgetWithText(FilledButton, '注册'));
    await tester.pumpAndSettle();
    expect(find.text('请输入有效邮箱'), findsOneWidget);
  });

  test('访问令牌过期时自动刷新并重试', () async {
    var refreshed = false;
    final client = MockClient((req) async {
      if (req.url.path == '/auth/refresh') {
        refreshed = true;
        return _json({'access_token': 'new', 'refresh_token': 'r2', 'expires_in': 1800}, 200);
      }
      if (req.headers['Authorization'] == 'Bearer new') {
        return _json({'id': 1, 'email': 'a@b.c', 'created_at': '2026-01-01T00:00:00'}, 200);
      }
      return _json({'detail': '未登录或登录已过期'}, 401);
    });
    final api = ApiClient(baseUrl: 'http://test', client: client)..tokens = (access: 'old', refresh: 'r1');
    final me = await api.me();
    expect(refreshed, isTrue);
    expect(me['email'], 'a@b.c');
    expect(api.tokens!.access, 'new');
  });

  test('错误信息解析为面向用户的中文说明', () async {
    final api = ApiClient(
      baseUrl: 'http://test',
      client: MockClient((_) async => _json({'detail': '邮箱或密码错误'}, 401)),
    );
    expect(() => api.login('a@b.c', 'x'), throwsA(isA<ApiException>().having((e) => e.message, 'message', '邮箱或密码错误')));
  });

  test('网络不可达时标记为网络错误（用于显示重试）', () async {
    final api = ApiClient(baseUrl: 'http://test', client: MockClient((_) async => throw http.ClientException('down')));
    expect(() => api.get('/health'), throwsA(isA<ApiException>().having((e) => e.isNetwork, 'isNetwork', true)));
  });

  test('上传前图片校验', () {
    final jpeg = (name: 'a.jpg', bytes: Uint8List.fromList([0xFF, 0xD8, 0xFF, 0xE0, 0, 0]));
    final txt = (name: 'a.txt', bytes: Uint8List.fromList(utf8.encode('hello world!')));
    expect(validateImage(jpeg), isNull);
    expect(validateImage(txt), contains('不支持'));
  });
}
