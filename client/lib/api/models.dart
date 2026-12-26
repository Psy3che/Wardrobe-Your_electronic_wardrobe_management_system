/// 与后端 JSON 对应的数据模型。
library;

DateTime? _date(dynamic v) => v == null ? null : DateTime.tryParse(v as String);

class Clothes {
  Clothes.fromJson(Map<String, dynamic> j)
      : id = j['id'] as int,
        name = (j['name'] as String?) ?? '',
        category = j['category'] as String?,
        color = j['color'] as String?,
        colorHex = j['color_hex'] as String?,
        season = j['season'] as String?,
        brand = j['brand'] as String?,
        note = j['note'] as String?,
        favorite = (j['favorite'] as bool?) ?? false,
        qualityStatus = j['quality_status'] as String,
        processingStatus = j['processing_status'] as String,
        segmentationMethod = j['segmentation_method'] as String?,
        enhancementMode = j['enhancement_mode'] as String?,
        processingNotice = j['processing_notice'] as String?,
        confidence = ((j['recognition_confidence'] as Map?) ?? {})
            .map((k, v) => MapEntry(k as String, (v as num).toDouble())),
        pendingFields = List<String>.from(j['pending_fields'] as List? ?? const []),
        images = Map<String, String>.from(j['images'] as Map? ?? const {}),
        imageOrigin = j['image_origin'] as String?,
        wearCount = (j['wear_count'] as int?) ?? 0,
        lastWorn = _date(j['last_worn']),
        latestJobId = j['latest_job_id'] as int?,
        createdAt = _date(j['created_at'])!,
        qualityMetrics = j['quality_metrics'] as Map<String, dynamic>?;

  final int id;
  final String name;
  final String? category, color, colorHex, season, brand, note;
  final bool favorite;
  final String qualityStatus, processingStatus;
  final String? segmentationMethod, enhancementMode, processingNotice;
  final Map<String, double> confidence;
  final List<String> pendingFields;
  final Map<String, String> images;

  /// 非空：主图是 AI 根据照片生成的商品图，images['source'] 是照片里截下的真实局部。
  final String? imageOrigin;
  bool get isAiGenerated => imageOrigin != null;
  final int wearCount;
  final DateTime? lastWorn;
  final int? latestJobId;
  final DateTime createdAt;
  final Map<String, dynamic>? qualityMetrics;

  bool get isProcessing => processingStatus == 'queued' || processingStatus == 'processing';
  String? get displayImage => images['thumb'] ?? images['enhanced'] ?? images['cutout'] ?? images['original'];
}

class ClothesPage {
  ClothesPage.fromJson(Map<String, dynamic> j)
      : items = (j['items'] as List).map((e) => Clothes.fromJson(e as Map<String, dynamic>)).toList(),
        total = j['total'] as int;
  final List<Clothes> items;
  final int total;
}

class Job {
  Job.fromJson(Map<String, dynamic> j)
      : id = j['id'] as int,
        clothesId = j['clothes_id'] as int,
        stage = j['stage'] as String,
        status = j['status'] as String,
        error = j['error'] as String?,
        stageResults = (j['stage_results'] as Map<String, dynamic>?) ?? {};
  final int id, clothesId;
  final String stage, status;
  final String? error;
  final Map<String, dynamic> stageResults;
  bool get done => status == 'succeeded' || status == 'failed';
}

class Outfit {
  Outfit.fromJson(Map<String, dynamic> j)
      : id = j['id'] as int,
        name = j['name'] as String,
        description = j['description'] as String?,
        season = j['season'] as String?,
        occasion = j['occasion'] as String?,
        source = j['source'] as String,
        canvas = j['canvas'] as Map<String, dynamic>?,
        cover = j['cover'] as String?,
        items = (j['items'] as List).map((e) => Clothes.fromJson(e as Map<String, dynamic>)).toList();
  final int id;
  final String name, source;
  final String? description, season, occasion;
  final List<Clothes> items;

  /// 搭配画布布局（单品位置、贴纸、背景）；cover 是画布渲染出的封面图接口路径。
  final Map<String, dynamic>? canvas;
  final String? cover;
}

class Recommendation {
  Recommendation.fromJson(Map<String, dynamic> j)
      : items = (j['items'] as List).map((e) => Clothes.fromJson(e as Map<String, dynamic>)).toList(),
        score = (j['score'] as num).toDouble(),
        reasons = List<String>.from(j['reasons'] as List),
        season = j['season'] as String;
  final List<Clothes> items;
  final double score;
  final List<String> reasons;
  final String season;
}

/// 拆分照片得到的一件单品（尚未入库）。
class ParsedPiece {
  ParsedPiece.fromJson(Map<String, dynamic> j)
      : index = j['index'] as int,
        category = j['category'] as String?,
        color = j['color'] as String?,
        description = (j['description'] as String?) ?? '',
        genStatus = (j['gen_status'] as String?) ?? 'none',
        genError = j['gen_error'] as String?;
  final int index;
  final String? category, color;
  final String description;

  /// AI 商品图：none（不生成）/ pending / done / failed（失败时用直接抠图）。
  final String genStatus;
  final String? genError;
  bool get generating => genStatus == 'pending';
}

class ParseResult {
  ParseResult.fromJson(Map<String, dynamic> j)
      : parseId = j['parse_id'] as String,
        mode = j['mode'] as String,
        detector = j['detector'] as String,
        items = (j['items'] as List).map((e) => ParsedPiece.fromJson(e as Map<String, dynamic>)).toList(),
        notes = [for (final n in j['notes'] as List) n as String],
        imagegen = j['imagegen'] as String?;
  final String parseId, mode, detector;
  final String? imagegen;
  final List<ParsedPiece> items;
  final List<String> notes;

  bool get usedAi => detector != 'local';
  bool get generating => items.any((e) => e.generating);
  // 生成完成后换一个地址，让图片缓存刷新为商品图
  String previewPath(ParsedPiece p) => '/parse/$parseId/preview/${p.index}?v=${p.genStatus}';
  String get sourcePath => '/parse/$parseId/source';
}

class UploadResult {
  UploadResult.fromJson(Map<String, dynamic> j)
      : accepted = (j['accepted'] as List).map((e) => Map<String, dynamic>.from(e as Map)).toList(),
        rejected = (j['rejected'] as List).map((e) => Map<String, dynamic>.from(e as Map)).toList();
  final List<Map<String, dynamic>> accepted, rejected;
}
