# 数字衣橱管理系统 · Digital Wardrobe

硕士论文 *Design and Implementation of a Digital Wardrobe Management System with Image-Based Clothing Organization*（德布勒森大学信息学院）的实现代码。按《数字衣橱管理系统软件需求规格说明书 V1.0》开发。

```
backend/   FastAPI 后端服务（课题要求的 web server-based service）：鉴权、数据、图像处理流水线、业务接口
client/    Flutter 客户端：同一套代码构建 Web 与 iOS 两个产物，只通过 REST 接口访问后端
deploy/    Nginx（HTTPS + 反向代理）、systemd、docker-compose 配置
docs/      测试记录、需求追踪、流水线评估数据
legacy/    早期原型（Streamlit / Next.js），仅作参考，不再维护
```

> Flutter 编译出的 Web 产物**不是后端**：它只是运行在浏览器里的界面，不负责数据持久化、鉴权或调用算法（规格 4.2）。

## 快速开始

### 1. 后端

```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env            # 修改 WARDROBE_SECRET_KEY
uvicorn app.main:app --reload --port 8000
```

接口文档：<http://localhost:8000/docs>；隐私说明页：<http://localhost:8000/privacy>。

开发期默认使用 SQLite 和 `backend/data/` 本地目录。部署时把 `WARDROBE_DATABASE_URL` 改成 PostgreSQL 即可，接口层不用改。

测试：

```bash
python -m pytest -v
```

### 2. 客户端

需要 Flutter ≥ 3.50。

```bash
cd client
flutter pub get
flutter run -d chrome --dart-define=API_BASE_URL=http://localhost:8000      # Web 调试
flutter build web --release --no-web-resources-cdn --dart-define=API_BASE_URL=https://api.example.com
flutter build ios --release --dart-define=API_BASE_URL=https://api.example.com   # 需 macOS + Xcode
flutter test
```

`--no-web-resources-cdn` 会把 CanvasKit 渲染器打包进产物，演示时不依赖外部 CDN。iOS 端可通过 TestFlight 或本地真机安装演示，最低支持 iOS 15。

### 3. 演示

登录后在"我的 → 导入示例衣物与穿搭"，一键导入 12 件示例衣物（完整走一遍图像处理流水线）、3 套搭配和穿着记录（FR-15）。

## 图像处理流水线

单张图片按 **接收与校验 → 质量判定 → 衣物分割 → 增强修复 → 属性识别 → 落库建档** 六步异步执行。每一步单独落库，某一步失败不会丢掉已完成步骤的结果。客户端轮询 `GET /jobs/{id}`，按步骤显示进度。

| 环节 | 默认实现（CPU，任何环境可运行） | 可选深度模型（安装 `requirements-ml.txt` 并配置） |
|---|---|---|
| 质量判定 | 拉普拉斯方差（清晰度）、直方图（亮度/过曝）、蒙版面积与贴边程度（完整度），加权后分为三档：直接入库 / 建议增强 / 建议重拍 | — |
| 分割 | **rembg（U²-Net 深度模型，本地 CPU 运行，默认启用）**；不可用时退回：边缘背景色聚类 + Canny 粗蒙版 → GrabCut 精修；支持手动框选 | SAM 提示式分割 |
| 增强 · 基础档 | 自适应去噪 → 线性 RGB 曝光校正 + CLAHE → 超分 → 带阈值锐化，统一成正方形画布 | Real-ESRGAN 超分 |
| 增强 · 完整档 | 只在蒙版内处理：修补反光高光、压平褶皱造成的中尺度明暗起伏，纹样边缘不动 | 扩散模型局部重绘（固定提示词模板与随机种子） |
| 保真校验 | 比较蒙版内 rg 色度偏移（与曝光无关）和边缘结构相关性；超过阈值就作废，回退为 full → basic → 不增强 | 同左 |
| 识别 | 颜色：Lab 空间 k-means 后匹配色卡；季节：类别 + 明度 + 纹理规则；类别：蒙版形状启发式（置信度上限 0.55，**一律标为待确认**） | **Claude 视觉模型**（设置 `ANTHROPIC_API_KEY` 即启用，见下文）；ResNet50 微调（`scripts/train_classifier.py`） |

增强只做复原、不做生成（规格 5.4）。界面会如实标注每张图是怎么来的（规格 6.4），未增强的图不会标成"已优化"。每次处理所用的方法、版本和参数都记录在 `processing_jobs` 表中，可追溯。

### AI 属性识别（Claude / DeepSeek）

两种服务任选其一，把密钥写进 `backend/.env`：

```
ANTHROPIC_API_KEY=sk-ant-...   # Claude（https://platform.claude.com）
DEEPSEEK_API_KEY=sk-...        # DeepSeek（https://platform.deepseek.com）
```

DeepSeek 默认模型为 `deepseek-flash`（需支持图片输入），可用 `WARDROBE_DEEPSEEK_MODEL`、`WARDROBE_DEEPSEEK_BASE_URL` 修改；同一套代码也能接入其他 OpenAI 兼容的视觉模型。以下以 Claude 为例说明，DeepSeek 流程相同。


在 `backend/.env` 中写入 `ANTHROPIC_API_KEY=...`（在 https://platform.claude.com 创建）后，识别环节会把**去背景后的衣物抠图**（白底、长边 768px）发给 Claude，按系统词表返回类别、主色、季节和各自置信度，并生成一句中文描述作为默认名称。

- 输出用 JSON Schema 约束，取值一定在词表内；低于 `CONFIDENCE_THRESHOLD` 的字段仍标为"待确认"。
- 用户已确认的字段不会被覆盖。
- 失败（未配置密钥、网络错误、超时、拒答、判断为非衣物）时自动退回本地算法，处理说明里会注明。
- 每次调用的模型名和 token 用量记录在 `processing_jobs` 中。
- 配置：`WARDROBE_RECOGNIZER`（`auto` / `claude` / `local`）、`WARDROBE_CLAUDE_MODEL`（默认 `claude-opus-5-5`）、`WARDROBE_CLAUDE_EFFORT`（默认 `low`）。
- 开启后会向第三方传输抠图，隐私说明页已写明。

主要配置项（`WARDROBE_` 前缀，完整列表见 `backend/app/config.py`）：

- `ENHANCE_TIER`：`basic` / `full`
- `SEGMENTER`：`auto` / `sam` / `rembg` / `grabcut`
- `SAM_CHECKPOINT`、`RECOGNIZER_WEIGHTS`：模型权重路径
- `JOB_TIMEOUT_SECONDS`：单张处理超时
- `CONFIDENCE_THRESHOLD`：识别置信度阈值
- 质量与保真阈值

## 穿搭照 / 平铺图拆分

「添加衣物 → 从穿搭照或平铺图拆分」：上传一张照片，系统拆出其中每一件单品，勾选后批量入库，每件再走完整的处理流程。

| 照片 | 找出有哪几件 | 抠出每一件 |
|---|---|---|
| 穿搭照（人物穿在身上） | 视觉大模型列出单品和位置框 | 衣服用 U²-Net 服装解析模型（`u2net_cloth_seg`，区分上装 / 下装 / 连体，能去掉皮肤和头发）；鞋、包、配饰在框内做显著性分割 |
| 平铺图（多件放在一起） | 视觉大模型；未配置时按连通块拆分 | 框内显著性分割 |

- 未配置 AI 识别时，穿搭照只能拆出上装、下装和连衣裙，鞋包配饰需要 AI；平铺图仍可按连通块拆分，但颜色和背景接近的单品可能漏掉。
- 未配置商品图生成时，被手、包带、外套挡住的部分不会补全，只按看得见的部分抠图。
- 拆分结果先存为草稿（`storage/u<id>/drafts/`），确认、取消或超过 24 小时后删除。
- 接口：`POST /parse`、`GET /parse/{id}`（含生成进度）、`GET /parse/{id}/preview/{n}`、`POST /parse/{id}/confirm`、`DELETE /parse/{id}`。

### AI 商品图（可选）

配置图像生成服务后，拆出的每件单品会在后台**重新生成为一张完整的白底商品图**：照片局部作为参考图，加上"只保留这一件、补全被挡部分、保持颜色图案不变、纯白背景"的指令。结果页每格先显示抠图和"AI 生成中"，生成好后换成商品图并标"AI"。全部生成完才能点"确定"。

| 服务 | `backend/.env` | 默认模型 | 价格（参考） |
|---|---|---|---|
| 火山方舟 Doubao-Seedream | `ARK_API_KEY=...` | `doubao-seedream-5-5-261028`（`WARDROBE_ARK_IMAGE_MODEL`） | 约 0.2 元/张 |
| 阿里云百炼 千问图像编辑 | `DASHSCOPE_API_KEY=sk-...` | `qwen-image-edit-plus`（`WARDROBE_DASHSCOPE_IMAGE_MODEL`） | 约 0.2 元/张 |
| 魔搭 ModelScope API-Inference | `MODELSCOPE_API_KEY=ms-...`（魔搭的访问令牌） | 开源的 `Qwen/Qwen-Image-Edit-2511`（`WARDROBE_MODELSCOPE_IMAGE_MODEL`） | 每日免费额度内不收费；需绑定阿里云账号；高峰期要排队 |

- 配了多个时**先用免费的魔搭**，失败或排队超过 3 分钟（`WARDROBE_MODELSCOPE_FALLBACK_WAIT_SECONDS`）才转用火山方舟、阿里云百炼，只有转用的那几件收费；`WARDROBE_IMAGEGEN=off` 关闭，`ark` / `dashscope` / `modelscope` 指定。
- 入库时生成图作为衣物主图，**照片里的真实局部另存为"原照片"**（`clothes.source_image`），详情页可切换、对照查看；`image_origin` 记录生成用的服务和模型。
- 生成图是 AI 根据照片推测的，被遮挡部分、背面细节不一定与实物一致，界面会注明。这与需求规格 5.2"不对残缺图强行生成内容"不同，是用户主动选择的拆分流程，论文中需单独说明。
- 某件生成失败时（密钥无效、超时、内容审核等），这一件退回直接抠图，鼠标悬停可看原因。
- 照片局部会发送给所配置的服务商。
- 第一次使用时会自动下载服装解析模型（约 170 MB）。

## 搭配画布

「搭配 → 搭配画布」：点上方的类别（上衣、裤子、半身裙、连体装、鞋、包等）挑衣物放到画布上，
拖动移动，双指缩放旋转（鼠标操作时拖选中框右下角的圆点），可置顶、置底、翻转、删除；
底部「贴纸」加图案或文字，「背景」换颜色和底纹，「参考」放一张参考图对照（只在本机显示，不保存）。
保存时把画布渲染成封面图上传（`PUT /outfits/{id}/cover`），布局存在搭配的 `canvas` 字段里，之后可以点「画布编辑」继续改。

## 界面语言

支持简体中文和英文，默认中文。在登录页右上角，或「我的 → 通用 → 语言 / Language」切换，选择会保存在本机，下次打开保持不变。

- 客户端文字：`client/lib/l10n/`。代码里写 `tr('中文原文')`，英文写在 `en.dart` 里（以中文原文为键）。测试 `client/test/l10n_test.dart` 会检查每条界面文字都有英文、占位符一致。
- 后端文字（错误提示、处理说明、推荐理由、隐私说明页）：`backend/app/i18n.py`。客户端每个请求带 `Accept-Language`，后端按它返回对应语言。
- 衣物名称和示例搭配名称在**创建时**按当时的界面语言生成，之后切换语言不会改名（名称可以手动修改）。
- 新增语言：复制 `en.dart` 翻译后在 `l10n.dart` 的 `AppLanguage` 和 `_tables` 里登记；后端在 `i18n.py` 加对应的表。

## 部署

参见 `deploy/nginx.conf`：Nginx 托管 Web 静态资源、反向代理后端，并统一处理 TLS。后端用 `deploy/wardrobe-api.service` 常驻运行。也可以用 `deploy/docker-compose.yml` 在本地一键启动。

## 文档

- [需求追踪](docs/traceability.md)：每项需求对应的实现与测试
- [测试记录](docs/test-report.md)：可作为论文附件
