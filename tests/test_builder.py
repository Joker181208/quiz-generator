import copy
import importlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

build_quiz = importlib.import_module("skills.quiz-builder.scripts.build_quiz")
bank_schema = importlib.import_module("skills.quiz-builder.scripts.bank_schema")

ROOT = Path(__file__).resolve().parents[1]
BANK_PATH = ROOT / "examples/demo-bank.json"
CONFIG_PATH = ROOT / "examples/demo-config.json"
SCRIPT_PATH = ROOT / "skills/quiz-builder/scripts/build_quiz.py"


def load_fixtures():
    bank = bank_schema.load_bank(BANK_PATH)
    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    return bank, config


def embedded_questions(html):
    match = re.search(r"^const QUESTIONS = (.*);$", html, re.MULTILINE)
    if not match:
        raise AssertionError("generated HTML has no QUESTIONS assignment")
    return json.loads(match.group(1))


def embedded_memo(html):
    match = re.search(r"^const MEMO = (.*);$", html, re.MULTILINE)
    if not match:
        raise AssertionError("generated HTML has no MEMO assignment")
    expression = match.group(1)
    if expression.startswith("JSON.parse(") and expression.endswith(")"):
        return json.loads(json.loads(expression[len("JSON.parse(") : -1]))
    return json.loads(expression)


class BuilderTest(unittest.TestCase):
    def test_build_local_embeds_bank_and_title(self):
        bank, cfg = load_fixtures()
        html = build_quiz.build(bank, cfg, "local")
        self.assertIn("示例认证", html)
        self.assertNotIn("__QUESTIONS__", html)
        self.assertIn("localStorage", html)

    def test_canonical_string_ids_and_options_are_adapted_for_template(self):
        bank, cfg = load_fixtures()
        questions = embedded_questions(build_quiz.build(bank, cfg))
        self.assertEqual(
            [question["id"] for question in questions],
            [
                "demo-single-001",
                "demo-single-002",
                "demo-multi-001",
                "demo-judge-001",
                "demo-judge-002",
                "demo-subject-001",
            ],
        )
        self.assertEqual([question["num"] for question in questions], [1, 2, 3, 4, 5, 6])
        self.assertEqual(
            questions[0]["options"],
            [
                {"key": "A", "text": "核对题干、选项与答案"},
                {"key": "B", "text": "直接跳过检查"},
                {"key": "C", "text": "凭猜测选择答案"},
                {"key": "D", "text": "删除题目记录"},
            ],
        )
        self.assertNotIn("no", questions[0])
        self.assertTrue(all(isinstance(question["id"], str) for question in questions))

    def test_all_placeholders_are_replaced_in_both_modes(self):
        bank, cfg = load_fixtures()
        for mode in ("local", "cloud"):
            with self.subTest(mode=mode):
                html = build_quiz.build(bank, cfg, mode)
                self.assertEqual(re.findall(r"__[A-Z][A-Z0-9_]*__", html), [])

    def test_local_mode_uses_local_storage_without_cloud_endpoint(self):
        bank, cfg = load_fixtures()
        html = build_quiz.build(bank, cfg, "local")
        self.assertIn("let DB = load();", html)
        self.assertIn("localStorage.getItem(LS)", html)
        self.assertNotIn("/functions/v1/app/api/state", html)
        self.assertNotIn("async function boot()", html)
        self.assertIn("\nrender();\n</script>", html)

    def test_cloud_mode_keeps_same_origin_function_sync(self):
        bank, cfg = load_fixtures()
        html = build_quiz.build(bank, cfg, "cloud")
        self.assertIn("fetch('/functions/v1/app/api/state')", html)
        self.assertIn("method:'PUT'", html)
        self.assertIn("async function boot()", html)
        self.assertIn("\nboot();\n</script>", html)
        self.assertIn("localStorage", html)
        self.assertNotIn("let DB = load();", html)

    def test_cloud_file_preview_skips_network_and_keeps_banner_outside_main(self):
        bank, cfg = load_fixtures()
        html = build_quiz.build(bank, cfg, "cloud")
        self.assertIn(
            "async function boot(){\n  DB = readCache() || defaultState();\n  if(location.protocol==='file:'){ SYNC='offline'; writeCache(); render(); updateSyncBadge(); return; }",
            html,
        )
        self.assertIn("const host=document.querySelector('.app'); if(host) host.before(el);", html)

    def test_config_values_are_rendered_in_their_intended_contexts(self):
        bank, cfg = load_fixtures()
        cfg.update(
            app_title="自定义标题",
            mob_title="移动标题",
            brand_h1="品牌标题",
            brand_p="品牌说明",
            ls_key="custom_key_v1",
            exam_iso="2027-01-31T09:00:00+08:00",
            exam_label="2027-01-31 09:00",
            site_url="https://example.com/quiz/",
            notes=True,
        )
        html = build_quiz.build(bank, cfg, "cloud")
        for value in (
            "<title>自定义标题</title>",
            "移动标题",
            "<h1>品牌标题</h1>",
            "<p>品牌说明</p>",
            'const LS = "custom_key_v1";',
            'const EXAM_LABEL = "2027-01-31 09:00";',
            'const SITE_URL = "https://example.com/quiz/";',
            "const NOTES = true;",
        ):
            with self.subTest(value=value):
                self.assertIn(value, html)
        self.assertNotIn("2026-11-21 05:59", html)

    def test_embedded_json_and_html_resist_script_injection(self):
        bank, cfg = load_fixtures()
        bank["questions"][0]["stem"] = "</script><script>alert(1)</script>"
        cfg["app_title"] = "</title><script>alert(2)</script>"
        cfg["ls_key"] = 'key";alert(3);//'
        html = build_quiz.build(bank, cfg, "local")
        self.assertNotIn("</script><script>alert(1)</script>", html)
        self.assertNotIn("</title><script>alert(2)</script>", html)
        self.assertNotIn('const LS = "key";alert(3);//";', html)
        self.assertIn("\\u003c/script\\u003e", html)
        self.assertIn("&lt;/title&gt;&lt;script&gt;", html)

    def test_placeholder_like_config_values_are_not_rewritten(self):
        bank, cfg = load_fixtures()
        cfg["site_url"] = "https://example.com/__CACHE_KEY__"
        cfg["ls_key"] = "demo___SITE_URL__"
        html = build_quiz.build(bank, cfg, "cloud")
        self.assertIn('const SITE_URL = "https://example.com/__CACHE_KEY__";', html)
        self.assertIn('const CACHE_KEY = "demo___SITE_URL___cache";', html)

    def test_runtime_interpolation_escapes_bank_controlled_attributes(self):
        bank, cfg = load_fixtures()
        html = build_quiz.build(bank, cfg)
        for unsafe in (
            'data-o="${o.key}"',
            '<span class="k">${o.key}</span>',
            'data-id="${id}"',
            'data-mid="${id}"',
            '${missed.join("、")}',
            '${wrongSel.join("、")}',
            '${e.no}',
        ):
            with self.subTest(fragment=unsafe):
                self.assertNotIn(unsafe, html)

    def test_build_does_not_mutate_inputs_and_is_deterministic(self):
        bank, cfg = load_fixtures()
        original_bank = copy.deepcopy(bank)
        original_cfg = copy.deepcopy(cfg)
        first = build_quiz.build(bank, cfg)
        second = build_quiz.build(bank, cfg)
        self.assertEqual(first, second)
        self.assertEqual(bank, original_bank)
        self.assertEqual(cfg, original_cfg)

    def test_placeholder_like_bank_text_is_not_rewritten(self):
        bank, cfg = load_fixtures()
        bank["questions"][0]["stem"] = "请保留原文 __APP_TITLE__ 与 __SEED_TS__"
        questions = embedded_questions(build_quiz.build(bank, cfg))
        self.assertEqual(questions[0]["stem"], "请保留原文 __APP_TITLE__ 与 __SEED_TS__")

    def test_generated_page_has_no_stale_source_metadata(self):
        bank, cfg = load_fixtures()
        html = build_quiz.build(bank, cfg)
        self.assertNotIn('id="sTotal">350', html)
        self.assertNotIn("2026-11-12", html)
        self.assertNotIn("交给我", html)

    def test_seed_is_empty_and_memo_is_derived_only_when_enabled(self):
        bank, cfg = load_fixtures()
        html = build_quiz.build(bank, cfg, "local")
        self.assertIn("const SEED = [];", html)
        self.assertIn("const SEED_TS = 0;", html)
        memo = embedded_memo(html)
        self.assertEqual(list(memo), ["demo-subject-001"])
        self.assertEqual(memo["demo-subject-001"]["fmt"], "text")
        self.assertEqual(
            memo["demo-subject-001"]["mn"],
            "应逐项检查必填字段，并核对题号、id、题型、答案与解析等信息。",
        )

        cfg["enable_memo"] = False
        disabled = build_quiz.build(bank, cfg, "local")
        self.assertEqual(embedded_memo(disabled), {})
        self.assertIn("const ENABLE_MEMO = false;", disabled)
        self.assertIn('if(!ENABLE_MEMO || !N_SUBJECT) $("mMemo").style.display="none";', disabled)

    def test_pending_review_ids_are_marked_without_changing_source_bank(self):
        bank, cfg = load_fixtures()
        bank["pending_review"] = ["demo-single-001"]
        questions = embedded_questions(build_quiz.build(bank, cfg))
        self.assertIn("待复核", questions[0]["review_flags"])
        self.assertEqual(bank["questions"][0]["review_flags"], [])
        self.assertEqual(questions[1]["review_flags"], [])

    def test_invalid_bank_is_rejected_before_rendering(self):
        bank, cfg = load_fixtures()
        bank["questions"][0]["answer"] = []
        with self.assertRaisesRegex(ValueError, "answer"):
            build_quiz.build(bank, cfg)

    def test_invalid_mode_is_rejected(self):
        bank, cfg = load_fixtures()
        with self.assertRaisesRegex(ValueError, "mode"):
            build_quiz.build(bank, cfg, "preview")

    def test_config_requires_all_fields_with_correct_types(self):
        bank, cfg = load_fixtures()
        cases = (
            ("missing", lambda value: value.pop("notes"), "notes"),
            ("wrong boolean", lambda value: value.update(enable_memo="true"), "enable_memo"),
            ("wrong string", lambda value: value.update(app_title=1), "app_title"),
            ("empty key", lambda value: value.update(ls_key=""), "ls_key"),
            ("unsafe url", lambda value: value.update(site_url="javascript:alert(1)"), "site_url"),
        )
        for name, mutate, field in cases:
            with self.subTest(name=name):
                invalid = copy.deepcopy(cfg)
                mutate(invalid)
                with self.assertRaisesRegex(ValueError, field):
                    build_quiz.build(bank, invalid)

    def test_local_output_backs_up_existing_file(self):
        bank, cfg = load_fixtures()
        html = build_quiz.build(bank, cfg, "local")
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "quiz.html"
            output.write_text("old generated quiz", encoding="utf-8")
            result = build_quiz.write_output(html, output, "local")
            backup = Path(directory) / "quiz_v1备份.html"
            self.assertEqual(result, output)
            self.assertEqual(output.read_text(encoding="utf-8"), html)
            self.assertEqual(backup.read_text(encoding="utf-8"), "old generated quiz")

    def test_cloud_output_does_not_create_backup(self):
        bank, cfg = load_fixtures()
        html = build_quiz.build(bank, cfg, "cloud")
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "index.html"
            output.write_text("old cloud quiz", encoding="utf-8")
            build_quiz.write_output(html, output, "cloud")
            self.assertEqual(output.read_text(encoding="utf-8"), html)
            self.assertFalse((Path(directory) / "index_v1备份.html").exists())

    def test_cli_is_portable_and_creates_local_backup(self):
        with tempfile.TemporaryDirectory() as directory:
            portable = Path(directory) / "portable"
            scripts = portable / "skills/quiz-builder/scripts"
            assets = portable / "skills/quiz-builder/assets"
            scripts.mkdir(parents=True)
            shutil.copytree(ROOT / "skills/quiz-builder/assets", assets)
            shutil.copy2(SCRIPT_PATH, scripts / "build_quiz.py")
            shutil.copy2(ROOT / "skills/quiz-builder/scripts/bank_schema.py", scripts / "bank_schema.py")
            output = portable / "dist/quiz.html"
            output.parent.mkdir()
            output.write_text("previous", encoding="utf-8")
            result = subprocess.run(
                [
                    sys.executable,
                    str(scripts / "build_quiz.py"),
                    str(BANK_PATH),
                    str(CONFIG_PATH),
                    "--mode",
                    "local",
                    "--out",
                    str(output),
                ],
                cwd=directory,
                text=True,
                encoding="utf-8",
                capture_output=True,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stderr, "")
            self.assertIn("示例认证", output.read_text(encoding="utf-8"))
            self.assertEqual((output.parent / "quiz_v1备份.html").read_text(encoding="utf-8"), "previous")


DOM_STUB = r"""
const assert = require("node:assert/strict");
const elements = new Map();
let created = 0;
function makeElement(id){
  const classes = new Set();
  return {
    id, style:{}, dataset:{}, innerHTML:"", textContent:"", value:"", disabled:false, onclick:null,
    classList:{
      add:c=>classes.add(c), remove:c=>classes.delete(c), contains:c=>classes.has(c),
      toggle:(c,on)=>on?classes.add(c):classes.delete(c)
    },
    appendChild(){}, before(){}, remove(){}, querySelectorAll(){return [];},
    click(){ if(this.onclick) this.onclick(); }
  };
}
function element(id){
  if(!elements.has(id)) elements.set(id, makeElement(id));
  return elements.get(id);
}
const document = {
  getElementById:element,
  querySelector:selector=>selector===".app"?element("app"):null,
  querySelectorAll:()=>[],
  createElement:tag=>makeElement(`created-${++created}-${tag}`),
  addEventListener(){},
  body:{prepend(){}}
};
const stored = new Map();
const localStorage = {
  getItem:key=>stored.has(key)?stored.get(key):null,
  setItem:(key,value)=>stored.set(key,String(value))
};
const location = {protocol:"file:"};
const navigator = {onLine:true};
const window = {addEventListener(){}};
const confirm = ()=>true;
function setInterval(){ return 0; }
function setTimeout(){ return 0; }
function clearTimeout(){}
"""


@unittest.skipUnless(shutil.which("node"), "Node.js is required for template runtime tests")
class TemplateRuntimeTest(unittest.TestCase):
    def run_template(self, html, assertions):
        match = re.search(r"<script>(.*?)</script>", html, re.DOTALL)
        self.assertIsNotNone(match, "generated HTML has no script block")
        source = DOM_STUB + "\n" + match.group(1) + "\n" + assertions
        result = subprocess.run(
            [shutil.which("node"), "-"],
            input=source,
            text=True,
            encoding="utf-8",
            capture_output=True,
            check=False,
        )
        self.assertEqual(
            result.returncode,
            0,
            f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}",
        )

    def test_local_reload_preserves_coach_settings(self):
        bank, cfg = load_fixtures()
        html = build_quiz.build(bank, cfg)
        self.run_template(
            html,
            """
DB.coach.budget=180;
DB.coach.mastery=4;
persist();
DB=load();
assert.equal(DB.coach.budget,180);
assert.equal(DB.coach.mastery,4);
""",
        )

    def test_reserved_ids_work_in_lookups_sessions_and_unseen_scope(self):
        bank, cfg = load_fixtures()
        reserved = ["constructor", "__proto__", "toString", "hasOwnProperty"]
        for index, question_id in zip((0, 1, 2, 5), reserved):
            bank["questions"][index]["id"] = question_id
        html = build_quiz.build(bank, cfg)
        self.run_template(
            html,
            """
UI.scope="unseen";
assert.deepEqual([...poolIds()].sort(), QUESTIONS.map(q=>q.id).sort());
assert.equal(Object.getPrototypeOf(stats().days),null);
for(const id of RESERVED_IDS){
  const q=QUESTIONS.find(item=>item.id===id);
  startSession([id],"practice");
  assert.ok($("main").innerHTML.includes(q.stem), `session failed for ${id}`);
  renderHome();
}
""".replace("RESERVED_IDS", json.dumps(reserved)),
        )

    def test_reserved_id_schedule_and_notes_writes_do_not_change_prototypes(self):
        bank, cfg = load_fixtures()
        bank["questions"][0]["id"] = "__proto__"
        html = build_quiz.build(bank, cfg)
        self.run_template(
            html,
            """
const id="__proto__", q=QUESTIONS[0];
coachOnAnswer(q,true);
assert.ok(Object.hasOwn(DB.sched,id));
assert.equal(DB.sched[id].seen,1);
startSession([id],"practice");
reveal(q);
renderQuiz();
$("noteTa").value="保留字笔记";
$("noteSave").onclick();
assert.ok(Object.hasOwn(DB.notes,id));
assert.equal(DB.notes[id].text,"保留字笔记");
DB=load();
assert.ok(Object.hasOwn(DB.sched,id));
assert.equal(DB.sched[id].seen,2);
assert.ok(Object.hasOwn(DB.notes,id));
assert.equal(DB.notes[id].text,"保留字笔记");
assert.equal(Object.prototype.seen,undefined);
assert.equal(Object.prototype.text,undefined);
""",
        )

    def test_reserved_subject_ids_read_and_write_memo_progress_safely(self):
        for question_id in ("__proto__", "constructor"):
            with self.subTest(question_id=question_id):
                bank, cfg = load_fixtures()
                subject = next(q for q in bank["questions"] if q["type"] == "subject")
                subject["id"] = question_id
                html = build_quiz.build(bank, cfg)
                self.run_template(
                    html,
                    """
const id=RESERVED_ID, q=QUESTIONS.find(item=>item.type==="subject");
assert.equal(memoGet(id).stage,0);
startMemo(id,1);
MS.inputs=[q.answerText];
memoCheck();
assert.equal(MS.graded.pass,true);
assert.ok(Object.hasOwn(DB.memo,id));
assert.equal(DB.memo[id].stage,1);
DB=load();
assert.ok(Object.hasOwn(DB.memo,id));
assert.equal(DB.memo[id].stage,1);
assert.equal(Object.getPrototypeOf(DB.memo),null);
assert.equal(Object.prototype.stage,undefined);
assert.equal(Object.stage,undefined);
""".replace("RESERVED_ID", json.dumps(question_id)),
                )

    def test_cloud_merge_preserves_reserved_id_entries_without_inherited_values(self):
        bank, cfg = load_fixtures()
        reserved = ["constructor", "__proto__", "toString", "hasOwnProperty"]
        for index, question_id in zip((0, 1, 2, 5), reserved):
            bank["questions"][index]["id"] = question_id
        html = build_quiz.build(bank, cfg, "cloud")
        self.run_template(
            html,
            """
const server={log:[],sessions:[],marks:[],sched:{},memo:{},notes:{},coach:{...COACH_DEFAULT}};
const local={
  ...server,
  sched:JSON.parse('{"__proto__":{"last":20,"seen":2},"constructor":{"last":30,"seen":3}}'),
  memo:JSON.parse('{"__proto__":{"last":40,"stage":1},"constructor":{"last":50,"stage":2}}'),
  notes:JSON.parse('{"__proto__":{"last":60,"text":"proto"},"constructor":{"last":70,"text":"ctor"}}')
};
const merged=mergeState(server,local);
for(const name of ["sched","memo","notes"]){
  assert.ok(Object.hasOwn(merged[name],"__proto__"), `${name} lost __proto__`);
  assert.ok(Object.hasOwn(merged[name],"constructor"), `${name} lost constructor`);
  assert.equal(Object.getPrototypeOf(merged[name]),null);
}
assert.equal(merged.sched.__proto__.last,20);
assert.equal(merged.sched.constructor.last,30);
assert.equal(merged.memo.__proto__.last,40);
assert.equal(merged.memo.constructor.last,50);
assert.equal(merged.notes.__proto__.text,"proto");
assert.equal(merged.notes.constructor.text,"ctor");
server.sched=JSON.parse('{"constructor":{"last":40,"seen":9}}');
assert.equal(mergeState(server,local).sched.constructor.last,40);
""",
        )

    def test_multi_select_uses_equal_counts_and_mutual_set_containment(self):
        bank, cfg = load_fixtures()
        html = build_quiz.build(bank, cfg)
        self.run_template(
            html,
            """
const q={type:"multi",answer:["A","BC"]};
assert.equal(isCorrect(q,{sel:["A","BC"]}),true);
assert.equal(isCorrect(q,{sel:["BC","A"]}),true);
assert.equal(isCorrect(q,{sel:["AB","C"]}),false);
assert.equal(isCorrect(q,{sel:["A"]}),false);
assert.equal(isCorrect(q,{sel:[]}),false);
""",
        )

    def test_exam_subject_stays_silent_until_one_idempotent_submit(self):
        bank, cfg = load_fixtures()
        subject = next(question for question in bank["questions"] if question["type"] == "subject")
        html = build_quiz.build(bank, cfg)
        self.run_template(
            html,
            """
const id=SUBJECT_ID, q=byId[id];
startSession([id],"exam");
getAns(id).text="我的答案";
saveProgress();
assert.equal(DB.log.length,0);
assert.equal(DB.sessions.length,0);
assert.ok(!$("main").innerHTML.includes("对照参考答案"));
assert.ok(!$("main").innerHTML.includes(q.answerText));
assert.ok(!$("main").innerHTML.includes("我写对了"));
assert.ok(!$("main").innerHTML.includes("我写漏/写错了"));
submitExam();
submitExam();
assert.equal(DB.log.length,1);
assert.equal(DB.log[0].id,id);
assert.equal(DB.log[0].mode,"exam");
assert.equal(DB.sessions.length,1);
assert.equal(DB.sessions[0].total,1);
assert.equal(DB.sessions[0].right,0);
assert.equal(DB.progress,null);
assert.ok($("main").innerHTML.includes(q.answerText));
""".replace("SUBJECT_ID", json.dumps(subject["id"])),
        )

    def test_resumed_exam_hides_previously_revealed_answers_until_submit(self):
        bank, cfg = load_fixtures()
        subject = next(question for question in bank["questions"] if question["type"] == "subject")
        html = build_quiz.build(bank, cfg)
        self.run_template(
            html,
            """
const id=SUBJECT_ID, q=byId[id];
localStorage.setItem(LS,JSON.stringify({progress:{order:[id],cur:0,mode:"exam",answers:{[id]:{text:"旧答案",revealed:true,ok:true}},startedAt:1}}));
DB=load(); resume();
assert.equal(S.submitted,false);
assert.equal(getAns(id).revealed,false);
assert.equal(getAns(id).ok,null);
assert.equal(DB.log.length,0);
assert.ok(!$("main").innerHTML.includes(q.answerText));
assert.ok(!$("main").innerHTML.includes("我写对了"));
""".replace("SUBJECT_ID", json.dumps(subject["id"])),
        )

    def test_exam_subject_review_self_grades_without_duplicate_logs_or_sessions(self):
        bank, cfg = load_fixtures()
        subject = next(question for question in bank["questions"] if question["type"] == "subject")
        html = build_quiz.build(bank, cfg)
        self.run_template(
            html,
            """
const id=SUBJECT_ID, q=byId[id];
startSession([id],"exam");
getAns(id).text="我的答案";
submitExam();
assert.equal(S.submitted,true);
S.cur=0; UI.screen="quiz"; renderQuiz();
assert.equal(S.mode,"exam");
assert.ok($("main").innerHTML.includes("参考答案"));
assert.ok($("main").innerHTML.includes("我写对了"));
$("selfOk").onclick();
$("selfOk").onclick();
assert.equal(DB.log.length,1);
assert.equal(DB.log[0].ok,true);
assert.equal(DB.sessions.length,1);
assert.equal(DB.sessions[0].right,1);
assert.equal(DB.sched[id].seen,1);
renderResult(S.lastOk);
assert.equal(S.lastOk,1);
""".replace("SUBJECT_ID", json.dumps(subject["id"])),
        )

    def test_bank_evolution_filters_unknown_ids_and_clears_empty_progress(self):
        bank, cfg = load_fixtures()
        bank["questions"] = bank["questions"][:1]
        bank["counts"].update(total=1, single=1, multi=0, judge=0, subject=0)
        html = build_quiz.build(bank, cfg)
        self.run_template(
            html,
            """
const known=QUESTIONS[0].id;
const stale={
  log:[{t:1,id:known,ok:true},{t:2,id:"removed",ok:false}],
  sessions:[{t:3,mode:"practice",total:2,right:1}],
  marks:[known,"removed",known],
  sched:{[known]:{seen:1},removed:{seen:2}},
  memo:{removed:{stage:3}}, notes:{removed:{text:"旧题"}},
  progress:{order:["removed"],cur:0,answers:{removed:{sel:["A"]}},mode:"practice"}
};
const cleaned=normalizeState(stale);
assert.deepEqual(cleaned.log.map(e=>e.id),[known]);
assert.deepEqual(cleaned.marks,[known]);
assert.deepEqual(Object.keys(cleaned.sched),[known]);
assert.deepEqual(Object.keys(cleaned.memo),[]);
assert.deepEqual(Object.keys(cleaned.notes),[]);
assert.equal(cleaned.progress,null);
localStorage.setItem(LS,JSON.stringify(stale));
DB=load();
assert.equal(DB.progress,null);
assert.ok(!Object.hasOwn(DB.sched,"removed"));
S=DB.progress; UI.screen="quiz"; resume();
assert.equal(S,null);
""",
        )

    def test_cloud_merge_filters_unknown_ids_and_sanitizes_both_progress_records(self):
        bank, cfg = load_fixtures()
        bank["questions"] = bank["questions"][:1]
        bank["counts"].update(total=1, single=1, multi=0, judge=0, subject=0)
        html = build_quiz.build(bank, cfg, "cloud")
        self.run_template(
            html,
            """
const known=QUESTIONS[0].id;
const makeState=startedAt=>({
  log:[{t:startedAt,id:"removed",ok:false},{t:startedAt+1,id:known,ok:true}],
  sessions:[], marks:["removed",known], sched:{removed:{seen:1}}, memo:{}, notes:{removed:{text:"旧"}},
  progress:{order:["removed",known],cur:9,startedAt,answers:{removed:{sel:["A"]},[known]:{sel:["A"],revealed:false}},mode:"practice"}
});
const merged=mergeState(makeState(10),makeState(20));
assert.deepEqual(merged.log.map(e=>e.id),[known,known]);
assert.deepEqual(merged.marks,[known]);
assert.deepEqual(Object.keys(merged.sched),[]);
assert.deepEqual(Object.keys(merged.notes),[]);
assert.deepEqual(merged.progress.order,[known]);
assert.equal(merged.progress.cur,0);
assert.deepEqual(Object.keys(merged.progress.answers),[known]);
const empty=mergeState(null,{log:[],sessions:[],marks:[],sched:{},progress:{order:["removed"],answers:{removed:{}}}});
assert.equal(empty.progress,null);
""",
        )

    def test_coach_non_final_wrong_answer_moves_id_and_discards_old_answer(self):
        bank, cfg = load_fixtures()
        first = next(question for question in bank["questions"] if question["type"] == "single")
        second = next(question for question in bank["questions"] if question["id"] != first["id"])
        html = build_quiz.build(bank, cfg)
        self.run_template(
            html,
            """
DB.coach.auto=false; DB.coach.requeue=2;
const first=FIRST_ID, second=SECOND_ID;
startSession([first,second],"practice");
const original=S;
const wrong=byId[first].options.find(o=>!byId[first].answer.includes(o.key)).key;
getAns(first).sel=[wrong];
reveal(byId[first]); renderQuiz();
assert.equal(S,original);
assert.deepEqual(S.order,[first,second,first]);
assert.equal(S.cur,1);
assert.deepEqual(getAns(first).sel,[]);
assert.equal(getAns(first).revealed,false);
assert.equal(DB.log.length,1);
assert.equal(DB.sessions.length,0);
S.cur=2;
assert.deepEqual(getAns(first).sel,[]);
assert.equal(getAns(first).revealed,false);
""".replace("FIRST_ID", json.dumps(first["id"])).replace("SECOND_ID", json.dumps(second["id"])),
        )

    def test_coach_wrong_answer_skips_existing_later_retry_without_duplicate_id(self):
        bank, cfg = load_fixtures()
        first = next(question for question in bank["questions"] if question["type"] == "single")
        second = next(question for question in bank["questions"] if question["id"] != first["id"])
        html = build_quiz.build(bank, cfg)
        self.run_template(
            html,
            """
DB.coach.auto=false;
const first=FIRST_ID, second=SECOND_ID, q=byId[first];
startSession([first,second,first],"practice");
const wrong=q.options.find(o=>!q.answer.includes(o.key)).key;
getAns(first).sel=[wrong]; reveal(q); renderQuiz();
assert.deepEqual(S.order,[first,second,first]);
assert.equal(S.cur,1);
assert.deepEqual(getAns(first).sel,[]);
assert.equal(getAns(first).revealed,false);
""".replace("FIRST_ID", json.dumps(first["id"])).replace("SECOND_ID", json.dumps(second["id"])),
        )

    def test_coach_last_wrong_answer_immediately_starts_fresh_retry_session(self):
        bank, cfg = load_fixtures()
        question = next(question for question in bank["questions"] if question["type"] == "single")
        html = build_quiz.build(bank, cfg)
        self.run_template(
            html,
            """
DB.coach.auto=false;
const id=QUESTION_ID, q=byId[id];
startSession([id],"practice");
const original=S;
const wrong=q.options.find(o=>!q.answer.includes(o.key)).key;
getAns(id).sel=[wrong];
reveal(q); renderQuiz();
assert.notEqual(S,original);
assert.deepEqual(S.order,[id]);
assert.equal(new Set(S.order).size,S.order.length);
assert.equal(S.cur,0);
assert.deepEqual(getAns(id).sel,[]);
assert.equal(getAns(id).revealed,false);
assert.equal(DB.log.length,1);
assert.equal(DB.sessions.length,0);
assert.ok(!$("main").innerHTML.includes("回答错误"));
getAns(id).sel=[q.answer[0]];
reveal(q); renderQuiz();
assert.equal(DB.log.length,2);
assert.equal(DB.sessions.length,0);
""".replace("QUESTION_ID", json.dumps(question["id"])),
        )

    def test_disabled_memo_hides_entry_plan_stats_and_runtime_branches(self):
        bank, cfg = load_fixtures()
        cfg["enable_memo"] = False
        html = build_quiz.build(bank, cfg)
        self.run_template(
            html,
            """
assert.equal($("mMemo").style.display,"none");
assert.ok(!$("main").innerHTML.includes("骨架默写"));
openDrawer();
assert.ok(!$("dBody").innerHTML.includes("简答速记"));
$("mMemo").onclick();
assert.equal(UI.mode,"practice");
startMemoFirst();
assert.equal(UI.mode,"practice");
UI.mode="memo";
render();
assert.equal(UI.mode,"practice");
assert.ok(!$("main").innerHTML.includes("简答速记"));
""",
        )

    def test_enabled_memo_keeps_entry_plan_stats_and_runtime(self):
        bank, cfg = load_fixtures()
        html = build_quiz.build(bank, cfg)
        self.run_template(
            html,
            """
assert.notEqual($("mMemo").style.display,"none");
assert.ok($("main").innerHTML.includes("骨架默写"));
openDrawer();
assert.ok($("dBody").innerHTML.includes("简答速记"));
startMemoFirst();
assert.equal(UI.mode,"memo");
assert.ok($("main").innerHTML.includes("速记"));
""",
        )


if __name__ == "__main__":
    unittest.main()
