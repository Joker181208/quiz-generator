/* Browser-side smoke assertions for the generated demo quiz.
 * Loaded by smoke_test.mjs before each phase; runQuizSmoke("prepare") is
 * followed by a real page reload and runQuizSmoke("verify").
 */
(() => {
  "use strict";

  const DEMO_TYPES = { single: 2, multi: 1, judge: 2, subject: 1 };
  const DEMO_IDS = {
    correctSingle: "demo-single-001",
    wrongSingle: "demo-single-002",
    multi: "demo-multi-001",
    judge: "demo-judge-001",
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

  function resetQuiz() {
    localStorage.removeItem(LS);
    DB = load();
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

  function prepare(results) {
    resetQuiz();

    attempt(results, "demo_question_count", output => {
      const actual = {
        questions: QUESTIONS.length,
        sidebar: Number(document.getElementById("sTotal").textContent),
        startButton: document.getElementById("hStart").textContent,
      };
      const pass = QUESTIONS.length === 6
        && actual.sidebar === 6
        && actual.startButton.includes("6 题");
      record(output, "demo_question_count", pass, actual, {
        questions: 6,
        sidebar: 6,
        startButtonIncludes: "6 题",
      });
    });

    attempt(results, "demo_question_types", output => {
      const actual = currentTypeCounts();
      const chipLabels = [...document.querySelectorAll("#typeChips button")]
        .map(button => button.textContent.replace(/\s+/g, " ").trim());
      const expectedLabels = [
        "单选题 2",
        "多选题 1",
        "判断题 2",
        "简答题 1",
      ];
      const pass = same(actual, DEMO_TYPES) && same(chipLabels, expectedLabels);
      record(output, "demo_question_types", pass, { counts: actual, chipLabels }, {
        counts: DEMO_TYPES,
        chipLabels: expectedLabels,
      });
    });

    attempt(results, "practice_correct_answer_grades_and_logs", output => {
      const id = DEMO_IDS.correctSingle;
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
      const id = DEMO_IDS.wrongSingle;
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
      };
      const pass = answer.revealed === true
        && answer.ok === false
        && latest?.id === id
        && latest.ok === false
        && latest.mode === "practice"
        && actual.feedback;
      record(output, "practice_wrong_answer_grades_and_logs", pass, actual, {
        revealed: true,
        ok: false,
        latest: { id, ok: false, mode: "practice" },
        feedback: true,
      });
    });

    attempt(results, "exam_does_not_log_before_submit", output => {
      resetQuiz();
      const ids = [DEMO_IDS.correctSingle, DEMO_IDS.multi, DEMO_IDS.judge];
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
        && same(actual.session, { mode: "exam", total: 3, right: 2 })
        && actual.progressCleared;
      record(output, "exam_submit_logs_all_once", pass, actual, {
        logCount: 3,
        logIds: [...ids].sort(),
        modes: ["exam"],
        sessionCount: 1,
        session: { mode: "exam", total: 3, right: 2 },
        progressCleared: true,
      });
    });

    attempt(results, "local_storage_persists_progress", output => {
      resetQuiz();
      const id = DEMO_IDS.multi;
      startSession([id], "practice");
      clickOption("A");
      const stored = JSON.parse(localStorage.getItem(LS));
      const saved = stored.progress?.answers?.[id];
      const actual = {
        mode: stored.progress?.mode,
        order: stored.progress?.order,
        selected: saved?.sel,
        revealed: saved?.revealed,
      };
      const pass = stored.progress?.mode === "practice"
        && same(stored.progress.order, [id])
        && same(saved?.sel, ["A"])
        && saved?.revealed === false;
      record(output, "local_storage_persists_progress", pass, actual, {
        mode: "practice",
        order: [id],
        selected: ["A"],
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

  function verify(results) {
    attempt(results, "refresh_restores_saved_session", output => {
      const id = DEMO_IDS.multi;
      const stored = JSON.parse(localStorage.getItem(LS));
      const beforeResume = {
        sessionInMemory: S === null,
        savedMode: DB.progress?.mode,
        savedOrder: DB.progress?.order,
        savedSelection: DB.progress?.answers?.[id]?.sel,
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
        && same(beforeResume.savedSelection, ["A"])
        && beforeResume.storageMode === "practice"
        && actual.resumedMode === "practice"
        && same(actual.resumedOrder, [id])
        && same(actual.resumedSelection, ["A"])
        && same(actual.selectedOptions, ["A"]);
      record(output, "refresh_restores_saved_session", pass, actual, {
        sessionInMemory: true,
        savedMode: "practice",
        savedOrder: [id],
        savedSelection: ["A"],
        storageMode: "practice",
        resumedMode: "practice",
        resumedOrder: [id],
        resumedSelection: ["A"],
        selectedOptions: ["A"],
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

    localStorage.removeItem(LS);
  }

  globalThis.runQuizSmoke = phase => {
    const results = [];
    if (phase === "prepare") prepare(results);
    else if (phase === "verify") verify(results);
    else throw new Error(`unknown smoke phase: ${phase}`);
    return results;
  };
})();
