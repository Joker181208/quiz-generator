"""Build a portable single-file quiz from a canonical bank and JSON config."""

from __future__ import annotations

import argparse
import html
import json
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

if __package__:
    from . import bank_schema
else:  # Allow ``python skills/quiz-builder/scripts/build_quiz.py``.
    import bank_schema

TEMPLATE_PATH = Path(__file__).resolve().parents[1] / "assets" / "quiz_template.html"
CONFIG_STRING_FIELDS = (
    "app_title",
    "mob_title",
    "brand_h1",
    "brand_p",
    "ls_key",
    "exam_iso",
    "exam_label",
    "site_url",
)
CONFIG_BOOL_FIELDS = ("notes", "enable_memo")
PLACEHOLDERS = (
    "__QUESTIONS__",
    "__SEED__",
    "__SEED_TS__",
    "__MEMO__",
    "__ENABLE_MEMO__",
    "__EXAM_TS__",
    "__EXAM_LABEL__",
    "__LS_KEY__",
    "__APP_TAG__",
    "__APP_TITLE__",
    "__MOB_TITLE__",
    "__BRAND_H1__",
    "__BRAND_P__",
    "__NOTES__",
    "__STORAGE_BLOCK__",
    "__SIDEFOOT__",
    "__BOOT_BLOCK__",
)

LOCAL_SIDEFOOT = (
    "记录保存在<b>本浏览器</b> localStorage，离线可用、断点续答。"
    "与平台作答记录相互独立；用「记录中心 → 数据」导出 JSON 可备份。"
)
CLOUD_SIDEFOOT = (
    '<span id="syncNote">记录保存到<b>云端</b>（本浏览器留离线缓存），换设备登录同一账号即同步。</span><br>'
    '<span id="syncBadge">… 连接云端</span>'
)

LOCAL_STORAGE_BLOCK = """let DB = load();
function load(){
  const base = {log:[],sessions:[],marks:[],progress:null,coach:{...COACH_DEFAULT},sched:{},feed:[],lastCoachMsg:null,memo:{},notes:{}};
  try{ const r=localStorage.getItem(LS); if(r){const d=JSON.parse(r); const m=Object.assign(base,d); m.coach=Object.assign({...COACH_DEFAULT},d.coach||{}); return m;} }catch(e){}
  base.log = JSON.parse(JSON.stringify(SEED)); return base;
}
function persist(){ try{ localStorage.setItem(LS, JSON.stringify(DB)); }catch(e){ toast("⚠️ 本地存储写入失败（可能已满）"); } }"""

CLOUD_STORAGE_BLOCK = """const SITE_URL = __SITE_URL__;
const CACHE_KEY = __CACHE_KEY__;
let DB = null; let SERVER_VERSION = 0; let SYNC = 'boot'; let syncTimer = null;
function defaultState(){ return {log:JSON.parse(JSON.stringify(SEED)),sessions:[],marks:[],progress:null,coach:{...COACH_DEFAULT},sched:{},feed:[],lastCoachMsg:null,memo:{},notes:{}}; }
function readCache(){ try{ const r=localStorage.getItem(CACHE_KEY); return r? JSON.parse(r): null; }catch(e){ return null; } }
function writeCache(){ try{ localStorage.setItem(CACHE_KEY, JSON.stringify(DB)); }catch(e){} }
function mergeState(server, local){
  if(!server) return local || defaultState();
  const base = JSON.parse(JSON.stringify(server));
  const have = new Set((base.log||[]).map(e=>e.t+'|'+e.id));
  for(const e of (local?.log||[])){ const k=e.t+'|'+e.id; if(!have.has(k)){ base.log.push(e); have.add(k); } }
  base.log.sort((a,b)=>a.t-b.t);
  base.marks = [...new Set([...(base.marks||[]), ...((local?.marks)||[])])];
  const sm = new Map((base.sessions||[]).map(s=>[s.t,s]));
  for(const s of (local?.sessions||[])) if(!sm.has(s.t)) base.sessions.push(s);
  base.sessions = (base.sessions||[]).sort((a,b)=>b.t-a.t).slice(0,60);
  base.sched = base.sched || {};
  for(const [id,s] of Object.entries(local?.sched||{})){ const cur=base.sched[id]; if(!cur || (s.last||0)>(cur.last||0)) base.sched[id]=s; }
  base.memo = base.memo || {};
  for(const [id,s] of Object.entries(local?.memo||{})){ const cur=base.memo[id]; if(!cur || (s.last||0)>(cur.last||0)) base.memo[id]=s; }
  base.notes = base.notes || {};
  for(const [id,s] of Object.entries(local?.notes||{})){ const cur=base.notes[id]; if(!cur || (s.last||0)>(cur.last||0)) base.notes[id]=s; }
  if(local?.progress && (!base.progress || (local.progress.startedAt||0)>(base.progress.startedAt||0))) base.progress=local.progress;
  base.coach = Object.assign({...COACH_DEFAULT}, base.coach||{});
  base.feed = base.feed || []; base.lastCoachMsg = base.lastCoachMsg || null;
  return base;
}
async function boot(){
  DB = readCache() || defaultState();
  if(location.protocol==='file:'){ SYNC='offline'; writeCache(); render(); updateSyncBadge(); return; }
  render();
  try{
    const r = await fetch('/functions/v1/app/api/state'); if(!r.ok) throw new Error('http');
    const j = await r.json();
    const hadServer = !!j.state; DB = mergeState(j.state, DB); SERVER_VERSION = j.version || 0; SYNC='cloud';
    if(!hadServer) pushSync();
  }catch(e){ SYNC='offline'; }
  writeCache(); render(); updateSyncBadge();
}
function envBanner(){
  let el=document.getElementById('envBanner');
  if(SYNC!=='offline'){ if(el) el.remove(); return; }
  if(!el){
    el=document.createElement('div'); el.id='envBanner';
    el.style.cssText='margin:0 0 14px;padding:12px 14px;border-radius:12px;background:#4a2030;border:1px solid #b0486a;color:#ffdce6;font-size:13.5px;line-height:1.7';
    const host=document.querySelector('.app'); if(host) host.before(el); else document.body.prepend(el);
  }
  if(location.protocol==='file:'){
    el.innerHTML='⚠️ <b>当前是本地预览，不连接云端。</b>作答暂存本机浏览器；正式云端记录请打开正式网址。';
    if(SITE_URL){ const link=document.createElement('a'); link.href=SITE_URL; link.target='_blank'; link.rel='noopener'; link.textContent='打开正式刷题台'; link.style.cssText='margin-left:8px;color:#ffd76a'; el.appendChild(link); }
  }else{
    el.innerHTML='⚠️ <b>云端连接失败。</b> 作答已暂存本浏览器，恢复后自动同步；若持续失败请检查账号登录状态。<button id="envRetry" style="margin-left:8px;padding:4px 12px;border-radius:8px;border:1px solid #b0486a;background:#6d2c44;color:#ffdce6;cursor:pointer">立即重试</button>';
    const b=document.getElementById('envRetry'); if(b) b.onclick=retrySync;
  }
}
function updateSyncBadge(){
  const el=document.getElementById('syncBadge');
  if(el){
    el.textContent = SYNC==='cloud' ? '☁️ 云端已同步' : SYNC==='offline' ? (location.protocol==='file:'?'📴 本地预览·仅暂存本机':'📴 云端暂不可达·暂存本机') : '… 连接云端';
    el.style.color = SYNC==='cloud' ? 'var(--ok)' : 'var(--warn)';
  }
  const note=document.getElementById('syncNote');
  if(note){
    note.innerHTML = SYNC==='cloud' ? '记录保存到<b>云端</b>（本浏览器留离线缓存），换设备登录同一账号即同步。'
      : location.protocol==='file:' ? '⚠️ 本地预览不连云端：此处记录仅暂存本机。'
      : '云端暂不可达：作答暂存本浏览器，恢复后自动同步。';
  }
  envBanner();
}
async function retrySync(){
  if(SYNC==='cloud' || location.protocol==='file:') return;
  try{
    const r = await fetch('/functions/v1/app/api/state'); if(!r.ok) throw new Error('http');
    const j = await r.json(); DB=mergeState(j.state,DB); SERVER_VERSION=j.version||0; SYNC='cloud';
    writeCache(); render(); updateSyncBadge(); pushSync();
  }catch(e){ updateSyncBadge(); }
}
setInterval(()=>{ if(SYNC!=='cloud' && navigator.onLine) retrySync(); }, 15000);
async function pushSync(){
  if(SYNC!=='cloud' || location.protocol==='file:'){ updateSyncBadge(); return; }
  try{
    const r = await fetch('/functions/v1/app/api/state', {method:'PUT', headers:{'content-type':'application/json'}, body: JSON.stringify({state:DB, version:SERVER_VERSION})});
    if(r.status===409){ const g=await fetch('/functions/v1/app/api/state'); const j=await g.json(); DB=mergeState(j.state,DB); SERVER_VERSION=j.version||0; writeCache(); render(); return pushSync(); }
    if(!r.ok) throw new Error('http');
    const j = await r.json(); SERVER_VERSION = j.version; SYNC='cloud';
  }catch(e){ SYNC='offline'; }
  writeCache(); updateSyncBadge();
}
function persist(){ writeCache(); clearTimeout(syncTimer); syncTimer=setTimeout(pushSync, 900); }
window.addEventListener('online', ()=>{ if(SYNC==='offline') retrySync(); });"""


def _validate_config(config: Any) -> dict:
    if not isinstance(config, dict):
        raise ValueError("config 必须是 JSON 对象")
    for field in CONFIG_STRING_FIELDS:
        if field not in config or not isinstance(config[field], str):
            raise ValueError(f"config.{field} 必须为字符串")
    for field in CONFIG_BOOL_FIELDS:
        if field not in config or type(config[field]) is not bool:
            raise ValueError(f"config.{field} 必须为布尔值")
    if not config["ls_key"].strip():
        raise ValueError("config.ls_key 不能为空")
    if config["exam_iso"]:
        try:
            datetime.fromisoformat(config["exam_iso"].replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError("config.exam_iso 必须是 ISO 日期时间或空字符串") from exc
    if config["site_url"]:
        parsed = urlsplit(config["site_url"])
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError("config.site_url 必须是 http(s) URL 或空字符串")
    return config


def _script_json(value: Any) -> str:
    """Serialize JSON without allowing data to terminate its script element."""
    return (
        json.dumps(value, ensure_ascii=False, separators=(",", ":"))
        .replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def _adapt_questions(bank: dict) -> tuple[list[dict], dict]:
    pending = set(bank["pending_review"])
    questions: list[dict] = []
    memo: dict[str, dict] = {}
    for source in bank["questions"]:
        question = {
            "id": source["id"],
            "num": source["no"],
            "type": source["type"],
            "stem": source["stem"],
            "options": [
                {"key": key, "text": text} for key, text in source["options"].items()
            ],
            "answer": list(source["answer"]),
            "answerText": source["answerText"],
            "explanation": source["explanation"],
            "source_page": source["source_page"],
            "review_flags": list(source["review_flags"]),
        }
        if source["id"] in pending and "待复核" not in question["review_flags"]:
            question["review_flags"].append("待复核")
        if source["source_page"] is not None:
            question["sources"] = f"原图第 {source['source_page']} 页"
        questions.append(question)
        if source["type"] == "subject":
            answer = source["answerText"].strip()
            memo[source["id"]] = {
                "fmt": "text",
                "mn": answer,
                "sk": "[[0]]",
                "kw": [{"w": answer, "alt": []}],
            }
    return questions, memo


def build(bank: dict, config: dict, mode: str = "local") -> str:
    """Return a self-contained HTML quiz; canonical inputs are never mutated."""
    if mode not in ("local", "cloud"):
        raise ValueError("mode 必须是 local 或 cloud")
    config = _validate_config(config)
    errors = bank_schema.validate_bank(bank)
    if errors:
        raise ValueError("题库校验失败：\n" + "\n".join(errors))

    questions, memo = _adapt_questions(bank)
    template = TEMPLATE_PATH.read_text(encoding="utf-8")
    missing = [name for name in PLACEHOLDERS if name not in template]
    if missing:
        raise RuntimeError("模板缺少占位符：" + ", ".join(missing))

    app_tag = re.sub(r"[^a-z0-9_]+", "_", config["ls_key"].lower()).strip("_") or "quiz"
    if mode == "cloud":
        cloud_values = {
            "__SITE_URL__": _script_json(config["site_url"]),
            "__CACHE_KEY__": _script_json(config["ls_key"] + "_cache"),
        }
        storage = re.sub(
            r"__SITE_URL__|__CACHE_KEY__",
            lambda match: cloud_values[match.group(0)],
            CLOUD_STORAGE_BLOCK,
        )
        sidefoot = CLOUD_SIDEFOOT
        boot = "boot();"
    else:
        storage = LOCAL_STORAGE_BLOCK
        sidefoot = LOCAL_SIDEFOOT
        boot = "render();"

    replacements = {
        "__QUESTIONS__": _script_json(questions),
        "__SEED__": "[]",
        "__SEED_TS__": "0",
        "__MEMO__": _script_json(memo if config["enable_memo"] else {}),
        "__ENABLE_MEMO__": "true" if config["enable_memo"] else "false",
        "__EXAM_TS__": _script_json(config["exam_iso"]),
        "__EXAM_LABEL__": _script_json(config["exam_label"]),
        "__LS_KEY__": _script_json(config["ls_key"]),
        "__APP_TAG__": _script_json(app_tag),
        "__APP_TITLE__": html.escape(config["app_title"], quote=True),
        "__MOB_TITLE__": html.escape(config["mob_title"], quote=True),
        "__BRAND_H1__": html.escape(config["brand_h1"], quote=True),
        "__BRAND_P__": html.escape(config["brand_p"], quote=True),
        "__NOTES__": "true" if config["notes"] else "false",
        "__STORAGE_BLOCK__": storage,
        "__SIDEFOOT__": sidefoot,
        "__BOOT_BLOCK__": boot,
    }
    unknown = set(re.findall(r"__[A-Z][A-Z0-9_]*__", template)) - replacements.keys()
    if unknown:
        raise RuntimeError("模板包含未知占位符：" + ", ".join(sorted(unknown)))
    return re.sub(
        r"__[A-Z][A-Z0-9_]*__",
        lambda match: replacements[match.group(0)],
        template,
    )


def write_output(content: str, output: str | Path, mode: str = "local") -> Path:
    """Write generated HTML, backing up an existing local target before replacement."""
    if mode not in ("local", "cloud"):
        raise ValueError("mode 必须是 local 或 cloud")
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    if mode == "local" and output.exists():
        backup = output.with_name(f"{output.stem}_v1备份{output.suffix}")
        shutil.copy2(output, backup)
    output.write_text(content, encoding="utf-8")
    return output


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="从 canonical 题库与配置生成单文件刷题页")
    parser.add_argument("bank", type=Path, help="canonical 题库 JSON")
    parser.add_argument("config", type=Path, help="构建配置 JSON")
    parser.add_argument("--mode", choices=("local", "cloud"), default="local")
    parser.add_argument("--out", type=Path, required=True, help="输出 HTML 路径")
    args = parser.parse_args(argv)
    try:
        bank = bank_schema.load_bank(args.bank)
        config = json.loads(args.config.read_text(encoding="utf-8-sig"))
        content = build(bank, config, args.mode)
        output = write_output(content, args.out, args.mode)
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError, RuntimeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(f"OK: {len(bank['questions'])} questions -> {output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
