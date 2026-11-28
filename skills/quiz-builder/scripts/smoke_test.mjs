#!/usr/bin/env node
/** Run the browser smoke assertions against a generated quiz with Chrome CDP. */

import { spawn } from "node:child_process";
import { mkdtemp, readFile, rm, stat } from "node:fs/promises";
import { createServer } from "node:http";
import { connect } from "node:net";
import { tmpdir } from "node:os";
import path from "node:path";
import { parseArgs } from "node:util";

const SMOKE_SCRIPT = new URL("./smoke_assertions.js", import.meta.url);
const QUESTION_TYPES = ["single", "multi", "judge", "subject"];
const EXPECTED_SMOKE_ASSERTIONS = [
  "question_count",
  "question_types",
  "practice_correct_answer_grades_and_logs",
  "practice_wrong_answer_grades_and_logs",
  "exam_does_not_log_before_submit",
  "exam_submit_logs_all_once",
  "exam_subject_is_silent_before_submit",
  "exam_subject_review_records_self_grade_once",
  "local_storage_persists_progress",
  "refresh_restores_saved_session",
  "mobile_390_home_no_horizontal_overflow",
  "mobile_390_quiz_no_horizontal_overflow",
];
const STARTUP_TIMEOUT_MS = 15000;
const EVALUATION_TIMEOUT_MS = 15000;

class SmokeError extends Error {
  constructor(code, message) {
    super(message);
    this.name = "SmokeError";
    this.code = code;
  }
}

function delay(milliseconds) {
  return new Promise(resolve => setTimeout(resolve, milliseconds));
}

async function withTimeout(promise, milliseconds, code, message) {
  let timer;
  try {
    return await Promise.race([
      promise,
      new Promise((_, reject) => {
        timer = setTimeout(() => reject(new SmokeError(code, message)), milliseconds);
      }),
    ]);
  } finally {
    clearTimeout(timer);
  }
}

function parseOptions(argv) {
  const { values } = parseArgs({
    args: argv,
    strict: true,
    allowPositionals: false,
    options: {
      html: { type: "string" },
      chrome: { type: "string" },
      port: { type: "string", default: "9222" },
      expect: { type: "string" },
      help: { type: "boolean", short: "h" },
    },
  });
  if (values.help) return { help: true };

  if (!values.html) throw new SmokeError("missing_html", "--html is required");
  const chrome = values.chrome ?? process.env.CHROME_PATH;
  if (!chrome?.trim()) {
    throw new SmokeError("missing_chrome", "pass --chrome <path> or set CHROME_PATH");
  }
  const port = Number(values.port);
  if (!Number.isInteger(port) || port < 1 || port > 65535) {
    throw new SmokeError("invalid_port", "--port must be an integer from 1 to 65535");
  }
  const expect = values.expect === undefined ? null : parseExpectation(values.expect);
  return { html: values.html, chrome: chrome.trim(), port, expect };
}

function parseExpectation(raw) {
  let value;
  try {
    value = JSON.parse(raw);
  } catch (error) {
    throw new SmokeError("invalid_expect", `--expect must be valid JSON: ${error.message}`);
  }
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    throw new SmokeError("invalid_expect", "--expect must be a JSON object");
  }
  const allowedKeys = new Set(["total", "types", "ids"]);
  const unknownKeys = Object.keys(value).filter(key => !allowedKeys.has(key));
  if (unknownKeys.length) {
    throw new SmokeError("invalid_expect", `unknown expectation keys: ${unknownKeys.join(", ")}`);
  }
  if (!Number.isInteger(value.total) || value.total < 1) {
    throw new SmokeError("invalid_expect", "expect.total must be a positive integer");
  }
  if (!value.types || typeof value.types !== "object" || Array.isArray(value.types)) {
    throw new SmokeError("invalid_expect", "expect.types must be an object of question counts");
  }
  const unknownTypes = Object.keys(value.types).filter(type => !QUESTION_TYPES.includes(type));
  if (unknownTypes.length) {
    throw new SmokeError("invalid_expect", `unknown question types: ${unknownTypes.join(", ")}`);
  }
  const types = {};
  for (const type of QUESTION_TYPES) {
    const count = Object.hasOwn(value.types, type) ? value.types[type] : 0;
    if (!Number.isInteger(count) || count < 0) {
      throw new SmokeError("invalid_expect", `expect.types.${type} must be a non-negative integer`);
    }
    types[type] = count;
  }
  if (Object.values(types).reduce((sum, count) => sum + count, 0) !== value.total) {
    throw new SmokeError("invalid_expect", "expect.types counts must add up to expect.total");
  }
  if (Object.hasOwn(value, "ids")) {
    if (!Array.isArray(value.ids) || value.ids.length !== value.total) {
      throw new SmokeError("invalid_expect", "expect.ids must contain exactly expect.total ids");
    }
    if (value.ids.some(id => typeof id !== "string" || id.length === 0)) {
      throw new SmokeError("invalid_expect", "expect.ids must contain only non-empty strings");
    }
    if (new Set(value.ids).size !== value.ids.length) {
      throw new SmokeError("invalid_expect", "expect.ids must not contain duplicates");
    }
  }
  return {
    total: value.total,
    types,
    ...(Object.hasOwn(value, "ids") ? { ids: value.ids } : {}),
  };
}

async function requireFile(file, code, label) {
  try {
    const info = await stat(file);
    if (!info.isFile()) throw new Error("not a regular file");
  } catch (error) {
    throw new SmokeError(code, `${label} is not a readable file: ${file} (${error.message})`);
  }
}

async function ensurePortAvailable(port) {
  const available = await new Promise(resolve => {
    const socket = connect({ host: "127.0.0.1", port });
    const finish = value => {
      socket.destroy();
      resolve(value);
    };
    socket.setTimeout(1000);
    socket.once("connect", () => finish(false));
    socket.once("error", () => finish(true));
    socket.once("timeout", () => finish(true));
  });
  if (!available) {
    throw new SmokeError(
      "debug_port_in_use",
      `127.0.0.1:${port} is already in use; choose a free --port instead of attaching to another browser`,
    );
  }
}

async function startHttpServer(html) {
  const server = createServer((request, response) => {
    const pathname = new URL(request.url ?? "/", "http://127.0.0.1").pathname;
    if (pathname === "/" && (request.method === "GET" || request.method === "HEAD")) {
      response.writeHead(200, {
        "Content-Type": "text/html; charset=utf-8",
        "Cache-Control": "no-store",
        "Content-Length": html.length,
      });
      response.end(request.method === "HEAD" ? undefined : html);
      return;
    }
    if (pathname === "/favicon.ico") {
      response.writeHead(204);
      response.end();
      return;
    }
    response.writeHead(404, { "Content-Type": "text/plain; charset=utf-8" });
    response.end("Not found");
  });
  await new Promise((resolve, reject) => {
    server.once("error", reject);
    server.listen(0, "127.0.0.1", resolve);
  });
  const address = server.address();
  if (!address || typeof address === "string") {
    throw new SmokeError("http_server_error", "temporary HTTP server has no TCP address");
  }
  return { server, url: `http://127.0.0.1:${address.port}/` };
}

async function closeHttpServer(server) {
  if (!server?.listening) return;
  server.closeAllConnections();
  await new Promise(resolve => server.close(resolve));
}

async function getJson(url, processState, timeoutMs = STARTUP_TIMEOUT_MS) {
  const deadline = Date.now() + timeoutMs;
  let lastError = "no response";
  while (Date.now() < deadline) {
    const processError = processState();
    if (processError) throw new SmokeError("chrome_start_failed", processError);
    try {
      const response = await fetch(url, { signal: AbortSignal.timeout(600) });
      if (response.ok) return await response.json();
      lastError = `HTTP ${response.status}`;
    } catch (error) {
      lastError = error.message;
    }
    await delay(100);
  }
  throw new SmokeError("chrome_cdp_timeout", `Chrome CDP did not become ready: ${lastError}`);
}

class CdpClient {
  constructor(socket) {
    this.socket = socket;
    this.nextId = 1;
    this.pending = new Map();
    this.listeners = [];
    socket.addEventListener("message", event => {
      let message;
      try {
        message = JSON.parse(String(event.data));
      } catch {
        return;
      }
      if (message.id !== undefined) {
        const pending = this.pending.get(message.id);
        if (!pending) return;
        this.pending.delete(message.id);
        clearTimeout(pending.timer);
        if (message.error) pending.reject(new Error(message.error.message));
        else pending.resolve(message.result ?? {});
        return;
      }
      for (const listener of this.listeners) listener(message);
    });
    socket.addEventListener("close", () => {
      for (const pending of this.pending.values()) {
        clearTimeout(pending.timer);
        pending.reject(new SmokeError("cdp_closed", "Chrome CDP connection closed"));
      }
      this.pending.clear();
    });
  }

  static async open(url) {
    if (typeof WebSocket !== "function") {
      throw new SmokeError("node_too_old", "Node.js 22+ with the built-in WebSocket is required");
    }
    const socket = new WebSocket(url);
    await new Promise((resolve, reject) => {
      const timer = setTimeout(() => reject(new SmokeError("cdp_timeout", "CDP WebSocket open timed out")), 5000);
      socket.addEventListener("open", () => {
        clearTimeout(timer);
        resolve();
      }, { once: true });
      socket.addEventListener("error", () => {
        clearTimeout(timer);
        reject(new SmokeError("cdp_connection_failed", "could not connect to the Chrome CDP WebSocket"));
      }, { once: true });
    });
    return new CdpClient(socket);
  }

  onMessage(listener) {
    this.listeners.push(listener);
  }

  send(method, params = {}, timeoutMs = EVALUATION_TIMEOUT_MS) {
    if (this.socket.readyState !== WebSocket.OPEN) {
      return Promise.reject(new SmokeError("cdp_closed", "Chrome CDP connection is not open"));
    }
    const id = this.nextId++;
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        this.pending.delete(id);
        reject(new SmokeError("cdp_timeout", `${method} timed out`));
      }, timeoutMs);
      this.pending.set(id, { resolve, reject, timer });
      this.socket.send(JSON.stringify({ id, method, params }));
    });
  }

  close() {
    this.socket.close();
  }
}

async function evaluate(cdp, expression) {
  const response = await cdp.send("Runtime.evaluate", {
    expression,
    awaitPromise: true,
    returnByValue: true,
  });
  if (response.exceptionDetails) {
    const details = response.exceptionDetails;
    throw new SmokeError(
      "smoke_evaluation_failed",
      details.exception?.description || details.text || "browser assertion script threw",
    );
  }
  return response.result?.value;
}

async function waitForQuiz(cdp, processState) {
  const deadline = Date.now() + EVALUATION_TIMEOUT_MS;
  while (Date.now() < deadline) {
    const processError = processState();
    if (processError) throw new SmokeError("chrome_exited", processError);
    const ready = await evaluate(cdp, `
      document.readyState === "complete"
      && typeof QUESTIONS !== "undefined"
      && typeof DB !== "undefined"
      && typeof startSession === "function"
      && typeof submitExam === "function"
    `);
    if (ready === true) return;
    await delay(100);
  }
  throw new SmokeError("page_load_timeout", "generated quiz globals did not become ready");
}

function browserError(message) {
  if (message.method === "Runtime.exceptionThrown") {
    const details = message.params?.exceptionDetails;
    return details?.exception?.description || details?.text || "uncaught browser exception";
  }
  if (message.method === "Runtime.consoleAPICalled" && message.params?.type === "error") {
    return (message.params.args ?? [])
      .map(argument => argument.description ?? argument.value ?? argument.type)
      .join(" ");
  }
  if (message.method === "Log.entryAdded" && message.params?.entry?.level === "error") {
    const entry = message.params.entry;
    return entry.text || entry.networkRequestId || "browser error log entry";
  }
  return null;
}

function validateAssertions(value, phase) {
  if (!Array.isArray(value)) {
    throw new SmokeError("invalid_smoke_result", `${phase} did not return an assertion array`);
  }
  for (const assertion of value) {
    if (!assertion || typeof assertion.name !== "string" || typeof assertion.ok !== "boolean") {
      throw new SmokeError("invalid_smoke_result", `${phase} returned a malformed assertion`);
    }
  }
  return value;
}

function validateAssertionSet(assertions) {
  const names = assertions.map(assertion => assertion.name);
  const duplicates = names.filter((name, index) => names.indexOf(name) !== index);
  const missing = EXPECTED_SMOKE_ASSERTIONS.filter(name => !names.includes(name));
  const unexpected = names.filter(name => !EXPECTED_SMOKE_ASSERTIONS.includes(name));
  if (duplicates.length || missing.length || unexpected.length) {
    throw new SmokeError("incomplete_smoke_result", JSON.stringify({ duplicates, missing, unexpected }));
  }
}

async function runSmoke(options, html, smokeSource) {
  let server;
  let chrome;
  let cdp;
  let profile;
  let chromeExit;
  let chromeStderr = "";
  let spawnError = "";
  const assertions = [];
  const browserErrors = [];
  const startedAt = Date.now();
  let url = "";

  const processError = () => {
    if (spawnError) return `Chrome failed to start: ${spawnError}`;
    if (chrome?.exitCode !== null && chrome?.exitCode !== undefined) {
      return `Chrome exited with code ${chrome.exitCode}${chromeStderr ? `: ${chromeStderr.trim()}` : ""}`;
    }
    return "";
  };

  try {
    await ensurePortAvailable(options.port);
    profile = await mkdtemp(path.join(tmpdir(), "quiz-smoke-"));
    const http = await startHttpServer(html);
    server = http.server;
    url = http.url;

    chrome = spawn(options.chrome, [
      "--headless=new",
      "--disable-gpu",
      "--disable-extensions",
      "--disable-background-networking",
      "--disable-component-update",
      "--disable-sync",
      "--disable-features=Translate,MediaRouter",
      "--metrics-recording-only",
      "--no-first-run",
      "--no-default-browser-check",
      "--window-size=1280,900",
      `--remote-debugging-address=127.0.0.1`,
      `--remote-debugging-port=${options.port}`,
      `--user-data-dir=${profile}`,
      "about:blank",
    ], { stdio: ["ignore", "ignore", "pipe"], windowsHide: true });

    chromeExit = new Promise(resolve => {
      chrome.once("exit", (code, signal) => resolve({ code, signal }));
      chrome.once("error", error => {
        spawnError = error.message;
        resolve({ code: null, signal: null });
      });
    });
    chrome.stderr.on("data", chunk => {
      if (chromeStderr.length < 4000) chromeStderr += chunk.toString();
    });

    const cdpBase = `http://127.0.0.1:${options.port}`;
    const version = await getJson(`${cdpBase}/json/version`, processError);
    const browserWs = version.webSocketDebuggerUrl;
    if (!browserWs) throw new SmokeError("cdp_target_failed", "Chrome did not expose a browser WebSocket");
    const browserCdp = await CdpClient.open(browserWs);
    try {
      const { targetId: pageTargetId } = await browserCdp.send("Target.createTarget", { url: "about:blank" });
      const targets = await getJson(`${cdpBase}/json/list`, processError);
      const target = targets.find(item => item.id === pageTargetId && item.webSocketDebuggerUrl);
      if (!target) throw new SmokeError("cdp_target_failed", "could not find the created page target");
      cdp = await CdpClient.open(target.webSocketDebuggerUrl);
      cdp.onMessage(message => {
        const error = browserError(message);
        if (error) browserErrors.push(error);
      });
      await cdp.send("Page.enable");
      await cdp.send("Runtime.enable");
      await cdp.send("Log.enable");
      await cdp.send("Page.navigate", { url });
      await waitForQuiz(cdp, processError);

      const expectation = JSON.stringify(options.expect);
      const prepare = await evaluate(
        cdp,
        `${smokeSource}\n;globalThis.runQuizSmoke("prepare", ${expectation});`,
      );
      assertions.push(...validateAssertions(prepare, "prepare"));

      await cdp.send("Page.reload", { ignoreCache: true });
      await waitForQuiz(cdp, processError);
      await cdp.send("Emulation.setDeviceMetricsOverride", {
        width: 390,
        height: 844,
        deviceScaleFactor: 1,
        mobile: false,
      });
      const verify = await evaluate(
        cdp,
        `${smokeSource}\n;globalThis.runQuizSmoke("verify", ${expectation});`,
      );
      assertions.push(...validateAssertions(verify, "verify"));
      validateAssertionSet(assertions);

      assertions.push({
        name: "browser_no_errors",
        ok: browserErrors.length === 0,
        actual: browserErrors,
        expected: [],
        details: "no uncaught exceptions or error-level console/network logs",
      });
    } finally {
      if (cdp) cdp.close();
      try {
        await browserCdp.send("Browser.close", {}, 1500);
      } catch {
        // The process cleanup below also covers an already-closed browser.
      }
      browserCdp.close();
    }
  } finally {
    if (cdp) cdp.close();
    if (chrome && chrome.exitCode === null) {
      try {
        chrome.kill();
      } catch {
        // A concurrently exited Chrome needs no further action.
      }
    }
    if (chromeExit) await withTimeout(chromeExit, 3000, "chrome_cleanup_timeout", "Chrome did not exit").catch(() => {});
    await closeHttpServer(server).catch(() => {});
    if (profile) {
      await rm(profile, { recursive: true, force: true, maxRetries: 5, retryDelay: 100 }).catch(() => {});
    }
  }

  return {
    ok: assertions.length > 0 && assertions.every(assertion => assertion.ok),
    html: options.html,
    url,
    port: options.port,
    expect_source: options.expect ? "cli" : "demo_default",
    duration_ms: Date.now() - startedAt,
    assertions,
    browser_errors: browserErrors,
    error: null,
  };
}

async function main() {
  const startedAt = Date.now();
  let assertions = [];
  let browserErrors = [];
  let url = "";
  let port = null;
  let html = "";
  let expectSource = "demo_default";
  try {
    const options = parseOptions(process.argv.slice(2));
    if (options.help) {
      process.stdout.write(
        "Usage: node smoke_test.mjs --html <path> --chrome <path> [--port 9222] [--expect <json>]\n"
        + "--expect: {\"total\":6,\"types\":{\"single\":2,\"multi\":1,\"judge\":2,\"subject\":1}}\n"
        + "expect.ids is optional; when --expect is omitted, the bundled 6-question demo defaults are used.\n",
      );
      return 0;
    }
    expectSource = options.expect ? "cli" : "demo_default";
    html = options.html;
    port = options.port;
    await requireFile(options.html, "missing_html", "--html");
    await requireFile(options.chrome, "missing_chrome", "--chrome");
    await requireFile(SMOKE_SCRIPT, "missing_smoke_script", "smoke script");
    const [htmlBuffer, smokeSource] = await Promise.all([
      readFile(options.html),
      readFile(SMOKE_SCRIPT, "utf8"),
    ]);
    const result = await runSmoke(options, htmlBuffer, smokeSource);
    assertions = result.assertions;
    browserErrors = result.browser_errors;
    url = result.url;
    process.stdout.write(`${JSON.stringify(result, null, 2)}\n`);
    return result.ok ? 0 : 1;
  } catch (error) {
    if (error instanceof SmokeError && error.code === "invalid_expect") {
      expectSource = "cli";
    }
    const result = {
      ok: false,
      html,
      url,
      port,
      expect_source: expectSource,
      duration_ms: Date.now() - startedAt,
      assertions,
      browser_errors: browserErrors,
      error: {
        code: error instanceof SmokeError ? error.code : "unexpected_error",
        message: error.message,
      },
    };
    process.stdout.write(`${JSON.stringify(result, null, 2)}\n`);
    return 1;
  }
}

process.exitCode = await main();
