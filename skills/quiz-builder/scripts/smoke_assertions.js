/* Browser-side smoke assertions for a generated quiz.
 * Loaded by smoke_test.mjs before each phase; runQuizSmoke("prepare", expect)
 * is followed by a real page reload and runQuizSmoke("verify", expect).
 * Omitting expect explicitly selects the bundled six-question demo defaults.
 */
(() => {
  "use strict";

  const DEMO_EXPECTATION = {
    total: 6,
    types: { single: 2, multi: 1, judge: 2, subject: 1 },
    ids: [
      "demo-single-001",
      "demo-single-002",
      "demo-multi-001",
      "demo-judge-001",
      "demo-judge-002",
      "demo-subject-001",
    ],
  };

  function same(actual, expected) {
    return JSON.stringify(actual) === JSON.stringify(expected);
  }

  function record(results, name, pass, actual, expected, details = "") {
    results.push({ name, ok: !!pass, actual, expected, details });
  }

  function attempt(results, name, run) {
    try {
      run(results);
    } catch (error) {
      record(
        results,
        name,
        false,
        { error: error instanceof Error ? error.message : String(error) },
        "assertion completes without throwing",
      );
    }
  }

  function storageKey() {
    return typeof CACHE_KEY === "string" ? CACHE_KEY : LS;
  }

  function resetQuiz() {
    localStorage.removeItem(LS);
    if (typeof CACHE_KEY === "string") localStorage.removeItem(CACHE_KEY);
    DB = typeof load === "function" ? load() : defaultState();
    DB.coach.auto = false;
    DB.coach.sound = false;
    S = null;
    UI.mode = "practice";
    UI.types = Object.keys(TYPE_NAME).filter(type => QUESTIONS.some(q => q.type === type));
    UI.scope = "all";
    UI.chapter = null;
    UI.screen = "home";
    UI.tab = "ov";
    renderHome();
  }

  function clickOption(key) {
    const option = [...document.querySelectorAll("[data-o]")].find(el => el.dataset.o === key);
    if (!option) throw new Error(`missing option ${key}`);
    option.click();
  }

  function currentTypeCounts() {
    return Object.fromEntries(Object.keys(TYPE_NAME).map(type => [
      type,
      QUESTIONS.filter(question => question.type === type).length,
    ]));
  }

  function roleIds(expected) {
    const ids = expected.ids ?? QUESTIONS.map(question => question.id);
    const questions = ids.map(id => byId[id]).filter(Boolean);
    const singles = questions.filter(question => question.type === "single");
    return {
      correctSingle: singles[0]?.id,
      wrongSingle: singles[1]?.id,
      multi: questions.find(question => question.type === "multi")?.id,
      judge: questions.find(question => question.type === "judge")?.id,
      subject: questions.find(question => question.type === "subject")?.id,
    };
  }

  function requiredId(roles, role) {
    if (!roles[role]) {
      throw new Error(`smoke expectation must include questions for ${role}`);
    }
    return roles[role];
  }

  function prepare(results, expected) {
    resetQuiz();
    const roles = roleIds(expected);

    attempt(results, "question_count", output => {
      const actual = {
        questions: QUESTIONS.length,
        ids: QUESTIONS.map(question => question.id),
        sidebar: Number(document.getElementById("sTotal").textContent),
        startButton: document.getElementById("hStart").textContent,
      };
      const expectedResult = {
        questions: expected.total,
        sidebar: expected.total,
        startButtonIncludes: `${expected.total} 题`,
        ...(expected.ids ? { ids: expected.ids } : {}),
      };
      const pass = actual.questions === expected.total
        && actual.sidebar === expected.total
        && actual.startButton.includes(expectedResult.startButtonIncludes)
        && (!expected.ids || same(actual.ids, expected.ids));
      record(output, "question_count", pass, actual, expectedResult);
    });

    attempt(results, "question_types", output => {
      const actual = currentTypeCounts();
      const chipLabels = [...document.querySelectorAll("#typeChips button")]
        .map(button => button.textContent.replace(/\s+/g, " ").trim());
      const expectedLabels = Object.keys(TYPE_NAME)
        .filter(type => expected.types[type] > 0)
        .map(type => `${TYPE_NAME[type]} ${expected.types[type]}`);
      const pass = same(actual, expected.types) && same(chipLabels, expectedLabels);
      record(output, "question_types", pass, { counts: actual, chipLabels }, {
        counts: expected.types,
        chipLabels: expectedLabels,
      });
    });

    attempt(results, "practice_correct_answer_grades_and_logs", output => {
      const id = requiredId(roles, "correctSingle");
      const question = byId[id];
      startSession([id], "practice");
      clickOption(question.answer[0]);
      const answer = getAns(id);
      const latest = DB.log.at(-1);
      const actual = {
        revealed: answer.revealed,
        ok: answer.ok,
        latest: latest && { id: latest.id, ok: latest.ok, mode: latest.mode },
        feedback: document.querySelector(".fb.good")?.textContent.includes("回答正确") || false,
      };
      const pass = answer.revealed === true
        && answer.ok === true
        && latest?.id === id
        && latest.ok === true
        && latest.mode === "practice"
        && actual.feedback;
      record(output, "practice_correct_answer_grades_and_logs", pass, actual, {
        revealed: true,
        ok: true,
        latest: { id, ok: true, mode: "practice" },
        feedback: true,
      });
    });

    attempt(results, "practice_wrong_answer_grades_and_logs", output => {
      const id = requiredId(roles, "wrongSingle");
      const question = byId[id];
      const wrongKey = question.options.find(option => !question.answer.includes(option.key)).key;
      startSession([id], "practice");
      clickOption(wrongKey);
      const answer = getAns(id);
      const latest = DB.log.at(-1);
      const actual = {
        revealed: answer.revealed,
        ok: answer.ok,
        latest: latest && { id: latest.id, ok: latest.ok, mode: latest.mode },
        feedback: document.querySelector(".fb.bad")?.textContent.includes("回答错误") || false,
        retryOrder: S.order,
        retryIsFresh: S.order.length === 1 && S.order[0] === id && !answer.revealed && answer.ok === null,
      };
      const pass = answer.revealed === false
        && answer.ok === null
        && latest?.id === id
        && latest.ok === false
        && latest.mode === "practice"
        && actual.retryIsFresh;
      record(output, "practice_wrong_answer_grades_and_logs", pass, actual, {
        revealed: false,
        ok: null,
        latest: { id, ok: false, mode: "practice" },
        feedback: false,
        retryOrder: [id],
        retryIsFresh: true,
      });
    });

    attempt(results, "exam_does_not_log_before_submit", output => {
      resetQuiz();
      const ids = ["correctSingle", "multi", "judge"].map(role => requiredId(roles, role));
      startSession(ids, "exam");
      clickOption(byId[ids[0]].answer[0]);
      document.getElementById("qNext").click();
      for (const key of byId[ids[1]].answer) clickOption(key);
      document.getElementById("qNext").click();
      const judge = byId[ids[2]];
      const wrongKey = judge.answer[0] === "T" ? "F" : "T";
      [...document.querySelectorAll("[data-j]")]
        .find(button => button.dataset.j === wrongKey).click();
      const actual = {
        logs: DB.log.length,
        sessions: DB.sessions.length,
        submitted: S.submitted,
      };
      record(output, "exam_does_not_log_before_submit", passExamSilence(actual), actual, {
        logs: 0,
        sessions: 0,
        submitted: false,
      });
    });

    attempt(results, "exam_submit_logs_all_once", output => {
      if (!S || S.mode !== "exam") throw new Error("exam session was not prepared");
      const ids = [...S.order];
      submitExam();
      const logs = DB.log.filter(entry => ids.includes(entry.id));
      const actual = {
        logCount: logs.length,
        logIds: logs.map(entry => entry.id).sort(),
        modes: [...new Set(logs.map(entry => entry.mode))],
        sessionCount: DB.sessions.length,
        session: DB.sessions[0] && {
          mode: DB.sessions[0].mode,
          total: DB.sessions[0].total,
          right: DB.sessions[0].right,
        },
        progressCleared: DB.progress === null,
      };
      const pass = logs.length === ids.length
        && same(actual.logIds, [...ids].sort())
        && same(actual.modes, ["exam"])
        && actual.sessionCount === 1
        && same(actual.session, { mode: "exam", total: ids.length, right: ids.length - 1 })
        && actual.progressCleared;
      record(output, "exam_submit_logs_all_once", pass, actual, {
        logCount: ids.length,
        logIds: [...ids].sort(),
        modes: ["exam"],
        sessionCount: 1,
        session: { mode: "exam", total: ids.length, right: ids.length - 1 },
        progressCleared: true,
      });
    });

    attempt(results, "exam_subject_is_silent_before_submit", output => {
      resetQuiz();
      if (!roles.subject) {
        record(output, "exam_subject_is_silent_before_submit", true, { skipped: "no subject questions" }, "subject coverage when available");
        return;
      }
      const id = requiredId(roles, "subject");
      const question = byId[id];
      startSession([id], "exam");
      const textarea = document.getElementById("subjTa");
      textarea.value = "考试中的简答草稿";
      textarea.dispatchEvent(new Event("input", { bubbles: true }));
      const actual = {
        logs: DB.log.length,
        sessions: DB.sessions.length,
        hasReference: $("main").textContent.includes(question.answerText),
        hasRevealButton: !!document.getElementById("subjReveal"),
        hasSelfGradeButton: !!document.getElementById("selfOk") || !!document.getElementById("selfNo"),
        submitted: S.submitted,
      };
      const pass = actual.logs === 0
        && actual.sessions === 0
        && !actual.hasReference
        && !actual.hasRevealButton
        && !actual.hasSelfGradeButton
        && !actual.submitted;
      record(output, "exam_subject_is_silent_before_submit", pass, actual, {
        logs: 0, sessions: 0, hasReference: false, hasRevealButton: false,
        hasSelfGradeButton: false, submitted: false,
      });
    });

    attempt(results, "exam_subject_review_records_self_grade_once", output => {
      if (!roles.subject) {
        record(output, "exam_subject_review_records_self_grade_once", true, { skipped: "no subject questions" }, "subject coverage when available");
        return;
      }
      if (!S || S.mode !== "exam" || S.submitted) throw new Error("silent subject exam was not prepared");
      const id = requiredId(roles, "subject");
      submitExam();
      submitExam();
      reviewExam(id);
      document.getElementById("selfOk").click();
      document.getElementById("selfNo").click();
      const logs = DB.log.filter(entry => entry.id === id);
      const actual = {
        logCount: logs.length,
        latest: logs.at(-1) && { id: logs.at(-1).id, ok: logs.at(-1).ok, mode: logs.at(-1).mode },
        sessionCount: DB.sessions.length,
        sessionRight: DB.sessions[0]?.right,
        selfGradeDisabled: document.getElementById("selfOk").disabled && document.getElementById("selfNo").disabled,
        score: S.lastOk,
      };
      const pass = actual.logCount === 1
        && actual.latest?.id === id
        && actual.latest.ok === true
        && actual.latest.mode === "exam"
        && actual.sessionCount === 1
        && actual.sessionRight === 1
        && actual.selfGradeDisabled
        && actual.score === 1;
      record(output, "exam_subject_review_records_self_grade_once", pass, actual, {
        logCount: 1, latest: { id, ok: true, mode: "exam" }, sessionCount: 1,
        sessionRight: 1, selfGradeDisabled: true, score: 1,
      });
    });

    attempt(results, "local_storage_persists_progress", output => {
      resetQuiz();
      const id = requiredId(roles, "multi");
      const selectedKey = byId[id].options[0]?.key;
      if (!selectedKey) throw new Error(`multi-choice question ${id} has no options`);
      startSession([id], "practice");
      clickOption(selectedKey);
      const stored = JSON.parse(localStorage.getItem(storageKey()));
      const saved = stored.progress?.answers?.[id];
      const actual = {
        mode: stored.progress?.mode,
        order: stored.progress?.order,
        selected: saved?.sel,
        revealed: saved?.revealed,
      };
      const pass = stored.progress?.mode === "practice"
        && same(stored.progress.order, [id])
        && same(saved?.sel, [selectedKey])
        && saved?.revealed === false;
      record(output, "local_storage_persists_progress", pass, actual, {
        mode: "practice",
        order: [id],
        selected: [selectedKey],
        revealed: false,
      });
    });
  }

  function passExamSilence(actual) {
    return actual.logs === 0 && actual.sessions === 0 && actual.submitted === false;
  }

  function mobileWidths() {
    return {
      viewport: window.innerWidth,
      client: document.documentElement.clientWidth,
      documentScroll: document.documentElement.scrollWidth,
      bodyScroll: document.body.scrollWidth,
    };
  }

  function verify(results, expected) {
    const roles = roleIds(expected);
    attempt(results, "refresh_restores_saved_session", output => {
      const id = requiredId(roles, "multi");
      const stored = JSON.parse(localStorage.getItem(storageKey()));
      const savedSelection = DB.progress?.answers?.[id]?.sel;
      const selectedKey = savedSelection?.[0];
      if (!selectedKey) throw new Error("saved multi-choice selection was not restored");
      const beforeResume = {
        sessionInMemory: S === null,
        savedMode: DB.progress?.mode,
        savedOrder: DB.progress?.order,
        savedSelection,
        storageMode: stored.progress?.mode,
      };
      const resumeButton = document.getElementById("resumeBtn");
      resumeButton.click();
      const selectedOptions = [...document.querySelectorAll("[data-o].sel")]
        .map(option => option.dataset.o);
      const actual = {
        ...beforeResume,
        resumedMode: S?.mode,
        resumedOrder: S?.order,
        resumedSelection: getAns(id).sel,
        selectedOptions,
      };
      const pass = beforeResume.sessionInMemory
        && beforeResume.savedMode === "practice"
        && same(beforeResume.savedOrder, [id])
        && same(beforeResume.savedSelection, [selectedKey])
        && beforeResume.storageMode === "practice"
        && actual.resumedMode === "practice"
        && same(actual.resumedOrder, [id])
        && same(actual.resumedSelection, [selectedKey])
        && same(actual.selectedOptions, [selectedKey]);
      record(output, "refresh_restores_saved_session", pass, actual, {
        sessionInMemory: true,
        savedMode: "practice",
        savedOrder: [id],
        savedSelection: [selectedKey],
        storageMode: "practice",
        resumedMode: "practice",
        resumedOrder: [id],
        resumedSelection: [selectedKey],
        selectedOptions: [selectedKey],
      });
    });

    attempt(results, "mobile_390_home_no_horizontal_overflow", output => {
      document.getElementById("qHome").click();
      const actual = mobileWidths();
      const pass = actual.viewport === 390
        && Math.max(actual.documentScroll, actual.bodyScroll) <= actual.viewport;
      record(output, "mobile_390_home_no_horizontal_overflow", pass, actual, {
        viewport: 390,
        maxScrollWidthAtMost: 390,
      });
    });

    attempt(results, "mobile_390_quiz_no_horizontal_overflow", output => {
      document.getElementById("resumeBtn").click();
      const actual = mobileWidths();
      const pass = actual.viewport === 390
        && Math.max(actual.documentScroll, actual.bodyScroll) <= actual.viewport;
      record(output, "mobile_390_quiz_no_horizontal_overflow", pass, actual, {
        viewport: 390,
        maxScrollWidthAtMost: 390,
      });
    });

    localStorage.removeItem(storageKey());
  }

  globalThis.runQuizSmoke = (phase, expected) => {
    const results = [];
    const config = expected ?? DEMO_EXPECTATION;
    if (phase === "prepare") prepare(results, config);
    else if (phase === "verify") verify(results, config);
    else throw new Error(`unknown smoke phase: ${phase}`);
    return results;
  };
})();
