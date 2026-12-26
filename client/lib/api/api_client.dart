import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:http/http.dart' as http;

import '../config.dart';
import 'models.dart';
import '../l10n/l10n.dart';

/// 接口错误：携带面向用户的说明（NFR-05：失败说明原因）。
typedef PickedFile = ({String name, Uint8List bytes});

class ApiException implements Exception {
  ApiException(this.message, {this.statusCode, this.isNetwork = false});
  final String message;
  final int? statusCode;
  final bool isNetwork;
  @override
  String toString() => message;
}

typedef TokenPair = ({String access, String refresh});

/// 统一的 HTTP 客户端：Bearer 令牌鉴权、过期自动刷新、错误信息解析。
class ApiClient {
  ApiClient({String? baseUrl, http.Client? client})
      : baseUrl = (baseUrl ?? apiBaseUrl).replaceAll(RegExp(r'/$'), ''),
        _http = client ?? http.Client();

  final String baseUrl;
  final http.Client _http;
  TokenPair? tokens;

  /// 令牌变化（刷新或失效）时回调，用于持久化或退回登录页。
  void Function(TokenPair? tokens)? onTokensChanged;
  Future<bool>? _refreshing;

  Uri uri(String path, [Map<String, dynamic>? query]) {
    final q = query?.map((k, v) => MapEntry(k, '$v'))?..removeWhere((k, v) => v == 'null' || v.isEmpty);
    return Uri.parse('$baseUrl$path').replace(queryParameters: (q == null || q.isEmpty) ? null : q);
  }

  /// 每个请求都带上界面语言，后端据此返回对应语言的提示文字。
  Map<String, String> get _auth => {
        'Accept-Language': currentLanguage.code,
        if (tokens != null) 'Authorization': 'Bearer ${tokens!.access}',
      };

  Future<http.Response> _send(Future<http.Response> Function() fn,
      {bool retry = true, Duration timeout = const Duration(seconds: 60)}) async {
    http.Response r;
    try {
      r = await fn().timeout(timeout);
    } on TimeoutException {
      throw ApiException(tr('网络超时，请检查网络后重试'), isNetwork: true);
    } catch (e) {
      if (e is ApiException) rethrow;
      throw ApiException(tr('无法连接服务器，请检查网络后重试'), isNetwork: true);
    }
    if (r.statusCode == 401 && retry && tokens != null) {
      if (await _refresh()) return _send(fn, retry: false, timeout: timeout);
      tokens = null;
      onTokensChanged?.call(null);
    }
    if (r.statusCode >= 400) throw ApiException(_errorMessage(r), statusCode: r.statusCode);
    return r;
  }

  Future<bool> _refresh() {
    return _refreshing ??= () async {
      try {
        final r = await _http.post(uri('/auth/refresh'),
            headers: {'Content-Type': 'application/json', 'Accept-Language': currentLanguage.code},
            body: jsonEncode({'refresh_token': tokens!.refresh}));
        if (r.statusCode != 200) return false;
        _setTokens(jsonDecode(r.body) as Map<String, dynamic>);
        return true;
      } catch (_) {
        return false;
      } finally {
        _refreshing = null;
      }
    }();
  }

  void _setTokens(Map<String, dynamic> j) {
    tokens = (access: j['access_token'] as String, refresh: j['refresh_token'] as String);
    onTokensChanged?.call(tokens);
  }

  static String _errorMessage(http.Response r) {
    try {
      final body = jsonDecode(utf8.decode(r.bodyBytes));
      final d = body is Map ? body['detail'] : null;
      if (d is String) return d;
      if (d is Map && d['message'] is String) {
        final rej = (d['rejected'] as List?)?.map((e) => '${e['filename']}: ${e['error']}').join('\n');
        return rej == null ? d['message'] as String : '${d['message']}\n$rej';
      }
      if (d is List && d.isNotEmpty) {
        return d.map((e) => (e as Map)['msg']?.toString().replaceFirst('Value error, ', '') ?? '').join('；');
      }
    } catch (_) {}
    if (r.statusCode >= 500) return tr('服务器暂时不可用（{code}），请稍后重试', {'code': r.statusCode});
    return tr('请求失败（{code}）', {'code': r.statusCode});
  }

  dynamic _json(http.Response r) => r.body.isEmpty ? null : jsonDecode(utf8.decode(r.bodyBytes));

  Future<dynamic> get(String path, [Map<String, dynamic>? query]) async =>
      _json(await _send(() => _http.get(uri(path, query), headers: _auth)));

  Future<dynamic> post(String path, [Object? body]) async => _json(await _send(() => _http.post(uri(path),
      headers: {..._auth, 'Content-Type': 'application/json'}, body: jsonEncode(body ?? {}))));

  Future<dynamic> patch(String path, Object body) async => _json(await _send(() => _http.patch(uri(path),
      headers: {..._auth, 'Content-Type': 'application/json'}, body: jsonEncode(body))));

  Future<dynamic> delete(String path, [Object? body]) async => _json(await _send(() => _http.delete(uri(path),
      headers: {..._auth, if (body != null) 'Content-Type': 'application/json'},
      body: body == null ? null : jsonEncode(body))));

  Future<Uint8List> getBytes(String path) async =>
      (await _send(() => _http.get(uri(path), headers: _auth))).bodyBytes;

  // ------------------------------------------------------------ 鉴权
  Future<void> login(String email, String password) async =>
      _setTokens(await post('/auth/login', {'email': email, 'password': password}) as Map<String, dynamic>);

  Future<void> register(String email, String password) async =>
      _setTokens(await post('/auth/register', {'email': email, 'password': password}) as Map<String, dynamic>);

  Future<void> logout() async {
    try {
      await post('/auth/logout');
    } catch (_) {}
    tokens = null;
    onTokensChanged?.call(null);
  }

  // ------------------------------------------------------------ 衣物
  Future<UploadResult> upload(List<PickedFile> files,
      {String? category, List<int>? box}) async {
    final r = await _send(() async {
      final req = http.MultipartRequest('POST', uri('/clothes/upload'))..headers.addAll(_auth);
      for (final f in files) {
        req.files.add(http.MultipartFile.fromBytes('files', f.bytes, filename: f.name));
      }
      if (category != null) req.fields['category'] = category;
      if (box != null) req.fields['box'] = box.join(',');
      return http.Response.fromStream(await _http.send(req));
    });
    return UploadResult.fromJson(_json(r) as Map<String, dynamic>);
  }

  /// 拆分穿搭照（mode = outfit）或平铺图（mode = flat）。AI 识别加抠图可能需要几十秒。
  Future<ParseResult> parsePhoto(PickedFile file, {String mode = 'outfit'}) async {
    final r = await _send(() async {
      final req = http.MultipartRequest('POST', uri('/parse'))..headers.addAll(_auth);
      req.files.add(http.MultipartFile.fromBytes('file', file.bytes, filename: file.name));
      req.fields['mode'] = mode;
      return http.Response.fromStream(await _http.send(req));
    }, timeout: const Duration(seconds: 180));
    return ParseResult.fromJson(_json(r) as Map<String, dynamic>);
  }

  Future<ParseResult> getParse(String parseId) async =>
      ParseResult.fromJson(await get('/parse/$parseId') as Map<String, dynamic>);

  Future<ParseResult> regenerateParse(String parseId, int index) async =>
      ParseResult.fromJson(await post('/parse/$parseId/regenerate/$index') as Map<String, dynamic>);

  Future<UploadResult> confirmParse(String parseId, List<int> indices) async =>
      UploadResult.fromJson(await post('/parse/$parseId/confirm', {'indices': indices}) as Map<String, dynamic>);

  Future<void> discardParse(String parseId) => delete('/parse/$parseId');

  Future<ClothesPage> listClothes(Map<String, dynamic> query) async =>
      ClothesPage.fromJson(await get('/clothes', query) as Map<String, dynamic>);

  Future<Clothes> getClothes(int id) async => Clothes.fromJson(await get('/clothes/$id') as Map<String, dynamic>);

  Future<Clothes> updateClothes(int id, Map<String, dynamic> body) async =>
      Clothes.fromJson(await patch('/clothes/$id', body) as Map<String, dynamic>);

  Future<void> deleteClothes(int id) => delete('/clothes/$id');

  Future<Clothes> deleteImage(int id, String kind) async =>
      Clothes.fromJson(await delete('/clothes/$id/image/$kind') as Map<String, dynamic>);

  Future<Job> reprocess(int id, {List<String> stages = const ['segmentation'], List<int>? box, String? tier}) async =>
      Job.fromJson(await post('/clothes/$id/reprocess', {
        'stages': stages,
        'box': ?box,
        'tier': ?tier,
      }) as Map<String, dynamic>);

  Future<Job> getJob(int id) async => Job.fromJson(await get('/jobs/$id') as Map<String, dynamic>);

  // ------------------------------------------------------------ 穿搭
  Future<List<Outfit>> listOutfits() async =>
      (await get('/outfits') as List).map((e) => Outfit.fromJson(e as Map<String, dynamic>)).toList();

  Future<Outfit> createOutfit(Map<String, dynamic> body) async =>
      Outfit.fromJson(await post('/outfits', body) as Map<String, dynamic>);

  Future<void> deleteOutfit(int id) => delete('/outfits/$id');

  Future<Outfit> updateOutfit(int id, Map<String, dynamic> body) async =>
      Outfit.fromJson(await patch('/outfits/$id', body) as Map<String, dynamic>);

  /// 上传搭配画布渲染出的封面图（PNG）。
  Future<Outfit> uploadOutfitCover(int id, Uint8List png) async {
    final r = await _send(() async {
      final req = http.MultipartRequest('PUT', uri('/outfits/$id/cover'))..headers.addAll(_auth);
      req.files.add(http.MultipartFile.fromBytes('file', png, filename: 'cover.png'));
      return http.Response.fromStream(await _http.send(req));
    });
    return Outfit.fromJson(_json(r) as Map<String, dynamic>);
  }

  Future<List<Recommendation>> recommend({String? season, int? anchorId, int count = 3}) async =>
      (await post('/outfits/recommend', {
        'season': ?season,
        'anchor_clothes_id': ?anchorId,
        'count': count,
      }) as List)
          .map((e) => Recommendation.fromJson(e as Map<String, dynamic>))
          .toList();

  // ------------------------------------------------------------ 打卡、统计、账户
  Future<void> logWear({List<int> clothesIds = const [], int? outfitId, String? occasion}) => post('/usage', {
        'clothes_ids': clothesIds,
        'outfit_id': ?outfitId,
        if (occasion != null && occasion.isNotEmpty) 'occasion': occasion,
      });

  Future<Map<String, dynamic>> stats({int? idleDays}) async =>
      await get('/stats', {'idle_days': ?idleDays}) as Map<String, dynamic>;

  Future<Map<String, dynamic>> me() async => await get('/auth/me') as Map<String, dynamic>;

  Future<Map<String, dynamic>> meta() async => await get('/meta') as Map<String, dynamic>;

  Future<Map<String, dynamic>> importDemo() async => await post('/demo/import') as Map<String, dynamic>;

  Future<Uint8List> exportData() => getBytes('/account/export');

  Future<void> deleteAccount(String password) => delete('/account', {'password': password});
}
