# 需求追踪（规格表 5 / 表 8 → 实现 → 测试）

| 编号 | 优先级 | 实现位置 | 测试 / 验证 |
|---|---|---|---|
| FR-01 账户与鉴权 | MUST | `backend/app/routers/auth.py`、`security.py`（bcrypt 加盐哈希；JWT 访问令牌 + 刷新令牌；退出后旧刷新令牌失效）；客户端 `api_client.dart` 自动刷新 | `test_register_login_refresh_logout`、`test_password_is_hashed`、`test_protected_endpoints_require_token`；客户端令牌刷新测试 |
| FR-02 拍照与上传 | MUST | `POST /clothes/upload`（单张/批量，格式与尺寸校验，EXIF 方向校正）；客户端 `platform/image_source.dart`（相机/相册，客户端压缩与校验） | `test_batch_upload_with_invalid_file`、`test_upload_validation`、客户端校验测试；Web 端上传走查 |
| FR-03 自动分割 | MUST | `pipeline/segmentation.py`（SAM / rembg / 传统兜底，羽化、填孔，多候选提示）；手动框选 `box_select_screen.dart` | `test_clear_image_passes_and_segments_well`（IoU > 0.9）、`test_reprocess_with_box_and_enhancement` |
| FR-04 质量判定 | MUST | `pipeline/quality.py` | `test_clear_image_passes…`、`test_blurry_dark_image_routed_to_enhance`、`test_cropped_garment_routed_to_recapture`、`test_overexposed_image_routed_to_recapture` |
| FR-05 增强与修复 | MUST | `pipeline/enhancement.py`（两档 + 保真校验与回退） | `test_enhancement_improves_and_passes_fidelity`、`test_fidelity_rejects_color_change_and_pattern_tampering` |
| FR-06 属性识别 | MUST | `pipeline/recognition.py`；`pipeline/llm_recognition.py`（Claude 视觉模型）；`scripts/train_classifier.py` | `test_color_recognition`、`test_heuristic_category_is_marked_pending`、`tests/test_llm_recognition.py` |
| FR-07 人工校正 | MUST | `PATCH /clothes/{id}`（修改或确认），`label_corrections` 表；客户端详情页"待确认"操作 | `test_scenario_manual_label_correction`、`test_confirm_pending_label` |
| FR-08 总览与检索 | MUST | `GET /clothes`（类别/颜色/季节/频次/关键字/待确认/收藏筛选，排序，分页 50 条）；`wardrobe_screen.dart` | `test_scenario_manual_label_correction`、`test_outfits_recommend_usage_stats` |
| FR-09 详情与维护 | MUST | 详情、原图/去背景/增强图对照，删除时同步删除文件 | `test_delete_clothes_removes_files`、`test_delete_single_image` |
| FR-10 手动组合 | MUST | `/outfits` 增删改查，`PUT/GET /outfits/{id}/cover` 画布封面；`outfit_canvas_screen.dart`（搭配画布） | `test_outfits_recommend_usage_stats`、`test_canvas_and_cover_roundtrip`、`test_cover_rejects_non_image_and_other_users` |
| FR-11 智能推荐 | SHOULD | `services/recommend.py`（季节一致、色彩协调、频次均衡，并给出理由） | `test_recommend_respects_season_color_and_usage`、`test_color_harmony_rules` |
| FR-12 使用记录与统计 | MUST | `/usage`、`/stats`；`stats_screen.dart` | `test_outfits_recommend_usage_stats` |
| FR-13 闲置提醒 | COULD | `/stats?idle_days=` | `test_idle_detection` |
| FR-14 数据与隐私 | MUST | `GET /account/export`（ZIP）、`DELETE /clothes/{id}/image/{kind}`、`DELETE /account`（清除数据库记录与用户目录） | `test_export_and_delete_account`、`test_delete_single_image` |
| FR-15 演示数据导入 | COULD | `POST /demo/import` | `test_demo_import` |
| NFR-01 性能 | | 单工作线程顺序排队；单张失败不影响其余；超时控制 | 流水线评估 CSV（CPU 耗时） |
| NFR-02 兼容性 | | Flutter Web（Chrome/Edge/Safari）+ iOS 15 | Chromium 走查；iOS 未在本环境构建 |
| NFR-03 安全性 | | 令牌鉴权；图片只能经鉴权接口读取（无静态直链）；HTTPS 由 Nginx 提供 | `test_users_are_isolated`、`test_protected_endpoints_require_token` |
| NFR-04 隐私 | | `/privacy` 公开页面；删除与注销入口 | `test_protected_endpoints_require_token` |
| NFR-05 可用性 | | 网络错误给出"重试"；失败说明原因；删除/注销二次确认 | 客户端错误解析测试 |
| NFR-06 可维护性 | | 分层结构；`config.py` 集中配置；分阶段日志与请求日志 | — |
| NFR-07 可测试性 | | 29 项后端测试 + 5 项客户端测试 | `docs/test-report.md` |
| NFR-08 可演示性 | | 演示数据一键导入；Web 产物不依赖 CDN；systemd 常驻 | — |

接口（表 10）全部实现，路径与规格一致。另外补充了这些接口：`/auth/me`、`/auth/logout`、`/jobs`、`/outfits/{id}`、`/usage`（GET/DELETE）、`/clothes/{id}/image/{kind}`、`/account/export`、`/demo/import`、`/meta`、`/health`、`/privacy`。
