import 'dart:typed_data';

import 'package:image_picker/image_picker.dart';
import '../l10n/l10n.dart';

/// 平台适配层：拍照与相册选图（风险表"Flutter 双端平台差异"的收敛点）。
/// image_picker 在 iOS 调用系统相机/相册，在 Web 使用文件选择框（移动浏览器可直接拍照）。
/// 通过 maxWidth/imageQuality 在客户端压缩（iOS 同时把 HEIC 转为 JPEG）。
typedef PickedImage = ({String name, Uint8List bytes});

const _allowedExt = {'jpg', 'jpeg', 'png', 'webp'};
const maxUploadBytes = 15 * 1024 * 1024;

final _picker = ImagePicker();

Future<List<PickedImage>> pickImages({required bool camera}) async {
  final List<XFile> files;
  if (camera) {
    final f = await _picker.pickImage(source: ImageSource.camera, maxWidth: 2048, maxHeight: 2048, imageQuality: 88);
    files = f == null ? [] : [f];
  } else {
    files = await _picker.pickMultiImage(maxWidth: 2048, maxHeight: 2048, imageQuality: 88, limit: 20);
  }
  final out = <PickedImage>[];
  for (final f in files) {
    out.add((name: f.name.isEmpty ? 'photo.jpg' : f.name, bytes: await f.readAsBytes()));
  }
  return out;
}

/// 上传前的格式与大小校验；返回错误说明或 null。
String? validateImage(PickedImage img) {
  final b = img.bytes;
  final isJpeg = b.length > 3 && b[0] == 0xFF && b[1] == 0xD8;
  final isPng = b.length > 8 && b[0] == 0x89 && b[1] == 0x50 && b[2] == 0x4E && b[3] == 0x47;
  final isWebp = b.length > 12 && b[8] == 0x57 && b[9] == 0x45 && b[10] == 0x42 && b[11] == 0x50;
  final ext = img.name.split('.').last.toLowerCase();
  if (!(isJpeg || isPng || isWebp)) {
    return _allowedExt.contains(ext) ? tr('文件已损坏或格式不正确') : tr('不支持的格式（仅支持 JPEG / PNG / WEBP）');
  }
  if (b.length > maxUploadBytes) return tr('文件超过 15 MB');
  return null;
}
