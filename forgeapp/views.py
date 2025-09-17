
# forgeapp/views.py
import os
import io
import json
import uuid
import base64
import pathlib
import re
import hashlib
from typing import List, Dict, Any

from django.http import JsonResponse, HttpRequest
from django.views.decorators.csrf import csrf_exempt
from django.conf import settings

try:
    from PIL import Image
    PIL_OK = True
except Exception:
    PIL_OK = False

from .schema import (
    QUESTION_JSON_SCHEMA,
    build_system_prompt,
    build_user_prompt,
)

# ★ 使用远程(Battle)库的“影子模型”，避免与 forgeapp.models 冲突
from .models_remote import RemoteQuestion, RemoteAsset, RemoteQuestionAssets


# ---------------------------------------------------------------------
# OpenAI 客户端（懒加载）
# ---------------------------------------------------------------------
def get_openai_client():
    key = os.getenv("OPENAI_API_KEY")
    if not key:
        return None
    try:
        from openai import OpenAI
    except Exception:
        return None
    return OpenAI(api_key=key)


def _chat_text_model():
    """
    文本模型名优先读取环境；若设置了 'gpt-5*'，当前 SDK 仍用 gpt-4o 兜底。
    """
    m = os.getenv("OPENAI_TEXT_MODEL", "gpt-4o")
    if m.lower().startswith("gpt-5"):
        return "gpt-4o"
    return m


def _image_model():
    return os.getenv("OPENAI_IMAGE_MODEL", "gpt-4o")


def _temperature():
    try:
        return float(os.getenv("OPENAI_TEMPERATURE", "0.6"))
    except Exception:
        return 0.6


# ---------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------
def health(_request: HttpRequest):
    return JsonResponse({"ok": True, "service": "sat-forge", "version": "1.0-answer-required+repair"})


# ---------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------
def _save_image_b64_to_media(b64_png: str, fn_stem: str) -> str:
    media_root = pathlib.Path(getattr(settings, "MEDIA_ROOT", "./media"))
    media_root.mkdir(parents=True, exist_ok=True)
    raw = base64.b64decode(b64_png)
    path = media_root / f"{fn_stem}.png"
    if PIL_OK:
        img = Image.open(io.BytesIO(raw))
        img.save(path, format="PNG")
    else:
        with open(path, "wb") as f:
            f.write(raw)
    return str(path)


def _targets(subject: str, q_format: str, domains: List[str]) -> List[Dict[str, str]]:
    """
    生成所有要覆盖的组合。
    - rw: 只有 mcq
    - math: mcq/spr/any
    - mixed: 两科合并（rw 仅 mcq；math mcq+spr）
    """
    if subject == "rw":
        d = ["craft_structure", "info_ideas", "conventions", "expression"]
        t = ["mcq"]  # R&W 只有 MCQ
    elif subject == "math":
        d = ["algebra", "advanced_math", "psda", "geometry_trig"]
        if q_format in ("spr",):
            t = ["spr"]
        elif q_format in ("mcq",):
            t = ["mcq"]
        else:
            t = ["mcq", "spr"]
    else:  # mixed
        base = (
            [{"subject": "rw", "domain": x, "q_format": "mcq"}
             for x in ["craft_structure", "info_ideas", "conventions", "expression"]]
            + [{"subject": "math", "domain": x, "q_format": y}
               for x in ["algebra", "advanced_math", "psda", "geometry_trig"]
               for y in ["mcq", "spr"]]
        )
        if domains:
            base = [t for t in base if t["domain"] in domains]
        return base

    tgt = [{"subject": subject, "domain": x, "q_format": y} for x in d for y in t]
    if domains:
        tgt = [t for t in tgt if t["domain"] in domains]
    return tgt


def _mock_items(set_id: str, per_type: int, subject: str, q_format: str,
                domains: List[str]) -> List[Dict[str, Any]]:
    """
    本地 mock 题（快速压测/演示用）。会按 subject/q_format/domains 做过滤。
    id 带上随机后缀，避免同 set_id 重复调用时撞车。
    """
    items: List[Dict[str, Any]] = []

    # R&W craft_structure MCQ
    for i in range(per_type):
        items.append({
            "id": f"{set_id}-RW-CS-{i+1}-{uuid.uuid4().hex[:4]}",
            "subject": "rw", "domain": "craft_structure", "q_format": "mcq",
            "question": "The sentence primarily serves to:",
            "passage_text": "Short naps can enhance memory by allowing the brain to consolidate new information.",
            "choices": ["introduce a finding", "offer a definition", "refute a claim", "present an anecdote"],
            "answer": "A", "answer_spr": None, "difficulty": 2,
            "explanation": "It introduces a research finding.",
            "assets": [], "set_id": set_id,
        })

    # Math MCQ
    for i in range(per_type):
        items.append({
            "id": f"{set_id}-M-ALG-MCQ-{i+1}-{uuid.uuid4().hex[:4]}",
            "subject": "math", "domain": "algebra", "q_format": "mcq",
            "question": "If 3x - 5 = 16, what is x?",
            "passage_text": None,
            "choices": ["7", "5", "11/3", "21"],
            "answer": "A", "answer_spr": None, "difficulty": 2,
            "explanation": "3x=21 → x=7.",
            "assets": [],
            "set_id": set_id,
        })

    # Math SPR
    for i in range(per_type):
        items.append({
            "id": f"{set_id}-M-PSDA-SPR-{i+1}-{uuid.uuid4().hex[:4]}",
            "subject": "math", "domain": "psda", "q_format": "spr",
            "question": "A price increases by 25% from $80. What is the new price?",
            "passage_text": None, "choices": [], "answer": None,
            "answer_spr": {"value": "100", "tolerance": 1e-2, "aliases": ["100.0"], "unit": "usd"},
            "difficulty": 2, "explanation": "80 × 1.25 = 100.",
            "assets": [],
            "set_id": set_id,
        })

    def keep(q):
        if subject != "mixed" and q["subject"] != subject: return False
        if q_format in ("mcq", "spr") and q["q_format"] != q_format: return False
        if domains and q["domain"] not in domains: return False
        return True

    return [q for q in items if keep(q)]


# -------- JSON 解析兜底 --------
_JSON_RE = re.compile(r"\{[\s\S]*\}")

def _parse_json_loose(text: str) -> Dict[str, Any]:
    try:
        return json.loads(text)
    except Exception:
        pass
    m = _JSON_RE.search(text or "")
    if m:
        return json.loads(m.group(0))
    raise ValueError("model did not return valid JSON")


# -------- 指纹（去重） --------
def _fp_for_dedup(it: Dict[str, Any]) -> str:
    stem = (it.get("question") or "").strip()
    subj = it.get("subject") or ""
    dom = it.get("domain") or ""
    qf = it.get("q_format") or ""
    choices = "|".join((it.get("choices") or [])[:4])
    raw = f"{subj}::{dom}::{qf}::{stem}::{choices}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:40]


# ---------------------------------------------------------------------
# 严格输出契约 + 本地修复器（保证 MCQ 必有 A-D 答案；SPR 必有 answer_spr）
# ---------------------------------------------------------------------
STRICT_JSON_RULES = """
You MUST output a single JSON object (no markdown) that matches this contract:

- Always include: "id", "subject", "domain", "q_format", "question", "difficulty".
- For MCQ:
  - Include "choices": array with EXACTLY 4 non-empty strings (options A, B, C, D in order).
  - Include "answer": one of "A","B","C","D" (uppercase).
- For SPR:
  - Include "answer_spr": an object like {"value":"-2/3","tolerance":1e-2,"aliases":["-0.6667"]}.
- Optional: "passage_text", "explanation", "assets".
- Output ONLY the JSON object; no prose, no backticks, no markdown.
"""

_ANS_LETTERS = ("A", "B", "C", "D")

def _pad_trim_choices(it: Dict[str, Any]) -> Dict[str, Any]:
    """确保 MCQ choices 恰好 4 个（多截少补）。"""
    if (it.get("q_format") or "mcq").lower() != "mcq":
        return it
    ch = list(it.get("choices") or [])
    ch = [str(x) for x in ch if str(x).strip()][:4]
    while len(ch) < 4:
        ch.append(f"Option {chr(65+len(ch))}")
    it["choices"] = ch[:4]
    return it

def _ensure_mcq_answer(it: Dict[str, Any]) -> Dict[str, Any]:
    """尽可能从多种字段/文本中推断 MCQ 的正确选项为 A..D。若无法推断则保持缺失。"""
    if (it.get("q_format") or "mcq").lower() != "mcq":
        return it

    ans = (it.get("answer") or "").strip().upper()
    if ans in _ANS_LETTERS:
        it["answer"] = ans
        return it

    ch = it.get("choices") or []
    # 从 index 反推
    for key in ("correct_index", "answer_index"):
        idx = it.get(key)
        if isinstance(idx, int) and 0 <= idx < len(ch):
            it["answer"] = _ANS_LETTERS[idx]
            return it

    # 从“答案文本”等同匹配
    txt = (it.get("correct_choice") or it.get("answer_text") or "").strip()
    if txt:
        for i, opt in enumerate(ch):
            try:
                if str(opt).strip().lower() == txt.lower():
                    it["answer"] = _ANS_LETTERS[i]
                    return it
            except Exception:
                pass

    # 从解释里抓字母
    for key in ("explanation", "solution", "rationale"):
        s = it.get(key) or ""
        m = re.search(r"\b(?:answer|correct(?: choice)?)[\s:]*\(?([ABCD])\)?\b", s, re.I)
        if m:
            it["answer"] = m.group(1).upper()
            return it

    return it

def _need_repair(it: Dict[str, Any]) -> bool:
    qf = (it.get("q_format") or "mcq").lower()
    if qf == "mcq":
        return (it.get("answer") or "").strip().upper() not in _ANS_LETTERS
    if qf == "spr":
        return not isinstance(it.get("answer_spr"), dict) or "value" not in (it.get("answer_spr") or {})
    return False

def _repair_item_with_gpt(it: Dict[str, Any]) -> Dict[str, Any]:
    """
    用一次极简补全调用修复丢字段；失败则返回原样。
    受环境变量控制：FORGE_REPAIR_MISSING=1 时生效（默认开启），修复用温度 0.2 。
    """
    if os.getenv("FORGE_REPAIR_MISSING", "1") != "1":
        return it
    client = get_openai_client()
    if not client:
        return it
    try:
        prompt = (
            "You are a JSON repair assistant for SAT items. "
            "Given a partial item JSON, FIX ONLY missing/invalid fields per the contract. "
            "Return ONE JSON object and nothing else.\n\n"
            f"Contract:\n{STRICT_JSON_RULES}\n\n"
            "Partial item JSON:\n"
            + json.dumps(it, ensure_ascii=False)
        )
        rsp = client.chat.completions.create(
            model=_chat_text_model(),
            temperature=0.2,
            messages=[
                {"role": "system", "content": "You strictly produce valid JSON objects that comply with the SAT item contract."},
                {"role": "user", "content": prompt},
            ],
        )
        fixed = _parse_json_loose(rsp.choices[0].message.content)
        fixed = _pad_trim_choices(fixed)
        fixed = _ensure_mcq_answer(fixed)
        return fixed
    except Exception:
        return it


# ---------------------------------------------------------------------
# 一题生成（Live，带严格约束&本地修复）
# ---------------------------------------------------------------------
def _gen_one_live(client,
                  subject: str,
                  domain: str,
                  q_format: str,
                  include_assets: bool,
                  set_id: str,
                  difficulty,
                  user_guidance: str | None = None) -> Dict[str, Any]:
    system = build_system_prompt()
    variation_seed = f"{set_id}:{subject}:{domain}:{q_format}:{uuid.uuid4().hex[:6]}"

    user = build_user_prompt(
        subject=subject,
        domains=[domain],
        q_format=q_format,
        include_assets=include_assets,
        difficulty=difficulty,
        variation_seed=variation_seed,
        user_guidance=user_guidance,
    )

    rsp = client.chat.completions.create(
        model=_chat_text_model(),
        temperature=_temperature(),
        messages=[
            {"role": "system", "content": system},
            {"role": "system", "content": STRICT_JSON_RULES},
            {"role": "user", "content": "Return ONLY the JSON object, no markdown."},
            {"role": "user", "content": user},
            {"role": "system", "content": json.dumps({"schema_hint": QUESTION_JSON_SCHEMA}, ensure_ascii=False)},
        ],
    )
    content = rsp.choices[0].message.content
    data = _parse_json_loose(content)

    # 基础标准化
    data["id"] = data.get("id") or f"SYN-{uuid.uuid4().hex[:8]}"
    data["set_id"] = set_id
    data = _pad_trim_choices(data)
    data = _ensure_mcq_answer(data)

    # 必要时做一次“修复调用”
    if _need_repair(data):
        data = _repair_item_with_gpt(data)
        data = _ensure_mcq_answer(data)

    return data


# ---------------------------------------------------------------------
# 入库（写 battle_* 表 via Remote*）
# ---------------------------------------------------------------------
def _save_items_to_db(items: List[Dict[str, Any]], include_assets: bool = False) -> Dict[str, Any]:
    created = 0
    reused = 0
    created_ids: List[int] = []
    skipped = 0

    for it in items:
        # 统一标准化 + 补救（再保险）
        it = _pad_trim_choices(it)
        it = _ensure_mcq_answer(it)
        if _need_repair(it):
            it = _repair_item_with_gpt(it)
            it = _ensure_mcq_answer(it)

        # 最终仍不合格时的策略（可用环境变量切换）
        if _need_repair(it) and os.getenv("FORGE_SKIP_INCOMPLETE", "0") == "1":
            skipped += 1
            continue

        fp = _fp_for_dedup(it)
        existing = RemoteQuestion.objects.filter(external_id=fp).first()
        if existing:
            q = existing
            reused += 1
        else:
            subj = it.get("subject") or "rw"
            dom = it.get("domain")
            qf = (it.get("q_format") or "mcq").lower()
            stem = it.get("question") or ""
            passage_text = it.get("passage_text")

            # choices
            A = B = C = D = ""
            if qf == "mcq":
                ch = (it.get("choices") or [])[:4]
                A = ch[0] if len(ch) > 0 else ""
                B = ch[1] if len(ch) > 1 else ""
                C = ch[2] if len(ch) > 2 else ""
                D = ch[3] if len(ch) > 3 else ""

            # answer（MCQ）
            ans = (it.get("answer") or None)
            if isinstance(ans, str):
                ans = ans.strip().upper() or None
                if ans not in ("A", "B", "C", "D"):
                    ans = None

            # difficulty 兼容 list/tuple
            dif = it.get("difficulty")
            if isinstance(dif, (list, tuple)) and len(dif) > 0:
                try:
                    dif = int(round(sum([int(x) for x in dif]) / len(dif)))
                except Exception:
                    dif = 2
            else:
                try:
                    dif = int(dif or 2)
                except Exception:
                    dif = 2

            q = RemoteQuestion.objects.create(
                subject=subj,
                domain=dom,
                q_format=qf,
                set_id=it.get("set_id"),
                question=stem,
                passage_text=passage_text,
                choice_a=A, choice_b=B, choice_c=C, choice_d=D,
                answer=ans if qf == "mcq" else None,
                answer_spr=it.get("answer_spr") if qf == "spr" else None,
                difficulty=dif,
                question_type=dom,  # 兼容旧查询
                explanation=it.get("explanation"),
                external_id=fp,
                is_active=True,
            )
            created += 1
            created_ids.append(q.id)

        # 资产（通常关闭；跨项目路径不一定合适）
        if include_assets:
            for a in (it.get("assets") or []):
                fpath = a.get("file_path")
                if not fpath:
                    continue
                asset = RemoteAsset.objects.create(
                    kind=a.get("kind") or "image",
                    file=fpath,
                    alt_text=(a.get("description") or a.get("prompt") or ""),
                )
                RemoteQuestionAssets.objects.create(question=q, asset=asset)

    return {"created": created, "reused": reused, "skipped": skipped, "created_ids": created_ids}


# ---------------------------------------------------------------------
# /api/generate
# ---------------------------------------------------------------------
@csrf_exempt
def generate_questions(request: HttpRequest):
    """
    body: {
      "subject": "rw|math|mixed",
      "q_format": "mcq|spr|any",
      "domains": [...],
      "per_type_count": 3,
      "include_assets": false,  # 默认 false 提速
      "difficulty": [2,4],
      "set_id": "SYN-...",
      "live": true|false,
      "user_hint": "..."
    }
    """
    if request.method != "POST":
        return JsonResponse({"error": "POST only"}, status=405)

    try:
        body = json.loads(request.body.decode("utf-8") or "{}")
    except Exception:
        body = {}

    subject = body.get("subject", "mixed")
    q_format = body.get("q_format", "any")
    domains = body.get("domains") or []
    per_type = int(body.get("per_type_count", 3))
    include_assets = bool(body.get("include_assets", False))  # 默认 False
    difficulty = body.get("difficulty") or [2, 4]
    set_id = body.get("set_id") or f"SYN-{uuid.uuid4().hex[:8]}"
    live = bool(body.get("live") or (request.GET.get("live") in ("1", "true", "yes")))
    user_hint = body.get("user_hint") or ""

    job_id = str(uuid.uuid4())
    tgts = _targets(subject, q_format, domains)

    if not live:
        items = []
        for t in tgts:
            items.extend(_mock_items(set_id, per_type, t["subject"], t["q_format"], [t["domain"]]))
        save_info = _save_items_to_db(items, include_assets=False)
        return JsonResponse({
            "job_id": job_id, "set_id": set_id, "mode": "mock",
            "count": len(items), **save_info
        })

    client = get_openai_client()
    if not client:
        return JsonResponse({"error": "OPENAI_API_KEY not set"}, status=400)

    try:
        items: List[Dict[str, Any]] = []
        for t in tgts:
            for _ in range(per_type):
                items.append(_gen_one_live(
                    client,
                    subject=t["subject"],
                    domain=t["domain"],
                    q_format=t["q_format"],
                    include_assets=include_assets,
                    set_id=set_id,
                    difficulty=difficulty,
                    user_guidance=user_hint,
                ))
        save_info = _save_items_to_db(items, include_assets=include_assets)
        return JsonResponse({
            "job_id": job_id, "set_id": set_id, "mode": "live",
            "count": len(items), **save_info
        })
    except Exception as e:
        return JsonResponse({"error": f"live-failed: {e}"}, status=500)










'''答案输出不稳
# forgeapp/views.py
import os
import io
import json
import uuid
import base64
import pathlib
import re
import hashlib
from typing import List, Dict, Any

from django.http import JsonResponse, HttpRequest
from django.views.decorators.csrf import csrf_exempt
from django.conf import settings

try:
    from PIL import Image
    PIL_OK = True
except Exception:
    PIL_OK = False

from .schema import (
    QUESTION_JSON_SCHEMA,
    build_system_prompt,
    build_user_prompt,
)

# ★ 这里改为使用 Remote 模型，避免与 forgeapp.models 冲突
from .models_remote import RemoteQuestion, RemoteAsset, RemoteQuestionAssets

# ---------------------------
# OpenAI 客户端（懒加载）
# ---------------------------
def get_openai_client():
    key = os.getenv("OPENAI_API_KEY")
    if not key:
        return None
    try:
        from openai import OpenAI
    except Exception:
        return None
    return OpenAI(api_key=key)

def _chat_text_model():
    m = os.getenv("OPENAI_TEXT_MODEL", "gpt-4o")
    if m.lower().startswith("gpt-5"):
        return "gpt-4o"
    return m

def _image_model():
    return os.getenv("OPENAI_IMAGE_MODEL", "gpt-4o")

def _temperature():
    try:
        return float(os.getenv("OPENAI_TEMPERATURE", "0.6"))
    except Exception:
        return 0.6

# ---------------------------
# Health
# ---------------------------
def health(_request: HttpRequest):
    return JsonResponse({"ok": True, "service": "sat-forge", "version": "0.9-remote-models-renamed"})

# ---------------------------
# Helpers
# ---------------------------
def _save_image_b64_to_media(b64_png: str, fn_stem: str) -> str:
    media_root = pathlib.Path(getattr(settings, "MEDIA_ROOT", "./media"))
    media_root.mkdir(parents=True, exist_ok=True)
    raw = base64.b64decode(b64_png)
    path = media_root / f"{fn_stem}.png"
    if PIL_OK:
        img = Image.open(io.BytesIO(raw))
        img.save(path, format="PNG")
    else:
        with open(path, "wb") as f:
            f.write(raw)
    return str(path)

def _targets(subject: str, q_format: str, domains: List[str]) -> List[Dict[str, str]]:
    if subject == "rw":
        d = ["craft_structure", "info_ideas", "conventions", "expression"]
        t = ["mcq"]
    elif subject == "math":
        d = ["algebra", "advanced_math", "psda", "geometry_trig"]
        if q_format in ("spr",):
            t = ["spr"]
        elif q_format in ("mcq",):
            t = ["mcq"]
        else:
            t = ["mcq", "spr"]
    else:  # mixed
        base = (
            [{"subject": "rw", "domain": x, "q_format": "mcq"}
             for x in ["craft_structure", "info_ideas", "conventions", "expression"]]
            + [{"subject": "math", "domain": x, "q_format": y}
               for x in ["algebra", "advanced_math", "psda", "geometry_trig"]
               for y in ["mcq", "spr"]]
        )
        if domains:
            base = [t for t in base if t["domain"] in domains]
        return base

    tgt = [{"subject": subject, "domain": x, "q_format": y} for x in d for y in t]
    if domains:
        tgt = [t for t in tgt if t["domain"] in domains]
    return tgt

def _mock_items(set_id: str, per_type: int, subject: str, q_format: str,
                domains: List[str]) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    for i in range(per_type):
        items.append({
            "id": f"{set_id}-RW-CS-{i+1}-{uuid.uuid4().hex[:4]}",
            "subject": "rw", "domain": "craft_structure", "q_format": "mcq",
            "question": "The sentence primarily serves to:",
            "passage_text": "Short naps can enhance memory by allowing the brain to consolidate new information.",
            "choices": ["introduce a finding", "offer a definition", "refute a claim", "present an anecdote"],
            "answer": "A", "answer_spr": None, "difficulty": 2,
            "explanation": "It introduces a research finding.",
            "assets": [], "set_id": set_id,
        })
    for i in range(per_type):
        items.append({
            "id": f"{set_id}-M-ALG-MCQ-{i+1}-{uuid.uuid4().hex[:4]}",
            "subject": "math", "domain": "algebra", "q_format": "mcq",
            "question": "If 3x - 5 = 16, what is x?",
            "choices": ["7", "5", "11/3", "21"],
            "answer": "A", "answer_spr": None, "difficulty": 2,
            "explanation": "3x=21 → x=7.",
            "assets": [],
            "set_id": set_id,
        })
    for i in range(per_type):
        items.append({
            "id": f"{set_id}-M-PSDA-SPR-{i+1}-{uuid.uuid4().hex[:4]}",
            "subject": "math", "domain": "psda", "q_format": "spr",
            "question": "A price increases by 25% from $80. What is the new price?",
            "choices": [], "answer": None,
            "answer_spr": {"value": "100", "tolerance": 1e-2, "aliases": ["100.0"], "unit": "usd"},
            "difficulty": 2, "explanation": "80 × 1.25 = 100.",
            "assets": [],
            "set_id": set_id,
        })

    def keep(q):
        if subject != "mixed" and q["subject"] != subject: return False
        if q_format in ("mcq", "spr") and q["q_format"] != q_format: return False
        if domains and q["domain"] not in domains: return False
        return True

    return [q for q in items if keep(q)]

_JSON_RE = re.compile(r"\{[\s\S]*\}")

def _parse_json_loose(text: str) -> Dict[str, Any]:
    try:
        return json.loads(text)
    except Exception:
        pass
    m = _JSON_RE.search(text or "")
    if m:
        return json.loads(m.group(0))
    raise ValueError("model did not return valid JSON")

def _fp_for_dedup(it: Dict[str, Any]) -> str:
    stem = (it.get("question") or "").strip()
    subj = it.get("subject") or ""
    dom = it.get("domain") or ""
    qf = it.get("q_format") or ""
    choices = "|".join((it.get("choices") or [])[:4])
    raw = f"{subj}::{dom}::{qf}::{stem}::{choices}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:40]

def _gen_one_live(client,
                  subject: str,
                  domain: str,
                  q_format: str,
                  include_assets: bool,
                  set_id: str,
                  difficulty,
                  user_guidance: str | None = None) -> Dict[str, Any]:
    system = build_system_prompt()
    variation_seed = f"{set_id}:{subject}:{domain}:{q_format}:{uuid.uuid4().hex[:6]}"
    user = build_user_prompt(
        subject=subject,
        domains=[domain],
        q_format=q_format,
        include_assets=include_assets,
        difficulty=difficulty,
        variation_seed=variation_seed,
        user_guidance=user_guidance,
    )
    rsp = client.chat.completions.create(
        model=_chat_text_model(),
        temperature=_temperature(),
        messages=[
            {"role": "system", "content": system + "\nReturn ONLY raw JSON, no markdown."},
            {"role": "user", "content": user},
            {"role": "system", "content": json.dumps({"schema_hint": QUESTION_JSON_SCHEMA}, ensure_ascii=False)},
        ],
    )
    content = rsp.choices[0].message.content
    data = _parse_json_loose(content)
    data["id"] = data.get("id") or f"SYN-{uuid.uuid4().hex[:8]}"
    data["set_id"] = set_id
    return data

# -------- 入库（写 battle_* 表 via Remote*） --------
def _save_items_to_db(items: List[Dict[str, Any]], include_assets: bool = False) -> Dict[str, Any]:
    created = 0
    reused = 0
    created_ids: List[int] = []

    for it in items:
        fp = _fp_for_dedup(it)
        existing = RemoteQuestion.objects.filter(external_id=fp).first()
        if existing:
            q = existing
            reused += 1
        else:
            subj = it.get("subject") or "rw"
            dom = it.get("domain")
            qf = it.get("q_format") or "mcq"
            stem = it.get("question") or ""
            passage_text = it.get("passage_text")

            A = B = C = D = ""
            if qf == "mcq":
                ch = (it.get("choices") or [])[:4]
                A = ch[0] if len(ch) > 0 else ""
                B = ch[1] if len(ch) > 1 else ""
                C = ch[2] if len(ch) > 2 else ""
                D = ch[3] if len(ch) > 3 else ""

            ans = (it.get("answer") or None)
            if isinstance(ans, str):
                ans = ans.strip().upper() or None
                if ans not in ("A", "B", "C", "D"):
                    ans = None

            q = RemoteQuestion.objects.create(
                subject=subj,
                domain=dom,
                q_format=qf,
                set_id=it.get("set_id"),
                question=stem,
                passage_text=passage_text,
                choice_a=A, choice_b=B, choice_c=C, choice_d=D,
                answer=ans,
                answer_spr=it.get("answer_spr") if qf == "spr" else None,
                difficulty=int(it.get("difficulty") or 2),
                question_type=dom,  # 兼容旧查询
                explanation=it.get("explanation"),
                external_id=fp,
                is_active=True,
            )
            created += 1
            created_ids.append(q.id)

        if include_assets:
            for a in (it.get("assets") or []):
                fpath = a.get("file_path")
                if not fpath:
                    continue
                asset = RemoteAsset.objects.create(
                    kind=a.get("kind") or "image",
                    file=fpath,
                    alt_text=(a.get("description") or a.get("prompt") or ""),
                )
                RemoteQuestionAssets.objects.create(question=q, asset=asset)

    return {"created": created, "reused": reused, "created_ids": created_ids}


# ---------------------------
# /api/generate
# ---------------------------
@csrf_exempt
def generate_questions(request: HttpRequest):
    """
    body: {
      "subject": "rw|math|mixed",
      "q_format": "mcq|spr|any",
      "domains": [...],
      "per_type_count": 3,
      "include_assets": false,  # 默认 false 提速
      "difficulty": [2,4],
      "set_id": "SYN-...",
      "live": true|false,
      "user_hint": "..."
    }
    """
    if request.method != "POST":
        return JsonResponse({"error": "POST only"}, status=405)

    try:
        body = json.loads(request.body.decode("utf-8") or "{}")
    except Exception:
        body = {}

    subject = body.get("subject", "mixed")
    q_format = body.get("q_format", "any")
    domains = body.get("domains") or []
    per_type = int(body.get("per_type_count", 3))
    include_assets = bool(body.get("include_assets", False))  # 默认 False
    difficulty = body.get("difficulty") or [2, 4]
    set_id = body.get("set_id") or f"SYN-{uuid.uuid4().hex[:8]}"
    live = bool(body.get("live") or (request.GET.get("live") in ("1", "true", "yes")))
    user_hint = body.get("user_hint") or ""

    job_id = str(uuid.uuid4())
    tgts = _targets(subject, q_format, domains)

    if not live:
        items = []
        for t in tgts:
            items.extend(_mock_items(set_id, per_type, t["subject"], t["q_format"], [t["domain"]]))
        save_info = _save_items_to_db(items, include_assets=False)
        return JsonResponse({"job_id": job_id, "set_id": set_id, "mode": "mock", "count": len(items), **save_info})

    client = get_openai_client()
    if not client:
        return JsonResponse({"error": "OPENAI_API_KEY not set"}, status=400)

    try:
        items: List[Dict[str, Any]] = []
        for t in tgts:
            for _ in range(per_type):
                items.append(_gen_one_live(
                    client,
                    subject=t["subject"],
                    domain=t["domain"],
                    q_format=t["q_format"],
                    include_assets=include_assets,
                    set_id=set_id,
                    difficulty=difficulty,
                    user_guidance=user_hint,
                ))
        save_info = _save_items_to_db(items, include_assets=include_assets)
        return JsonResponse({"job_id": job_id, "set_id": set_id, "mode": "live", "count": len(items), **save_info})
    except Exception as e:
        return JsonResponse({"error": f"live-failed: {e}"}, status=500)

'''

'''import os
import io
import json
import uuid
import base64
import pathlib
import re
import time
from typing import List, Dict, Any

from django.http import JsonResponse, HttpRequest
from django.views.decorators.csrf import csrf_exempt
from django.conf import settings
from django.db import IntegrityError

try:
    from PIL import Image  # 图片落盘可选
    PIL_OK = True
except Exception:
    PIL_OK = False

from .schema import (
    QUESTION_JSON_SCHEMA,
    build_system_prompt,
    build_user_prompt,
)

from .models import Question, Asset  # 题库与素材模型


# ===========================
# OpenAI 客户端（懒加载）
# ===========================
def get_openai_client():
    key = os.getenv("OPENAI_API_KEY")
    if not key:
        return None
    try:
        from openai import OpenAI
    except Exception:
        return None
    return OpenAI(api_key=key)


def _chat_text_model():
    """
    文本模型名优先读取环境；若设置了 'gpt-5*'，当前 SDK 仍用 gpt-4o 兜底。
    """
    m = os.getenv("OPENAI_TEXT_MODEL", "gpt-4o")
    if m.lower().startswith("gpt-5"):
        return "gpt-4o"
    return m


def _image_model():
    return os.getenv("OPENAI_IMAGE_MODEL", "gpt-4o")


# ===========================
# Health
# ===========================
def health(_request: HttpRequest):
    return JsonResponse({"ok": True, "service": "sat-forge", "version": "0.7-unique-ids"})


# ===========================
# Helpers
# ===========================
def _save_image_b64_to_media(b64_png: str, fn_stem: str) -> str:
    media_root = pathlib.Path(getattr(settings, "MEDIA_ROOT", "./media"))
    media_root.mkdir(parents=True, exist_ok=True)
    raw = base64.b64decode(b64_png)
    path = media_root / f"{fn_stem}.png"
    if PIL_OK:
        img = Image.open(io.BytesIO(raw))
        img.save(path, format="PNG")
    else:
        with open(path, "wb") as f:
            f.write(raw)
    return str(path)


def _unique_id(set_id: str) -> str:
    """后端统一生成唯一的题目 ID。"""
    sid = (set_id or "SYN").strip() or "SYN"
    return f"{sid}-{uuid.uuid4().hex[:8]}"


def _targets(subject: str, q_format: str, domains: List[str]) -> List[Dict[str, str]]:
    """
    根据 subject / q_format / domains 生成所有要覆盖的组合。
    - rw: 只有 mcq
    - math: mcq/spr/any
    - mixed: 两科合并（rw 仅 mcq；math mcq+spr）
    """
    if subject == "rw":
        d = ["craft_structure", "info_ideas", "conventions", "expression"]
        t = ["mcq"]  # R&W 只有 MCQ
    elif subject == "math":
        d = ["algebra", "advanced_math", "psda", "geometry_trig"]
        if q_format in ("spr",):
            t = ["spr"]
        elif q_format in ("mcq",):
            t = ["mcq"]
        else:
            t = ["mcq", "spr"]
    else:  # mixed
        base = (
            [{"subject": "rw", "domain": x, "q_format": "mcq"}
             for x in ["craft_structure", "info_ideas", "conventions", "expression"]]
            + [{"subject": "math", "domain": x, "q_format": y}
               for x in ["algebra", "advanced_math", "psda", "geometry_trig"]
               for y in ["mcq", "spr"]]
        )
        if domains:
            base = [t for t in base if t["domain"] in domains]
        return base

    tgt = [{"subject": subject, "domain": x, "q_format": y} for x in d for y in t]
    if domains:
        tgt = [t for t in tgt if t["domain"] in domains]
    return tgt


def _mock_items(set_id: str, per_type: int, subject: str, q_format: str,
                domains: List[str]) -> List[Dict[str, Any]]:
    """
    本地 mock 题（快速压测/演示用）。会按 subject/q_format/domains 做过滤。
    —— 改动：id 都带上随机后缀，避免同 set_id 重复调用时撞车。
    """
    items: List[Dict[str, Any]] = []

    # R&W craft_structure MCQ
    for i in range(per_type):
        items.append({
            "id": f"{set_id}-RW-CS-{i+1}-{uuid.uuid4().hex[:4]}",
            "subject": "rw", "domain": "craft_structure", "q_format": "mcq",
            "question": "The sentence primarily serves to:",
            "passage_text": "Short naps can enhance memory by allowing the brain to consolidate new information.",
            "choices": ["introduce a finding", "offer a definition", "refute a claim", "present an anecdote"],
            "answer": "A", "answer_spr": None, "difficulty": 2,
            "explanation": "It introduces a research finding.",
            "assets": [], "set_id": set_id,
        })

    # Math MCQ + 表格资产
    for i in range(per_type):
        items.append({
            "id": f"{set_id}-M-ALG-MCQ-{i+1}-{uuid.uuid4().hex[:4]}",
            "subject": "math", "domain": "algebra", "q_format": "mcq",
            "question": "If 3x - 5 = 16, what is x?",
            "passage_text": None,
            "choices": ["7", "5", "11/3", "21"],
            "answer": "A", "answer_spr": None, "difficulty": 2,
            "explanation": "3x=21 → x=7.",
            "assets": [{
                "kind": "table", "role": "data-table", "position": 1,
                "prompt": "Simple two-column table of x and 3x-5 values for integer x near 7",
                "description": "Lookup table reinforcing linear relation",
                "file_path": None
            }],
            "set_id": set_id,
        })

    # Math SPR + 示意图资产
    for i in range(per_type):
        items.append({
            "id": f"{set_id}-M-PSDA-SPR-{i+1}-{uuid.uuid4().hex[:4]}",
            "subject": "math", "domain": "psda", "q_format": "spr",
            "question": "A price increases by 25% from $80. What is the new price?",
            "passage_text": None, "choices": [], "answer": None,
            "answer_spr": {"value": "100", "tolerance": 1e-2, "aliases": ["100.0"], "unit": "usd"},
            "difficulty": 2, "explanation": "80 × 1.25 = 100.",
            "assets": [{
                "kind": "image", "role": "diagram", "position": 1,
                "prompt": "A simple bar chart showing original price 80 and increased price 100",
                "description": "Visualizes 25% increase",
                "file_path": None
            }],
            "set_id": set_id,
        })

    def keep(q):
        if subject != "mixed" and q["subject"] != subject: return False
        if q_format in ("mcq", "spr") and q["q_format"] != q_format: return False
        if domains and q["domain"] not in domains: return False
        return True

    return [q for q in items if keep(q)]


# -------- JSON 解析兜底 --------
_JSON_RE = re.compile(r"\{[\s\S]*\}")


def _parse_json_loose(text: str) -> Dict[str, Any]:
    try:
        return json.loads(text)
    except Exception:
        pass
    m = _JSON_RE.search(text or "")
    if m:
        return json.loads(m.group(0))
    raise ValueError("model did not return valid JSON")


# -------- 一题生成（Chat Completions） --------
# forgeapp/views.py 片段 —— 用下面这个版本覆盖原来的 _gen_one_live 函数

# forgeapp/views.py —— 用此函数覆盖你现有的 _gen_one_live

def _gen_one_live(client,
                  subject: str,
                  domain: str,
                  q_format: str,
                  include_assets: bool,
                  set_id: str,
                  difficulty,
                  user_guidance: str | None = None) -> Dict[str, Any]:
    from .schema import build_system_prompt, build_user_prompt, QUESTION_JSON_SCHEMA
    system = build_system_prompt()

    variation_seed = f"{set_id}:{subject}:{domain}:{q_format}:{uuid.uuid4().hex[:6]}"

    user = build_user_prompt(
        subject=subject,
        domains=[domain],
        q_format=q_format,
        include_assets=include_assets,
        difficulty=difficulty,
        variation_seed=variation_seed,
        user_guidance=user_guidance,   # <-- 新增
    )

    chat_model = _chat_text_model()
    temperature = float(os.getenv("OPENAI_TEMPERATURE", "0.85"))
    presence_penalty = float(os.getenv("OPENAI_PRESENCE_PENALTY", "0.7"))
    frequency_penalty = float(os.getenv("OPENAI_FREQUENCY_PENALTY", "0.5"))

    rsp = client.chat.completions.create(
        model=chat_model,
        temperature=temperature,
        presence_penalty=presence_penalty,
        frequency_penalty=frequency_penalty,
        messages=[
            {"role": "system", "content": system + "\nReturn ONLY raw JSON, no markdown."},
            {"role": "user", "content": user},
            {"role": "system", "content": json.dumps({"schema_hint": QUESTION_JSON_SCHEMA}, ensure_ascii=False)},
        ],
    )
    content = rsp.choices[0].message.content
    data = _parse_json_loose(content)

    # 确保唯一 ID
    data["id"] = _unique_id(set_id)
    data["set_id"] = set_id

    # 可选：生成图像资产（如果 include_assets=true）
    if include_assets and data.get("assets"):
        for i, asset in enumerate(data["assets"]):
            try:
                if asset.get("kind") != "image":
                    continue
                prompt = asset.get("prompt") or asset.get("description") or "diagram for a SAT question"
                img = client.images.generate(
                    model=_image_model(),
                    prompt=prompt,
                    size="1024x1024"
                )
                b64 = img.data[0].b64_json
                file_path = _save_image_b64_to_media(b64, f"{data['id']}_{i}")
                asset["file_path"] = file_path
            except Exception as e:
                asset["file_path"] = None
                asset["gen_error"] = str(e)[:160]

    return data




# -------- 入库工具 --------
def _save_items_to_db(items: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    把 items 列表写入本地题库。
    —— 改动：改用 create + 重试，确保每个条目都能创建成功（即使偶发撞车）。
    返回 {created: int, created_ids: [qid,...]}
    """
    created = 0
    created_ids: List[str] = []

    for it in items:
        base_set = (it.get("set_id") or "SYN").strip() or "SYN"
        # 优先用 it.id，否则后端再造一个
        qid = (it.get("id") or _unique_id(base_set))

        defaults = {
            "subject": it.get("subject"),
            "domain": it.get("domain"),
            "q_format": it.get("q_format"),
            "question": it.get("question", ""),
            "passage_text": it.get("passage_text"),
            "choices": it.get("choices") or [],
            "answer": it.get("answer"),
            "answer_spr": it.get("answer_spr"),
            "difficulty": int(it.get("difficulty") or 2),
            "explanation": it.get("explanation"),
            "set_id": it.get("set_id"),
        }

        created_now = False
        for _ in range(4):  # 最多重试 3 次换新 qid
            try:
                q = Question.objects.create(qid=qid, **defaults)
                created += 1
                created_ids.append(qid)
                created_now = True
                # 资产写入
                assets = it.get("assets") or []
                for idx, a in enumerate(assets):
                    Asset.objects.create(
                        question=q,
                        kind=a.get("kind") or "image",
                        role=a.get("role"),
                        position=a.get("position") or (idx + 1),
                        prompt=a.get("prompt"),
                        description=a.get("description"),
                        file_path=a.get("file_path"),
                    )
                break
            except IntegrityError:
                # qid 撞车 → 换一个再试
                qid = _unique_id(base_set)

        # 如果四次都失败（极罕见），直接跳过
        if not created_now:
            continue

    return {"created": created, "created_ids": created_ids}


# ===========================
# /api/generate
# ===========================
@csrf_exempt
def generate_questions(request: HttpRequest):
    """
    POST /api/generate
    body: {
      "subject": "rw|math|mixed",
      "q_format": "mcq|spr|any",
      "domains": [...],
      "per_type_count": 3,
      "include_assets": true|false,
      "difficulty": [2,4],
      "set_id": "SYN-...",
      "live": true|false,
      "save": true|false   # ← 已忽略，后端始终入库
    }
    """
    if request.method != "POST":
        return JsonResponse({"error": "POST only"}, status=405)

    try:
        body = json.loads(request.body.decode("utf-8") or "{}")
    except Exception:
        body = {}

    subject = body.get("subject", "mixed")
    q_format = body.get("q_format", "any")
    domains = body.get("domains") or []
    per_type = int(body.get("per_type_count", 3))
    include_assets = bool(body.get("include_assets", True))
    difficulty = body.get("difficulty") or [2, 4]   # ← range 或单值
    set_id = body.get("set_id") or f"SYN-{uuid.uuid4().hex[:8]}"
    live = bool(body.get("live") or (request.GET.get("live") in ("1", "true", "yes")))
    save_flag = bool(body.get("save") or (request.GET.get("save") in ("1", "true", "yes")))

    user_hint = body.get("user_hint") or ""         # ← 新增

    job_id = str(uuid.uuid4())

    if not live:
        items = _mock_items(set_id, per_type, subject, q_format, domains)
        saved = _save_items_to_db(items) if save_flag else 0
        return JsonResponse({"job_id": job_id, "set_id": set_id, "items": items, "mode": "mock", "saved": saved})

    client = get_openai_client()
    if not client:
        return JsonResponse({"error": "OPENAI_API_KEY not set"}, status=400)

    try:
        tgts = _targets(subject, q_format, domains)
        items = []
        for t in tgts:
            for _ in range(per_type):
                items.append(_gen_one_live(
                    client,
                    subject=t["subject"],
                    domain=t["domain"],
                    q_format=t["q_format"],
                    include_assets=include_assets,
                    set_id=set_id,
                    difficulty=difficulty,
                    user_guidance=user_hint,    # ← 透传到 prompt
                ))
        saved = _save_items_to_db(items) if save_flag else 0
        return JsonResponse({"job_id": job_id, "set_id": set_id, "items": items, "mode": "live", "saved": saved})
    except Exception as e:
        return JsonResponse({"error": f"live-failed: {e}"}, status=500)


# ===========================
# /api/import-questions  批量入库（供外部或前端使用）
# 需要请求头：Authorization: Bearer <REMOTE_INGEST_TOKEN>
# body: { "items": [ {...}, ... ] }
# ===========================
@csrf_exempt
def import_questions(request: HttpRequest):
    if request.method != "POST":
        return JsonResponse({"error": "POST only"}, status=405)

    token = os.getenv("REMOTE_INGEST_TOKEN") or ""
    auth = request.headers.get("Authorization", "")
    ok = auth.startswith("Bearer ") and auth.split(" ", 1)[1] == token
    if not ok:
        return JsonResponse({"error": "unauthorized"}, status=401)

    try:
        body = json.loads(request.body.decode("utf-8") or "{}")
        items = body.get("items") or []
        save_info = _save_items_to_db(items)
        return JsonResponse({"saved": save_info["created"], "received": len(items), "created_ids": save_info["created_ids"]})
    except Exception as e:
        return JsonResponse({"error": f"import-failed: {e}"}, status=500)
'''



'''# forgeapp/views.py
import os
import io
import json
import uuid
import base64
import pathlib
import re
from typing import List, Dict, Any

from django.http import JsonResponse, HttpRequest
from django.views.decorators.csrf import csrf_exempt
from django.conf import settings

try:
    from PIL import Image  # 图片落盘可选
    PIL_OK = True
except Exception:
    PIL_OK = False

from .schema import (
    QUESTION_JSON_SCHEMA,
    build_system_prompt,
    build_user_prompt,
)

from .models import Question, Asset  # ← 入库

# ---------------------------
# OpenAI 客户端（懒加载）
# ---------------------------
def get_openai_client():
    key = os.getenv("OPENAI_API_KEY")
    if not key:
        return None
    try:
        from openai import OpenAI
    except Exception:
        return None
    return OpenAI(api_key=key)

def _chat_text_model():
    m = os.getenv("OPENAI_TEXT_MODEL", "gpt-4o")
    if m.lower().startswith("gpt-5"):
        return "gpt-4o"
    return m

def _image_model():
    return os.getenv("OPENAI_IMAGE_MODEL", "gpt-4o")

# ---------------------------
# Health
# ---------------------------
def health(_request: HttpRequest):
    return JsonResponse({"ok": True, "service": "sat-forge", "version": "0.4-admin-db"})

# ---------------------------
# Helpers
# ---------------------------
def _save_image_b64_to_media(b64_png: str, fn_stem: str) -> str:
    media_root = pathlib.Path(getattr(settings, "MEDIA_ROOT", "./media"))
    media_root.mkdir(parents=True, exist_ok=True)
    raw = base64.b64decode(b64_png)
    if PIL_OK:
        img = Image.open(io.BytesIO(raw))
        path = media_root / f"{fn_stem}.png"
        img.save(path, format="PNG")
        return str(path)
    path = media_root / f"{fn_stem}.png"
    with open(path, "wb") as f:
        f.write(raw)
    return str(path)

def _targets(subject: str, q_format: str, domains: List[str]) -> List[Dict[str, str]]:
    if subject == "rw":
        d = ["craft_structure", "info_ideas", "conventions", "expression"]
        t = ["mcq"]
    elif subject == "math":
        d = ["algebra", "advanced_math", "psda", "geometry_trig"]
        if q_format in ("spr",):
            t = ["spr"]
        elif q_format in ("mcq",):
            t = ["mcq"]
        else:
            t = ["mcq", "spr"]
    else:  # mixed
        return (
            [{"subject": "rw", "domain": x, "q_format": "mcq"}
             for x in ["craft_structure", "info_ideas", "conventions", "expression"]]
            + [{"subject": "math", "domain": x, "q_format": y}
               for x in ["algebra", "advanced_math", "psda", "geometry_trig"]
               for y in ["mcq", "spr"]]
        )
    tgt = [{"subject": subject, "domain": x, "q_format": y} for x in d for y in t]
    if domains:
        tgt = [t for t in tgt if t["domain"] in domains]
    return tgt

def _mock_items(set_id: str, per_type: int, subject: str, q_format: str,
                domains: List[str]) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []

    # R&W craft_structure MCQ
    for i in range(per_type):
        items.append({
            "id": f"{set_id}-RW-CS-{i+1}",
            "subject": "rw", "domain": "craft_structure", "q_format": "mcq",
            "question": "The sentence primarily serves to:",
            "passage_text": "Short naps can enhance memory by allowing the brain to consolidate new information.",
            "choices": ["introduce a finding", "offer a definition", "refute a claim", "present an anecdote"],
            "answer": "A", "answer_spr": None, "difficulty": 2,
            "explanation": "It introduces a research finding.",
            "assets": [], "set_id": set_id,
        })

    # Math MCQ + 表格资产
    for i in range(per_type):
        items.append({
            "id": f"{set_id}-M-ALG-MCQ-{i+1}",
            "subject": "math", "domain": "algebra", "q_format": "mcq",
            "question": "If 3x - 5 = 16, what is x?",
            "passage_text": None,
            "choices": ["7", "5", "11/3", "21"],
            "answer": "A", "answer_spr": None, "difficulty": 2,
            "explanation": "3x=21 → x=7.",
            "assets": [{
                "kind": "table", "role": "data-table", "position": 1,
                "prompt": "Simple two-column table of x and 3x-5 values for integer x near 7",
                "description": "Lookup table reinforcing linear relation",
                "file_path": None
            }],
            "set_id": set_id,
        })

    # Math SPR + 示意图资产
    for i in range(per_type):
        items.append({
            "id": f"{set_id}-M-PSDA-SPR-{i+1}",
            "subject": "math", "domain": "psda", "q_format": "spr",
            "question": "A price increases by 25% from $80. What is the new price?",
            "passage_text": None, "choices": [], "answer": None,
            "answer_spr": {"value": "100", "tolerance": 1e-2, "aliases": ["100.0"], "unit": "usd"},
            "difficulty": 2, "explanation": "80 × 1.25 = 100.",
            "assets": [{
                "kind": "image", "role": "diagram", "position": 1,
                "prompt": "A simple bar chart showing original price 80 and increased price 100",
                "description": "Visualizes 25% increase",
                "file_path": None
            }],
            "set_id": set_id,
        })

    def keep(q):
        if subject != "mixed" and q["subject"] != subject: return False
        if q_format in ("mcq", "spr") and q["q_format"] != q_format: return False
        if domains and q["domain"] not in domains: return False
        return True

    return [q for q in items if keep(q)]

# -------- JSON 解析兜底 --------
_JSON_RE = re.compile(r"\{[\s\S]*\}")

def _parse_json_loose(text: str) -> Dict[str, Any]:
    try:
        return json.loads(text)
    except Exception:
        pass
    m = _JSON_RE.search(text or "")
    if m:
        return json.loads(m.group(0))
    raise ValueError("model did not return valid JSON")

# -------- 一题生成（Chat Completions） --------
def _gen_one_live(client,
                  subject: str,
                  domain: str,
                  q_format: str,
                  include_assets: bool,
                  set_id: str,
                  difficulty) -> Dict[str, Any]:
    system = build_system_prompt()
    user = build_user_prompt(
        subject=subject,
        domains=[domain],
        q_format=q_format,
        include_assets=include_assets,
        difficulty=difficulty,
    )

    chat_model = _chat_text_model()
    rsp = client.chat.completions.create(
        model=chat_model,
        temperature=0.2,
        messages=[
            {"role": "system", "content": system + "\nReturn ONLY raw JSON, no markdown."},
            {"role": "user", "content": user},
            {"role": "system", "content": json.dumps({"schema_hint": QUESTION_JSON_SCHEMA}, ensure_ascii=False)},
        ],
    )
    content = rsp.choices[0].message.content
    data = _parse_json_loose(content)

    if not data.get("id"):
        data["id"] = f"SYN-{uuid.uuid4().hex[:8]}"
    data["set_id"] = set_id

    # 图片资产（可选）
    if include_assets and data.get("assets"):
        for i, asset in enumerate(data["assets"]):
            try:
                if asset.get("kind") != "image":
                    continue
                prompt = asset.get("prompt") or asset.get("description") or "diagram for a SAT question"
                img = client.images.generate(
                    model=_image_model(),
                    prompt=prompt,
                    size="1024x1024"
                )
                b64 = img.data[0].b64_json
                file_path = _save_image_b64_to_media(b64, f"{data['id']}_{i}")
                asset["file_path"] = file_path
            except Exception as e:
                asset["file_path"] = None
                asset["gen_error"] = str(e)[:160]

    return data

# -------- 入库工具 --------
def _save_items_to_db(items: List[Dict[str, Any]]) -> int:
    """
    把 items 列表写入本地题库。按 qid 去重；若已存在，保留旧记录（不覆盖）。
    返回新创建的条数。
    """
    created = 0
    for it in items:
        qid = it.get("id") or it.get("qid") or f"SYN-{uuid.uuid4().hex[:8]}"
        defaults = {
            "subject": it.get("subject"),
            "domain": it.get("domain"),
            "q_format": it.get("q_format"),
            "question": it.get("question", ""),
            "passage_text": it.get("passage_text"),
            "choices": it.get("choices") or [],
            "answer": it.get("answer"),
            "answer_spr": it.get("answer_spr"),
            "difficulty": int(it.get("difficulty") or 2),
            "explanation": it.get("explanation"),
            "set_id": it.get("set_id"),
        }
        q, was_created = Question.objects.get_or_create(qid=qid, defaults=defaults)
        if was_created:
            created += 1
        else:
            # 如需“更新已有题目”，可改为：for k,v in defaults.items(): setattr(q,k,v); q.save()
            pass

        # 资产写入（若新题或你希望覆盖旧资产，可先清空）
        assets = it.get("assets") or []
        if assets:
            if not was_created:
                q.assets.all().delete()
            for idx, a in enumerate(assets):
                Asset.objects.create(
                    question=q,
                    kind=a.get("kind") or "image",
                    role=a.get("role"),
                    position=a.get("position") or (idx + 1),
                    prompt=a.get("prompt"),
                    description=a.get("description"),
                    file_path=a.get("file_path"),
                )
    return created

# ---------------------------
# /api/generate
# ---------------------------
@csrf_exempt
def generate_questions(request: HttpRequest):
    """
    POST /api/generate
    body: {
      "subject": "rw|math|mixed",
      "q_format": "mcq|spr|any",
      "domains": [...],
      "per_type_count": 3,
      "include_assets": true,
      "difficulty": [2,4],
      "set_id": "SYN-...",
      "live": true,           # true=用 OpenAI；false=mock
      "save": true            # ← 传 true 则生成后自动入库
    }
    """
    if request.method != "POST":
        return JsonResponse({"error": "POST only"}, status=405)

    try:
        body = json.loads(request.body.decode("utf-8") or "{}")
    except Exception:
        body = {}

    subject = body.get("subject", "mixed")
    q_format = body.get("q_format", "any")
    domains = body.get("domains") or []
    per_type = int(body.get("per_type_count", 3))
    include_assets = bool(body.get("include_assets", True))
    difficulty = body.get("difficulty") or [2, 4]
    set_id = body.get("set_id") or f"SYN-{uuid.uuid4().hex[:8]}"
    live = bool(body.get("live") or (request.GET.get("live") in ("1", "true", "yes")))
    save_flag = bool(body.get("save") or (request.GET.get("save") in ("1", "true", "yes")))

    job_id = str(uuid.uuid4())

    if not live:
        try:
            items = _mock_items(set_id, per_type, subject, q_format, domains)
            saved = _save_items_to_db(items) if save_flag else 0
            return JsonResponse({"job_id": job_id, "set_id": set_id, "items": items, "mode": "mock", "saved": saved})
        except Exception as e:
            return JsonResponse({"error": f"mock-failed: {e}"}, status=500)

    client = get_openai_client()
    if not client:
        return JsonResponse({"error": "OPENAI_API_KEY not set"}, status=400)

    try:
        tgts = _targets(subject, q_format, domains)
        items: List[Dict[str, Any]] = []
        for t in tgts:
            for _ in range(per_type):
                items.append(_gen_one_live(
                    client,
                    subject=t["subject"],
                    domain=t["domain"],
                    q_format=t["q_format"],
                    include_assets=include_assets,
                    set_id=set_id,
                    difficulty=difficulty
                ))
        saved = _save_items_to_db(items) if save_flag else 0
        return JsonResponse({"job_id": job_id, "set_id": set_id, "items": items, "mode": "live", "saved": saved})
    except Exception as e:
        return JsonResponse({"error": f"live-failed: {e}"}, status=500)

# ---------------------------
# /api/import-questions  批量入库（供外部或前端使用）
# 需要请求头：Authorization: Bearer <REMOTE_INGEST_TOKEN>
# body: { "items": [ {...}, ... ] }
# ---------------------------
@csrf_exempt
def import_questions(request: HttpRequest):
    if request.method != "POST":
        return JsonResponse({"error": "POST only"}, status=405)

    token = os.getenv("REMOTE_INGEST_TOKEN") or ""
    auth = request.headers.get("Authorization", "")
    ok = auth.startswith("Bearer ") and auth.split(" ", 1)[1] == token
    if not ok:
        return JsonResponse({"error": "unauthorized"}, status=401)

    try:
        body = json.loads(request.body.decode("utf-8") or "{}")
        items = body.get("items") or []
        saved = _save_items_to_db(items)
        return JsonResponse({"saved": saved, "received": len(items)})
    except Exception as e:
        return JsonResponse({"error": f"import-failed: {e}"}, status=500)


'''







'''可工作，未入库
import os
import io
import json
import uuid
import base64
import pathlib
import re
from typing import List, Dict, Any

from django.http import JsonResponse, HttpRequest
from django.views.decorators.csrf import csrf_exempt
from django.conf import settings

try:
    from PIL import Image  # 图片落盘可选
    PIL_OK = True
except Exception:
    PIL_OK = False

# 你在 forgeapp/schema.py 里已定义这些
from .schema import (
    QUESTION_JSON_SCHEMA,
    build_system_prompt,
    build_user_prompt,
)

# ---------------------------
# OpenAI 客户端（懒加载）
# ---------------------------
def get_openai_client():
    key = os.getenv("OPENAI_API_KEY")
    if not key:
        return None
    try:
        from openai import OpenAI
    except Exception:
        return None
    return OpenAI(api_key=key)

def _chat_text_model():
    """把环境里的文本模型映射到 chat 可用的模型；若给了 gpt-5，则回退到 gpt-4o。"""
    m = os.getenv("OPENAI_TEXT_MODEL", "gpt-4o")
    if m.lower().startswith("gpt-5"):
        return "gpt-4o"
    return m

def _image_model():
    return os.getenv("OPENAI_IMAGE_MODEL", "gpt-4o")

# ---------------------------
# Health
# ---------------------------
def health(_request: HttpRequest):
    return JsonResponse({"ok": True, "service": "sat-forge", "version": "0.3-chat"})

# ---------------------------
# Helpers
# ---------------------------
def _save_image_b64_to_media(b64_png: str, fn_stem: str) -> str:
    media_root = pathlib.Path(getattr(settings, "MEDIA_ROOT", "./media"))
    media_root.mkdir(parents=True, exist_ok=True)
    raw = base64.b64decode(b64_png)
    if PIL_OK:
        img = Image.open(io.BytesIO(raw))
        path = media_root / f"{fn_stem}.png"
        img.save(path, format="PNG")
        return str(path)
    # 无 PIL 时直接写入
    path = media_root / f"{fn_stem}.png"
    with open(path, "wb") as f:
        f.write(raw)
    return str(path)

def _targets(subject: str, q_format: str, domains: List[str]) -> List[Dict[str, str]]:
    if subject == "rw":
        d = ["craft_structure", "info_ideas", "conventions", "expression"]
        t = ["mcq"]
    elif subject == "math":
        d = ["algebra", "advanced_math", "psda", "geometry_trig"]
        if q_format in ("spr",):
            t = ["spr"]
        elif q_format in ("mcq",):
            t = ["mcq"]
        else:
            t = ["mcq", "spr"]
    else:  # mixed
        return (
            [{"subject": "rw", "domain": x, "q_format": "mcq"}
             for x in ["craft_structure", "info_ideas", "conventions", "expression"]]
            + [{"subject": "math", "domain": x, "q_format": y}
               for x in ["algebra", "advanced_math", "psda", "geometry_trig"]
               for y in ["mcq", "spr"]]
        )
    tgt = [{"subject": subject, "domain": x, "q_format": y} for x in d for y in t]
    if domains:
        tgt = [t for t in tgt if t["domain"] in domains]
    return tgt

def _mock_items(set_id: str, per_type: int, subject: str, q_format: str,
                domains: List[str]) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []

    # R&W craft_structure MCQ
    for i in range(per_type):
        items.append({
            "id": f"{set_id}-RW-CS-{i+1}",
            "subject": "rw", "domain": "craft_structure", "q_format": "mcq",
            "question": "The sentence primarily serves to:",
            "passage_text": "Short naps can enhance memory by allowing the brain to consolidate new information.",
            "choices": ["introduce a finding", "offer a definition", "refute a claim", "present an anecdote"],
            "answer": "A", "answer_spr": None, "difficulty": 2,
            "explanation": "It introduces a research finding.",
            "assets": [], "set_id": set_id,
        })

    # Math MCQ + 表格资产
    for i in range(per_type):
        items.append({
            "id": f"{set_id}-M-ALG-MCQ-{i+1}",
            "subject": "math", "domain": "algebra", "q_format": "mcq",
            "question": "If 3x - 5 = 16, what is x?",
            "passage_text": None,
            "choices": ["7", "5", "11/3", "21"],
            "answer": "A", "answer_spr": None, "difficulty": 2,
            "explanation": "3x=21 → x=7.",
            "assets": [{
                "kind": "table", "role": "data-table", "position": 1,
                "prompt": "Simple two-column table of x and 3x-5 values for integer x near 7",
                "description": "Lookup table reinforcing linear relation",
                "file_path": None
            }],
            "set_id": set_id,
        })

    # Math SPR + 示意图资产
    for i in range(per_type):
        items.append({
            "id": f"{set_id}-M-PSDA-SPR-{i+1}",
            "subject": "math", "domain": "psda", "q_format": "spr",
            "question": "A price increases by 25% from $80. What is the new price?",
            "passage_text": None, "choices": [], "answer": None,
            "answer_spr": {"value": "100", "tolerance": 1e-2, "aliases": ["100.0"], "unit": "usd"},
            "difficulty": 2, "explanation": "80 × 1.25 = 100.",
            "assets": [{
                "kind": "image", "role": "diagram", "position": 1,
                "prompt": "A simple bar chart showing original price 80 and increased price 100",
                "description": "Visualizes 25% increase",
                "file_path": None
            }],
            "set_id": set_id,
        })

    def keep(q):
        if subject != "mixed" and q["subject"] != subject: return False
        if q_format in ("mcq", "spr") and q["q_format"] != q_format: return False
        if domains and q["domain"] not in domains: return False
        return True

    return [q for q in items if keep(q)]

# -------- JSON 解析兜底 --------
_JSON_RE = re.compile(r"\{[\s\S]*\}")

def _parse_json_loose(text: str) -> Dict[str, Any]:
    """优先直接 json 解析；失败则抓取第一个大括号块再解析。"""
    try:
        return json.loads(text)
    except Exception:
        pass
    m = _JSON_RE.search(text or "")
    if m:
        return json.loads(m.group(0))
    raise ValueError("model did not return valid JSON")

# -------- 真正的一题生成（Chat Completions） --------
def _gen_one_live(client,
                  subject: str,
                  domain: str,
                  q_format: str,
                  include_assets: bool,
                  set_id: str,
                  difficulty) -> Dict[str, Any]:
    system = build_system_prompt()
    user = build_user_prompt(
        subject=subject,
        domains=[domain],
        q_format=q_format,
        include_assets=include_assets,
        difficulty=difficulty,
    )

    chat_model = _chat_text_model()
    rsp = client.chat.completions.create(
        model=chat_model,
        temperature=0.2,
        messages=[
            {"role": "system", "content": system + "\nReturn ONLY raw JSON, no markdown."},
            {"role": "user", "content": user},
            # 追加 schema 说明（非强制参数版本）：让模型严格匹配字段
            {"role": "system", "content": json.dumps({"schema_hint": QUESTION_JSON_SCHEMA}, ensure_ascii=False)},
        ],
    )
    content = rsp.choices[0].message.content
    data = _parse_json_loose(content)

    # 补齐必要字段
    if not data.get("id"):
        data["id"] = f"SYN-{uuid.uuid4().hex[:8]}"
    data["set_id"] = set_id

    # 图片资产（可选）
    if include_assets and data.get("assets"):
        for i, asset in enumerate(data["assets"]):
            try:
                if asset.get("kind") != "image":
                    continue
                prompt = asset.get("prompt") or asset.get("description") or "diagram for a SAT question"
                img = client.images.generate(
                    model=_image_model(),
                    prompt=prompt,
                    size="1024x1024"
                )
                b64 = img.data[0].b64_json
                file_path = _save_image_b64_to_media(b64, f"{data['id']}_{i}")
                asset["file_path"] = file_path
            except Exception as e:
                asset["file_path"] = None
                asset["gen_error"] = str(e)[:160]

    return data

# ---------------------------
# /api/generate
# ---------------------------
@csrf_exempt
def generate_questions(request: HttpRequest):
    """
    POST /api/generate
    body:
    {
      "subject": "rw|math|mixed",
      "q_format": "mcq|spr|any",
      "domains": [...],               # optional
      "per_type_count": 3,
      "include_assets": true,
      "difficulty": [2,4],
      "set_id": "SYN-...",
      "live": true                    # true=用 OpenAI；false=mock
    }
    """
    if request.method != "POST":
        return JsonResponse({"error": "POST only"}, status=405)

    try:
        body = json.loads(request.body.decode("utf-8") or "{}")
    except Exception:
        body = {}

    subject = body.get("subject", "mixed")
    q_format = body.get("q_format", "any")
    domains = body.get("domains") or []
    per_type = int(body.get("per_type_count", 3))
    include_assets = bool(body.get("include_assets", True))
    difficulty = body.get("difficulty") or [2, 4]
    set_id = body.get("set_id") or f"SYN-{uuid.uuid4().hex[:8]}"
    live = bool(body.get("live") or (request.GET.get("live") in ("1", "true", "yes")))

    job_id = str(uuid.uuid4())

    if not live:
        try:
            items = _mock_items(set_id, per_type, subject, q_format, domains)
            return JsonResponse({"job_id": job_id, "set_id": set_id, "items": items, "mode": "mock"})
        except Exception as e:
            return JsonResponse({"error": f"mock-failed: {e}"}, status=500)

    client = get_openai_client()
    if not client:
        return JsonResponse({"error": "OPENAI_API_KEY not set"}, status=400)

    try:
        tgts = _targets(subject, q_format, domains)
        items: List[Dict[str, Any]] = []
        for t in tgts:
            for _ in range(per_type):
                items.append(_gen_one_live(
                    client,
                    subject=t["subject"],
                    domain=t["domain"],
                    q_format=t["q_format"],
                    include_assets=include_assets,
                    set_id=set_id,
                    difficulty=difficulty
                ))
        return JsonResponse({"job_id": job_id, "set_id": set_id, "items": items, "mode": "live"})
    except Exception as e:
        return JsonResponse({"error": f"live-failed: {e}"}, status=500)


'''

'''import os
import io
import json
import uuid
import base64
import pathlib
from typing import List, Dict, Any

from django.http import JsonResponse, HttpRequest
from django.views.decorators.csrf import csrf_exempt
from django.conf import settings

from PIL import Image

# 这些函数/Schema 来自 forgeapp/schema.py
# 若你仍未添加 build_system_prompt / build_user_prompt，请先按上一步补齐。
from .schema import (
    QUESTION_JSON_SCHEMA,
    build_system_prompt,
    build_user_prompt,
)

# ---------------------------------------------------------
# Util: 懒加载 OpenAI 客户端（避免启动时报 env/依赖错误）
# ---------------------------------------------------------
def get_openai_client():
    """
    Returns an initialized OpenAI client if OPENAI_API_KEY is present,
    otherwise returns None.
    """
    key = os.getenv("OPENAI_API_KEY")
    if not key:
        return None
    try:
        from openai import OpenAI  # import here to avoid import error at startup
    except Exception as e:
        # openai 未安装或版本异常
        return None
    return OpenAI(api_key=key)


# ---------------------------------------------------------
# Health
# ---------------------------------------------------------
def health(_request: HttpRequest):
    return JsonResponse({"ok": True, "service": "sat-forge", "version": "0.3"})


# ---------------------------------------------------------
# Helpers
# ---------------------------------------------------------
def _save_image_b64_to_media(b64_png: str, fn_stem: str) -> str:
    """
    将 b64 的 PNG 图落盘到 MEDIA_ROOT/<fn_stem>.png 并返回绝对路径字符串
    """
    media_root = pathlib.Path(getattr(settings, "MEDIA_ROOT", "./media"))
    media_root.mkdir(parents=True, exist_ok=True)
    raw = base64.b64decode(b64_png)
    img = Image.open(io.BytesIO(raw))
    path = media_root / f"{fn_stem}.png"
    img.save(path, format="PNG")
    return str(path)


def _targets(subject: str, q_format: str, domains: List[str]) -> List[Dict[str, str]]:
    """
    根据 subject/q_format/domains 组合出生成的目标列表。
    """
    if subject == "rw":
        d = ["craft_structure", "info_ideas", "conventions", "expression"]
        t = ["mcq"]  # R&W 只支持四选一
    elif subject == "math":
        d = ["algebra", "advanced_math", "psda", "geometry_trig"]
        if q_format in ("spr",):
            t = ["spr"]
        elif q_format in ("mcq",):
            t = ["mcq"]
        else:
            t = ["mcq", "spr"]
    else:  # mixed
        return (
            [{"subject": "rw", "domain": x, "q_format": "mcq"}
             for x in ["craft_structure", "info_ideas", "conventions", "expression"]]
            +
            [{"subject": "math", "domain": x, "q_format": y}
             for x in ["algebra", "advanced_math", "psda", "geometry_trig"]
             for y in ["mcq", "spr"]]
        )
    tgt = [{"subject": subject, "domain": x, "q_format": y} for x in d for y in t]
    if domains:
        tgt = [t for t in tgt if t["domain"] in domains]
    return tgt


def _mock_items(set_id: str, per_type: int, subject: str, q_format: str,
                domains: List[str]) -> List[Dict[str, Any]]:
    """
    构造一批可视化检查用的稳定 Mock 题。
    """
    items: List[Dict[str, Any]] = []

    # R&W craft_structure MCQ
    for i in range(per_type):
        items.append({
            "id": f"{set_id}-RW-CS-{i+1}",
            "subject": "rw",
            "domain": "craft_structure",
            "q_format": "mcq",
            "question": "The sentence primarily serves to:",
            "passage_text": "Short naps can enhance memory by allowing the brain to consolidate new information.",
            "choices": ["introduce a finding", "offer a definition", "refute a claim", "present an anecdote"],
            "answer": "A",
            "answer_spr": None,
            "difficulty": 2,
            "explanation": "It introduces a research finding.",
            "assets": [],
            "set_id": set_id,
        })

    # Math MCQ + 表格资产
    for i in range(per_type):
        items.append({
            "id": f"{set_id}-M-ALG-MCQ-{i+1}",
            "subject": "math",
            "domain": "algebra",
            "q_format": "mcq",
            "question": "If 3x - 5 = 16, what is x?",
            "passage_text": None,
            "choices": ["7", "5", "11/3", "21"],
            "answer": "A",
            "answer_spr": None,
            "difficulty": 2,
            "explanation": "3x=21 → x=7.",
            "assets": [{
                "kind": "table",
                "role": "data-table",
                "position": 1,
                "prompt": "Simple two-column table of x and 3x-5 values for integer x near 7",
                "description": "Lookup table reinforcing linear relation",
                "file_path": None
            }],
            "set_id": set_id,
        })

    # Math SPR + 示意图资产
    for i in range(per_type):
        items.append({
            "id": f"{set_id}-M-PSDA-SPR-{i+1}",
            "subject": "math",
            "domain": "psda",
            "q_format": "spr",
            "question": "A price increases by 25% from $80. What is the new price?",
            "passage_text": None,
            "choices": [],
            "answer": None,
            "answer_spr": {"value": "100", "tolerance": 1e-2, "aliases": ["100.0"], "unit": "usd"},
            "difficulty": 2,
            "explanation": "80 × 1.25 = 100.",
            "assets": [{
                "kind": "image",
                "role": "diagram",
                "position": 1,
                "prompt": "A simple bar chart showing original price 80 and increased price 100",
                "description": "Visualizes 25% increase",
                "file_path": None
            }],
            "set_id": set_id,
        })

    # 简单过滤
    def keep(q):
        if subject != "mixed" and q["subject"] != subject:
            return False
        if q_format in ("mcq", "spr") and q["q_format"] != q_format:
            return False
        if domains and q["domain"] not in domains:
            return False
        return True

    return [q for q in items if keep(q)]


def _extract_json_from_responses(rsp) -> Dict[str, Any]:
    """
    兼容不同 SDK 版本，从 Responses API 返回对象里提取 JSON。
    优先 structured text，其次 output_text。
    """
    try:
        # 新版：rsp.output[0].content[0].text
        if hasattr(rsp, "output") and rsp.output and hasattr(rsp.output[0], "content"):
            text = rsp.output[0].content[0].text
            return json.loads(text)
    except Exception:
        pass
    try:
        # 某些版本提供 output_text 聚合
        if hasattr(rsp, "output_text"):
            return json.loads(rsp.output_text)
    except Exception:
        pass
    # 实在不行：抛错
    raise ValueError("Unable to parse JSON from OpenAI Responses result")


def _gen_one_live(client,
                  subject: str,
                  domain: str,
                  q_format: str,
                  include_assets: bool,
                  set_id: str,
                  difficulty) -> Dict[str, Any]:
    """
    调用 OpenAI Responses API 生成一题，按 JSON Schema 严格结构化。
    需要：forgeapp/schema.py 里定义的 schema 与 prompts。
    """
    system = build_system_prompt()
    user = build_user_prompt(
        subject=subject,
        domains=[domain],
        q_format=q_format,
        include_assets=include_assets,
        difficulty=difficulty,
    )

    # Responses API —— 结构化 JSON 输出
    rsp = client.responses.create(
        model=os.getenv("OPENAI_TEXT_MODEL", "gpt-5"),
        input=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        response_format={
            "type": "json_schema",
            "json_schema": QUESTION_JSON_SCHEMA,
            "strict": True,
        },
    )

    data = _extract_json_from_responses(rsp)

    # 补齐必要字段
    if not data.get("id"):
        data["id"] = f"SYN-{uuid.uuid4().hex[:8]}"
    data["set_id"] = set_id

    # （可选）资产生成：仅处理 kind==image，用 Images API 生成 PNG
    if include_assets and data.get("assets"):
        for i, asset in enumerate(data["assets"]):
            try:
                if asset.get("kind") != "image":
                    continue
                prompt = asset.get("prompt") or asset.get("description") or "diagram for a SAT question"
                img = client.images.generate(
                    model=os.getenv("OPENAI_IMAGE_MODEL", "gpt-image-1"),
                    prompt=prompt,
                    size="1024x1024"
                )
                b64 = img.data[0].b64_json
                file_path = _save_image_b64_to_media(b64, f"{data['id']}_{i}")
                asset["file_path"] = file_path
            except Exception as e:
                # 不中断：标记错误信息
                asset["file_path"] = None
                asset["gen_error"] = str(e)[:160]

    return data


# ---------------------------------------------------------
# API: /api/generate
# ---------------------------------------------------------
@csrf_exempt
def generate_questions(request: HttpRequest):
    """
    POST /api/generate

    body:
    {
      "subject": "rw|math|mixed",
      "q_format": "mcq|spr|any",
      "domains": ["algebra", ...],     # optional
      "per_type_count": 3,
      "include_assets": true,
      "difficulty": [2,4],
      "set_id": "SYN-2025-09-RW-01",
      "live": true                     # true=调用 OpenAI；false/mock
    }
    """
    if request.method != "POST":
        return JsonResponse({"error": "POST only"}, status=405)

    try:
        body = json.loads(request.body.decode("utf-8") or "{}")
    except Exception:
        body = {}

    subject = body.get("subject", "mixed")
    q_format = body.get("q_format", "any")
    domains = body.get("domains") or []
    per_type = int(body.get("per_type_count", 3))
    include_assets = bool(body.get("include_assets", True))
    difficulty = body.get("difficulty") or [2, 4]
    set_id = body.get("set_id") or f"SYN-{uuid.uuid4().hex[:8]}"
    live = bool(body.get("live") or (request.GET.get("live") in ("1", "true", "yes")))

    job_id = str(uuid.uuid4())

    # Mock 模式：不依赖 OpenAI
    if not live:
        try:
            items = _mock_items(set_id, per_type, subject, q_format, domains)
            return JsonResponse({"job_id": job_id, "set_id": set_id, "items": items, "mode": "mock"})
        except Exception as e:
            return JsonResponse({"error": f"mock-failed: {e}"}, status=500)

    # Live 模式：需要 OPENAI_API_KEY 且 openai 包可用
    client = get_openai_client()
    if not client:
        return JsonResponse({"error": "OPENAI_API_KEY not set"}, status=400)

    try:
        tgts = _targets(subject, q_format, domains)
        items: List[Dict[str, Any]] = []
        for t in tgts:
            for _ in range(per_type):
                items.append(_gen_one_live(
                    client,
                    subject=t["subject"],
                    domain=t["domain"],
                    q_format=t["q_format"],
                    include_assets=include_assets,
                    set_id=set_id,
                    difficulty=difficulty
                ))
        return JsonResponse({"job_id": job_id, "set_id": set_id, "items": items, "mode": "live"})
    except Exception as e:
        # 捕获并回传错误（例如 JSON 解析失败、Images API 不可用等）
        return JsonResponse({"error": f"live-failed: {e}"}, status=500)
'''