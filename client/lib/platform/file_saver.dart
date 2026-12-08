// 平台适配层：文件保存（Web 触发浏览器下载；iOS 写入文档目录并调起分享面板）。
export 'file_saver_io.dart' if (dart.library.js_interop) 'file_saver_web.dart';
