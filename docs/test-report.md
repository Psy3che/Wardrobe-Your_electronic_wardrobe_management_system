# 测试记录（NFR-07）

记录日期：2026-12-08　运行环境：Linux x86_64，4 核 CPU，无 GPU；Python 3.13；Flutter 3.50.2

## 1 后端自动化测试

运行方式：`cd backend && python -m pytest -v`　结果：**29 项全部通过**（约 100 秒，其中演示数据导入用例要处理 12 张真实图片）

- `test_pipeline.py`：算法模块单元测试（质量分流、分割 IoU、增强与保真校验、颜色识别、推荐规则、上传校验）
- `test_api.py`：接口集成测试，覆盖规格表 10 的全部接口与表 12 的演示场景，含异常路径（未登录、越权、非法文件、错误密码等）

| 文件 | 用例 | 结果 |
|---|---|---|
| `test_api.py` | `test_register_login_refresh_logout` | ✅ 通过 |
| `test_api.py` | `test_password_is_hashed` | ✅ 通过 |
| `test_api.py` | `test_protected_endpoints_require_token` | ✅ 通过 |
| `test_api.py` | `test_scenario_clear_garment` | ✅ 通过 |
| `test_api.py` | `test_scenario_blurry_garment_enhanced` | ✅ 通过 |
| `test_api.py` | `test_scenario_occluded_garment_recapture` | ✅ 通过 |
| `test_api.py` | `test_scenario_manual_label_correction` | ✅ 通过 |
| `test_api.py` | `test_confirm_pending_label` | ✅ 通过 |
| `test_api.py` | `test_batch_upload_with_invalid_file` | ✅ 通过 |
| `test_api.py` | `test_reprocess_with_box_and_enhancement` | ✅ 通过 |
| `test_api.py` | `test_delete_clothes_removes_files` | ✅ 通过 |
| `test_api.py` | `test_delete_single_image` | ✅ 通过 |
| `test_api.py` | `test_users_are_isolated` | ✅ 通过 |
| `test_api.py` | `test_outfits_recommend_usage_stats` | ✅ 通过 |
| `test_api.py` | `test_idle_detection` | ✅ 通过 |
| `test_api.py` | `test_export_and_delete_account` | ✅ 通过 |
| `test_api.py` | `test_demo_import` | ✅ 通过 |
| `test_api.py` | `test_meta` | ✅ 通过 |
| `test_pipeline.py` | `test_clear_image_passes_and_segments_well` | ✅ 通过 |
| `test_pipeline.py` | `test_blurry_dark_image_routed_to_enhance` | ✅ 通过 |
| `test_pipeline.py` | `test_cropped_garment_routed_to_recapture` | ✅ 通过 |
| `test_pipeline.py` | `test_overexposed_image_routed_to_recapture` | ✅ 通过 |
| `test_pipeline.py` | `test_enhancement_improves_and_passes_fidelity` | ✅ 通过 |
| `test_pipeline.py` | `test_fidelity_rejects_color_change_and_pattern_tampering` | ✅ 通过 |
| `test_pipeline.py` | `test_color_recognition` | ✅ 通过 |
| `test_pipeline.py` | `test_heuristic_category_is_marked_pending` | ✅ 通过 |
| `test_pipeline.py` | `test_upload_validation` | ✅ 通过 |
| `test_pipeline.py` | `test_recommend_respects_season_color_and_usage` | ✅ 通过 |
| `test_pipeline.py` | `test_color_harmony_rules` | ✅ 通过 |

### 演示场景（表 12）与用例对应

| 场景 | 用例 | 验证内容 |
|---|---|---|
| 清晰衣物拍照入库 | `test_scenario_clear_garment` | 质量状态 pass、不做增强、自动去背景、识别出主色（红），六个阶段均有记录 |
| 模糊衣物增强 | `test_scenario_blurry_garment_enhanced` | 偏暗偏糊图判定为 enhance，生成增强图且通过保真校验，颜色识别正确且置信度 ≥ 阈值 |
| 严重遮挡处理 | `test_scenario_occluded_garment_recapture` | 大半超出画面判定为 recapture，不执行增强，提示中含"重拍" |
| 人工校正标签 | `test_scenario_manual_label_correction` | 外套改为上衣后落库、筛选结果同步变化、校正记录入表、重新处理不覆盖用户确认的标签 |
| 搭配推荐 | `test_outfits_recommend_usage_stats` | 推荐带理由；夏季不含冬季单品与外套；冬季带外套；指定单品必须出现 |
| 跨端一致性 | — | 两端调用同一后端接口、同一账户数据；双端界面由同一 Flutter 代码生成。iOS 真机验证需在 macOS 上完成（见第 4 节） |

## 2 客户端测试

运行方式：`cd client && flutter test`　结果：**5 项全部通过**；`flutter analyze`：无问题

- 未登录显示登录页、注册切换与表单校验
- 访问令牌过期时自动刷新并重试原请求
- 后端错误信息解析为中文说明；网络不可达标记为网络错误（界面据此提供"重试"）
- 上传前图片格式校验

另在 Chromium 中对 Web 产物做了端到端走查（桌面 1280×800 与 iPhone 13 尺寸）：登录 → 衣橱网格 → 详情与原图/增强图对照 → 搭配列表 → 智能推荐 → 统计 → 手机端选图上传并按步骤查看处理进度。

## 3 演示图片流水线评估

运行方式：`python scripts/evaluate_pipeline.py demo_data/*.jpg --tier full --out ../docs/demo-pipeline-eval.csv`，完整数据见 [demo-pipeline-eval.csv](demo-pipeline-eval.csv)。

- **耗时（CPU，无 GPU）**：质量判定约 2 ms；分割 0.4–2.7 s；完整档增强 0.9–3.0 s；识别约 20 ms。端到端满足表 7 的 CPU 预算（分割 ≤ 15 s，增强 ≤ 30 s，端到端 ≤ 60 s）。
- **质量分流**：9 张判为达标，3 张判为建议增强（光斑、低对比度白衬衫、细项链）。
- **颜色**：12 张中多数与人工判断一致（如军绿连衣裙→军绿色、白色板鞋→白色、驼色大衣→棕色）。
- **类别（如实报告）**：当前未配置训练好的 ResNet50 权重，类别由蒙版形状的启发式规则给出，12 张中仅 3 张正确。按设计，启发式结果置信度上限为 0.55，低于阈值 0.6，**因此全部标为"待确认"，由人工校正兜底**，不会作为确定值入库。用 `scripts/train_classifier.py` 训练并配置权重后，类别识别会切换到 ResNet50。

## 4 未在本环境验证的部分

- **iOS 构建与真机运行**：需要 macOS + Xcode，本环境为 Linux。工程已包含 iOS 目标（最低 iOS 15）以及相机/相册权限说明。
- **深度模型后端**（SAM、rembg、Real-ESRGAN、扩散模型局部重绘、ResNet50）：代码已接入，但本环境未安装 torch 等依赖，也没有 GPU，所以只测了 OpenCV 兜底路径。启用前请在目标机器上单独验证。
