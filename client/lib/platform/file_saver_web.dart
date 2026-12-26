import 'dart:js_interop';
import 'dart:typed_data';

import 'package:web/web.dart' as web;
import '../l10n/l10n.dart';

Future<String> saveBytes(String filename, Uint8List bytes, String mime) async {
  final blob = web.Blob([bytes.toJS].toJS, web.BlobPropertyBag(type: mime));
  final url = web.URL.createObjectURL(blob);
  final a = web.HTMLAnchorElement()
    ..href = url
    ..download = filename;
  web.document.body!.append(a);
  a.click();
  a.remove();
  web.URL.revokeObjectURL(url);
  return tr('已开始下载 {file}', {'file': filename});
}
