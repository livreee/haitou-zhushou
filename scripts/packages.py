"""Shared inputs for building a package and checking it before upload."""

import json
import ntpath
import os
import re
from pathlib import Path, PureWindowsPath


def load_config(path):
    source = Path(path).expanduser().resolve()
    cfg = json.loads(source.read_text(encoding="utf-8-sig"))
    if not isinstance(cfg, dict):
        raise ValueError("配置必须是 JSON 对象")
    cfg["_source"] = source
    for name in ("jobs", "no_email_jobs"):
        if not isinstance(cfg.get(name, []), list) or any(
            not isinstance(job, dict) for job in cfg.get(name, [])
        ):
            raise ValueError(f"{name} 必须是对象数组")
    return cfg


def local_path(cfg, raw):
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("缺少文件或目录路径")
    return (cfg["_source"].parent / Path(raw).expanduser()).resolve()


def material_path(cfg, raw):
    path = local_path(cfg, raw)
    state = os.environ.get("MAIL_STATE_FILE") or cfg.get("state_file")
    if path == cfg["_source"] or (state and path == local_path(cfg, state)):
        raise ValueError("配置和登录态不能作为正文或附件")
    return path


def filename(value):
    if (
        not isinstance(value, str)
        or not value.strip()
        or value != value.strip()
        or value.endswith(".")
        or re.search(r'[<>:"/\\|?*\x00-\x1f]', value)
        or (
            ntpath.isreserved(value)
            if hasattr(ntpath, "isreserved")
            else PureWindowsPath(value).is_reserved()
        )
    ):
        raise ValueError("目录名或邮件主题不能作为安全文件名，请调整后重试")
    return value


def address(value):
    if not isinstance(value, str) or not re.fullmatch(
        r"[a-zA-Z0-9_+%.-]+@[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)+", value
    ):
        raise ValueError("收件人和抄送各支持一个完整邮箱地址")
    return value.casefold()


def folder_for(cfg, job):
    root = local_path(cfg, cfg.get("pack_root"))
    path = root / filename(job.get("folder"))
    if path.is_symlink() or path.resolve() != path:
        raise ValueError("投递目录不能是链接或指向其他目录")
    return path


def paragraphs(cfg, job):
    paras = job.get("paras")
    if not paras and job.get("body_file"):
        paras = material_path(cfg, job["body_file"]).read_text(encoding="utf-8-sig").splitlines()
    if not isinstance(paras, list) or not paras or not all(isinstance(p, str) for p in paras):
        raise ValueError("缺少正文 paras 或 body_file")
    phone = cfg.get("sender_phone")
    if (
        not isinstance(phone, str)
        or len(re.sub(r"\D", "", phone)) < 7
        or not any(phone in p for p in paras)
    ):
        raise ValueError("请填写 sender_phone 并核对正文落款电话")
    link = job.get("github_link")
    if link and (
        not re.fullmatch(r"https://github\.com/[^\s]+", link) or link not in "\n".join(paras)
    ):
        raise ValueError("GitHub 链接与正文不匹配")
    return paras


def attachments(cfg, job):
    """Map the exact outgoing filenames to their original files."""
    address(job.get("to"))
    if job.get("cc"):
        address(job["cc"])
    sources = [(filename(job.get("subject")) + ".pdf", cfg.get("resume_pdf"))]
    if not isinstance(job.get("attach_report", False), bool):
        raise ValueError("attach_report 必须是布尔值")
    if job.get("attach_report"):
        sources.append(("本人报告_", cfg.get("own_report_pdf")))
    extras = job.get("attach_materials", [])
    if not isinstance(extras, list):
        raise ValueError("attach_materials 必须是路径数组")
    sources.extend(("附加材料_", item) for item in extras)
    files = {}
    seen = set()
    for i, (prefix, raw) in enumerate(sources):
        src = material_path(cfg, raw)
        name = prefix + src.name if i else prefix
        if not src.is_file():
            raise ValueError(f"附件不存在，{src.name}")
        if prefix != "附加材料_":
            with src.open("rb") as stream:
                if src.suffix.casefold() != ".pdf" or stream.read(5) != b"%PDF-":
                    raise ValueError("简历和本人报告需要 PDF 扩展名和文件头")
        if name.casefold() in seen or src in files.values():
            raise ValueError("附件重复或输出文件同名")
        files[filename(name)] = src
        seen.add(name.casefold())
    return files


def documents(cfg, job):
    subject = filename(job.get("subject"))
    body = "\n".join(paragraphs(cfg, job))
    info = [
        "岗位：" + job.get("label", job["folder"]),
        "收件人：" + job["to"],
        "抄送：" + (job.get("cc") or "无"),
        "邮件主题：" + subject,
        "本人报告：" + ("附上" if job.get("attach_report") else "无"),
        "GitHub 链接：" + (job.get("github_link") or "无"),
        "附加材料：" + ("、".join(Path(m).name for m in job.get("attach_materials", [])) or "无"),
        "命名格式依据：" + job.get("naming_note", "按 JD 指定格式"),
        "说明：本文件仅记录本地投递包。邮箱草稿状态另行核验。",
    ]
    return {"求职信.txt": f"{subject}\n\n{body}\n", "投递信息.txt": "\n".join(info) + "\n"}


def check_pack(cfg, job):
    """Refuse incomplete, changed or stale packages, including leftover attachments."""
    folder = folder_for(cfg, job)
    files = attachments(cfg, job)
    texts = documents(cfg, job)
    if not folder.is_dir() or set(p.name for p in folder.iterdir()) != files.keys() | texts.keys():
        raise ValueError("投递包缺失或文件清单已变化")
    for name in [*files, *texts]:
        path = folder / name
        if path.is_symlink() or not path.is_file():
            raise ValueError("投递包文件无效")
        if name in files:
            with path.open("rb") as copy, files[name].open("rb") as original:
                while True:
                    chunk = original.read(1024 * 1024)
                    if copy.read(1024 * 1024) != chunk:
                        raise ValueError("附件与原件内容不符")
                    if not chunk:
                        break
        elif path.read_text(encoding="utf-8") != texts[name]:
            raise ValueError("正文或投递信息已变化")
    return [folder / name for name in files]
