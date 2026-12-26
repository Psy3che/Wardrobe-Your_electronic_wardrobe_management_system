"""异步处理任务执行器（6.1 节）。

单个后台工作线程按提交顺序处理任务（NFR-01：批量上传顺序排队，单张失败不影响其余）。
每个阶段独立提交数据库：任一阶段失败，已成功阶段的结果仍然保留。
单张图片设统一超时（6.4），超时后任务标记失败，可重新提交。
"""
from __future__ import annotations

import logging
import queue
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

import cv2
import numpy as np
from PIL import Image

from .. import storage
from ..config import get_settings
from ..database import SessionLocal
from ..models import Clothes, ProcessingJob, utcnow
from ..vocab import CATEGORIES, COLOR_NAMES
from ..i18n import VOCAB_EN
from . import enhancement, quality, recognition, segmentation
from .imaging import compose_rgba, pil_to_bgr

log = logging.getLogger("wardrobe.pipeline")

STAGES = ["validate", "quality", "segmentation", "enhancement", "recognition", "persist"]


class StageTimeout(Exception):
    pass


class JobRunner:
    def __init__(self) -> None:
        self._q: "queue.Queue[Optional[int]]" = queue.Queue()
        self._thread: Optional[threading.Thread] = None
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="stage")
        self._idle = threading.Event()
        self._idle.set()

    # ------------------------------------------------------------ 生命周期
    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._loop, name="job-runner", daemon=True)
        self._thread.start()
        self._requeue_unfinished()

    def stop(self) -> None:
        if self._thread and self._thread.is_alive():
            self._q.put(None)
            self._thread.join(timeout=5)

    def submit(self, job_id: int) -> None:
        self._idle.clear()
        self._q.put(job_id)

    def wait_idle(self, timeout: float = 120) -> bool:
        """测试与演示导入用：等待队列清空。"""
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self._q.unfinished_tasks == 0:
                return True
            time.sleep(0.05)
        return False

    def _requeue_unfinished(self) -> None:
        """服务重启后，把未完成的任务重新入队。"""
        with SessionLocal() as db:
            jobs = db.query(ProcessingJob).filter(ProcessingJob.status.in_(["queued", "running"])).all()
            for j in jobs:
                j.status = "queued"
            db.commit()
            for j in jobs:
                self.submit(j.id)

    def _loop(self) -> None:
        while True:
            job_id = self._q.get()
            try:
                if job_id is None:
                    return
                self.process(job_id)
            except Exception:  # noqa: BLE001
                log.exception("任务 %s 异常", job_id)
            finally:
                self._q.task_done()

    # ------------------------------------------------------------ 执行
    def _run_stage(self, fn: Callable[[], Any], deadline: float) -> Any:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise StageTimeout()
        fut = self._pool.submit(fn)
        try:
            return fut.result(timeout=remaining)
        except FutureTimeout as e:
            raise StageTimeout() from e

    def process(self, job_id: int) -> None:
        s = get_settings()
        db = SessionLocal()
        try:
            job = db.get(ProcessingJob, job_id)
            if job is None or job.status not in ("queued", "running"):
                return
            item = db.get(Clothes, job.clothes_id)
            if item is None:
                return
            job.status, job.started_at = "running", utcnow()
            job.stage_results, job.model_version = {}, {}
            item.processing_status = "processing"
            db.commit()
            params = job.params or {}
            deadline = time.monotonic() + s.job_timeout_seconds
            ctx = _Context(db, job, item, params)
            log.info("任务 %s 开始（衣物 %s，类型 %s）", job.id, item.id, job.kind)

            for stage in ctx.plan():
                job.stage = stage
                db.commit()
                t0 = time.monotonic()
                try:
                    detail = self._run_stage(getattr(ctx, f"stage_{stage}"), deadline)
                    ctx.record(stage, "succeeded", t0, detail)
                except StageTimeout:
                    ctx.record(stage, "failed", t0, {"error": "超时"})
                    ctx.fail(f"处理超时（超过 {s.job_timeout_seconds:g} 秒），已保留完成部分，可重新提交")
                    return
                except Exception as e:  # noqa: BLE001
                    log.exception("任务 %s 阶段 %s 失败", job.id, stage)
                    ctx.record(stage, "failed", t0, {"error": str(e)})
                    if stage in ("validate", "persist"):
                        ctx.fail(f"{stage} 阶段失败：{e}")
                        return
                    ctx.notices.append(f"{_STAGE_CN[stage]}阶段失败（{e}），已跳过")
                db.commit()
            ctx.finish()
            log.info("任务 %s 完成：%s", job.id, job.stage_results)
        finally:
            db.close()


_STAGE_CN = {
    "validate": "接收与校验",
    "quality": "质量判定",
    "segmentation": "衣物分割",
    "enhancement": "增强修复",
    "recognition": "属性识别",
    "persist": "落库建档",
}


class _Context:
    """单个任务在各阶段之间传递的中间结果。"""

    def __init__(self, db, job: ProcessingJob, item: Clothes, params: Dict) -> None:
        self.db, self.job, self.item, self.params = db, job, item, params
        self.bgr: Optional[np.ndarray] = None
        self.mask: Optional[np.ndarray] = None
        self.report: Optional[quality.QualityReport] = None
        self.enh: Optional[enhancement.EnhancementResult] = None
        self.notices: List[str] = []
        self.stem = storage.new_stem()
        self.new_files: Dict[str, str] = {}

    # 计划：完整流程 / 重新分割 / 仅重新增强
    def plan(self) -> List[str]:
        stages = self.params.get("stages")
        if self.job.kind == "reprocess" and stages == ["enhancement"]:
            return ["validate", "enhancement", "persist"]
        return list(STAGES)

    def record(self, stage: str, status: str, t0: float, detail: Optional[Dict]) -> None:
        results = dict(self.job.stage_results or {})
        results[stage] = {"status": status, "duration_ms": int((time.monotonic() - t0) * 1000), **(detail or {})}
        self.job.stage_results = results

    def _version(self, stage: str, value: Any) -> None:
        mv = dict(self.job.model_version or {})
        mv[stage] = value
        self.job.model_version = mv

    # ---------------------------------------------------------- 各阶段
    def stage_validate(self) -> Dict:
        img = storage.load_image(self.item.original_image)
        if img is None:
            raise ValueError("原图缺失")
        self.bgr = pil_to_bgr(img)
        if self.job.kind == "reprocess" and self.params.get("stages") == ["enhancement"]:
            m = storage.load_image(self.item.mask_path)
            if m is None:
                raise ValueError("缺少分割蒙版，请先重新分割")
            self.mask = np.asarray(m.convert("L"))
        return {"size": [int(self.bgr.shape[1]), int(self.bgr.shape[0])]}

    def stage_quality(self) -> Dict:
        try:
            self.report = quality.assess_image(self.bgr)
        except Exception:
            # 表6：指标异常时保守归入建议重拍
            self.report = quality.QualityReport(route="recapture", reasons=["质量指标计算异常"])
            raise
        self._version("quality", "laplacian-histogram-v1")
        return {"sharpness": round(self.report.sharpness, 2), "brightness": round(self.report.brightness, 1)}

    def stage_segmentation(self) -> Dict:
        box = self.params.get("box")
        point = self.params.get("point")
        preset = self.params.get("preset_mask")
        res = None
        if preset and not box and not point:
            # 穿搭照拆分时已经得到这件单品的蒙版，直接沿用；读不到时照常自动分割
            img = storage.load_image(preset)
            if img is not None:
                m = np.asarray(img.convert("L"))
                if m.shape != self.bgr.shape[:2]:
                    m = cv2.resize(m, (self.bgr.shape[1], self.bgr.shape[0]), interpolation=cv2.INTER_LINEAR)
                res = segmentation.SegmentationResult(mask=m, method=self.params.get("preset_method", "outfit-parse"))
            storage.delete_file(preset)
        if res is None:
            res = segmentation.segment(self.bgr, tuple(box) if box else None, tuple(point) if point else None)
        self.mask = res.mask
        self.notices.extend(res.notes)
        self.item.segmentation_method = res.method
        self._version("segmentation", res.method)
        if self.report is not None:
            quality.assess_completeness(self.report, self.mask)
            quality.route(self.report)
            if self.params.get("image_origin") and self.report.route != "pass" and res.method != "none":
                # AI 生成的商品图本身就是完整、清晰的；照片的缺陷已由生成补全，不再建议重拍或增强
                self.report.route = "pass"
                self.report.reasons = []
            self.item.quality_status = self.report.route
            self.item.quality_metrics = self.report.to_dict()
        if res.method == "none":
            self.item.quality_status = "recapture"
        # 保存蒙版与去背景图（中间产物落盘，单阶段失败也不丢）
        self.new_files["mask"] = storage.save_image(self.item.user_id, self.stem, "mask", Image.fromarray(self.mask))
        cut_bgr, cut_alpha = enhancement.to_square_canvas(self.bgr, self.mask)
        self.new_files["cutout"] = storage.save_image(
            self.item.user_id, self.stem, "cutout", compose_rgba(cut_bgr, cut_alpha)
        )
        self._swap("mask_path", "mask")
        self._swap("cutout_image", "cutout")
        self.db.commit()
        return {"method": res.method, "candidates": res.candidates, "route": self.item.quality_status}

    def stage_enhancement(self) -> Dict:
        if self.mask is None:
            raise ValueError("无可用蒙版")
        route = self.item.quality_status
        forced_tier = self.params.get("tier")
        if self.job.kind != "reprocess" and route == "pass":
            self.item.enhancement_mode = "none"
            self._drop("enhanced_image")
            return {"skipped": "质量达标，无需增强"}
        if route == "recapture" and not forced_tier:
            # 不对无法复原的图片强行生成内容（5.2）
            self.item.enhancement_mode = "none"
            self._drop("enhanced_image")
            return {"skipped": "建议重拍，不执行增强"}
        tier = forced_tier or get_settings().enhance_tier
        if route == "recapture":
            tier = "basic"  # 即便用户手动要求，残缺图也只做基础增强，不做局部重绘
        self.enh = enhancement.enhance(self.bgr, self.mask, tier)
        self.notices.extend(self.enh.notes)
        self.item.enhancement_mode = self.enh.mode
        self._version("enhancement", {"tier": tier, "mode": self.enh.mode, **({"full": self.enh.params.get("full", {}).get("backend")} if "full" in self.enh.params else {})})
        self.job.params = {**(self.job.params or {}), "enhancement": self.enh.params}
        if self.enh.mode != "none":
            self.new_files["enhanced"] = storage.save_image(
                self.item.user_id, self.stem, "enhanced", compose_rgba(self.enh.bgr, self.enh.alpha)
            )
            self._swap("enhanced_image", "enhanced")
        else:
            self._drop("enhanced_image")
        self.db.commit()
        return {"mode": self.enh.mode, "fidelity": self.enh.fidelity}

    def stage_recognition(self) -> Dict:
        if self.mask is None:
            raise ValueError("无可用蒙版")
        known: Dict[str, str] = {}
        for f in self.item.user_confirmed or []:
            v = getattr(self.item, f, None)
            if v:
                known[f] = v
        src_bgr, src_mask = self.bgr, self.mask
        if self.enh is not None and self.enh.mode != "none":
            src_bgr, src_mask = self.enh.bgr, self.enh.alpha  # 表6：优先使用增强图
        r = recognition.recognize(src_bgr, src_mask, known, self.params.get("hint"))
        self.item.category, self.item.color, self.item.season = r.category, r.color, r.season
        self.item.color_hex = r.color_hex
        self.item.recognition_confidence = {k: round(v, 3) for k, v in r.confidence.items()}
        self.item.pending_fields = [f for f in r.pending if f not in known]
        if not self.item.name:
            if self.params.get("lang") == "en":
                self.item.name = r.name_hint_en or (
                    f"{VOCAB_EN.get(COLOR_NAMES.get(r.color, ''), '')} {VOCAB_EN.get(CATEGORIES.get(r.category, ''), 'item')}"
                ).strip().capitalize()
            else:
                self.item.name = r.name_hint or f"{COLOR_NAMES.get(r.color, '')}{CATEGORIES.get(r.category, '单品')}"
        self._version("recognition", r.versions)
        if "llm_error" in r.details:
            self.notices.append(f"AI 识别暂不可用（{r.details['llm_error']}），已改用本地算法")
        self.db.commit()
        out = {"category": r.category, "color": r.color, "season": r.season,
               "confidence": r.confidence, "pending": self.item.pending_fields}
        if "llm" in r.details:
            out["llm"] = r.details["llm"]
        return out

    def stage_persist(self) -> Dict:
        best = self.item.enhanced_image or self.item.cutout_image or self.item.original_image
        img = storage.load_image(best)
        if img is not None:
            self.new_files["thumb"] = storage.save_image(self.item.user_id, self.stem, "thumb", storage.make_thumbnail(img))
            self._swap("thumb_path", "thumb")
        self.db.commit()
        return {"thumb": bool(img)}

    # ---------------------------------------------------------- 工具
    def _swap(self, field: str, kind: str) -> None:
        """把字段指向新文件，并删除旧文件（不留副本，6.3）。"""
        old = getattr(self.item, field)
        setattr(self.item, field, self.new_files[kind])
        if old and old != self.new_files[kind]:
            storage.delete_file(old)

    def _drop(self, field: str) -> None:
        old = getattr(self.item, field)
        if old:
            storage.delete_file(old)
        setattr(self.item, field, None)

    def _notice_text(self) -> Optional[str]:
        parts: List[str] = []
        q = self.item.quality_status
        if q == "recapture":
            reasons = "；".join((self.item.quality_metrics or {}).get("reasons", []))
            parts.append(f"建议重拍：{reasons or '主体不完整'}。未执行生成式修复，可手动框选衣物后重新分割。")
        mode = self.item.enhancement_mode
        if mode == "none" and q == "enhance":
            parts.append("当前显示的是未经增强的分割结果。")
        elif mode == "basic_fallback":
            parts.append("局部复原未启用或未通过校验，当前为基础增强结果。")
        if self.item.segmentation_method in ("grabcut", "grabcut+box"):
            parts.append("分割由传统方法（颜色+边缘+GrabCut）生成。")
        if self.item.pending_fields:
            parts.append("部分标签置信度较低，待确认。")
        parts.extend(self.notices)
        # 去重保持顺序
        seen, out = set(), []
        for p in parts:
            if p not in seen:
                seen.add(p)
                out.append(p)
        return "\n".join(out) or None

    def fail(self, message: str) -> None:
        self.job.status, self.job.error, self.job.finished_at = "failed", message, utcnow()
        self.item.processing_status = "failed"
        self.item.processing_notice = (self._notice_text() or "") + ("\n" if self._notice_text() else "") + message
        self.db.commit()

    def finish(self) -> None:
        failed = [k for k, v in (self.job.stage_results or {}).items() if v.get("status") == "failed"]
        self.job.status = "succeeded"
        self.job.error = ("部分阶段失败：" + "、".join(_STAGE_CN[f] for f in failed)) if failed else None
        self.job.finished_at = utcnow()
        self.item.processing_status = "done"
        self.item.processing_notice = self._notice_text()
        self.db.commit()


runner = JobRunner()
