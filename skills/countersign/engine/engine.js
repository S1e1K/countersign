// Countersign: 纯同步的任务图检查点调度与四组对照评估。
// 引擎只签发票据、验收结果、判定失效；任务由宿主执行。

var CS_METRICS = ["cost", "tokens", "rework", "latencyMs", "violations"];
var CS_METERED = ["tokens", "violations"]; // advance 按票据累计的项，花费另由账本记录。
var CS_ARMS = ["old_bare", "old_tools", "new_bare", "new_tools"];
var CS_CONTRASTS = [
  ["tools_on_old", "old_bare", "old_tools"],
  ["tools_on_new", "new_bare", "new_tools"],
  ["model_bare", "old_bare", "new_bare"],
  ["model_tools", "old_tools", "new_tools"]
];
var CS_CHECK_KEYS = {
  exists: [],
  type: ["value"],
  equals: ["value"],
  contains: ["value"],
  cites: ["value"],
  range: ["min", "max"],
  length: ["min", "max"]
};
var CS_TYPES = ["string", "number", "boolean", "null", "array", "object"];
var CS_MAX_TICKETS = 100000;

function csFail(code, at) {
  throw { csCode: code, at: at };
}

function csHas(o, k) {
  return Object.prototype.hasOwnProperty.call(o, k);
}

function csIsObject(v) {
  return v !== null && typeof v === "object" && !Array.isArray(v);
}

function csIsCount(v) {
  return Number.isSafeInteger(v) && v >= 0;
}

function csClone(v) {
  return JSON.parse(JSON.stringify(v));
}

function csIsId(v) {
  return typeof v === "string" && /^[A-Za-z0-9_.-]{1,64}$/.test(v) && v !== "__proto__";
}

function csType(v) {
  if (v === null) return "null";
  return Array.isArray(v) ? "array" : typeof v;
}

function csEqual(a, b) {
  if (a === b) return true;
  var type = csType(a);
  if (type !== csType(b)) return false;
  if (type === "array") {
    return a.length === b.length && a.every(function (x, i) { return csEqual(x, b[i]); });
  }
  if (type !== "object") return false;
  var keys = Object.keys(a);
  return keys.length === Object.keys(b).length && keys.every(function (k) {
    return csHas(b, k) && csEqual(a[k], b[k]);
  });
}

// ---------- 断言 ----------

function csValidateChecks(checks, at, linked, field) {
  // 没有断言就没有验收依据，因此空数组也拒绝。
  if (!Array.isArray(checks) || checks.length === 0) csFail("missing_checks", at);
  var seen = new Set();
  checks.forEach(function (c, i) {
    var where = at + "." + (field || "checks") + "[" + i + "]";
    if (!csIsObject(c) || !csIsId(c.id) || seen.has(c.id)) csFail("invalid_check", where);
    seen.add(c.id);
    if (typeof c.type !== "string" || !csHas(CS_CHECK_KEYS, c.type)) csFail("invalid_check", where);
    var extra = CS_CHECK_KEYS[c.type];
    // 只有图中任务有上游可引用；题目断言没有上游，仍按未知字段拒绝。
    var refs = linked && ["equals", "range", "cites"].indexOf(c.type) >= 0
      ? extra.filter(function (k) { return csHas(c, k + "From"); }) : [];
    refs.forEach(function (k) {
      var ref = c[k + "From"];
      // 固定值与引用并存时，无法确定以谁为准。
      if (csHas(c, k) || !Array.isArray(ref) || ref.length !== 2 || !ref.every(csIsId)) csFail("invalid_check", where);
    });
    var allowed = ["id", "type", "path"].concat(extra, refs.map(function (k) { return k + "From"; }), linked && !field ? ["final"] : []);
    // exists 只会因缺字段而不通过，没有可否决的取值。
    if (csHas(c, "final") && (typeof c.final !== "boolean" || (c.final && c.type === "exists"))) csFail("invalid_check", where);
    // 拼错的字段若被忽略会悄悄放宽验收。
    Object.keys(c).forEach(function (k) {
      if (allowed.indexOf(k) < 0) csFail("invalid_check", where);
    });
    if (csHas(c, "path") && !(Array.isArray(c.path) && c.path.every(function (p) {
      return typeof p === "string" || csIsCount(p);
    }))) csFail("invalid_check", where);
    if (extra[0] === "value" && !csHas(c, "value") && !refs.length) csFail("invalid_check", where);
    if (c.type === "type" && CS_TYPES.indexOf(c.value) < 0) csFail("invalid_check", where);
    // 原文须有内部位置可指，单个值请用 equals。
    if (c.type === "cites" && csHas(c, "value") && !csIsObject(c.value) && !Array.isArray(c.value)) {
      csFail("invalid_check", where);
    }
    if (extra[0] === "min") {
      var bounds = extra.filter(function (k) { return csHas(c, k); });
      if (bounds.length + refs.length === 0 || !bounds.every(function (k) { return Number.isFinite(c[k]); }) ||
          (bounds.length === 2 && c.min > c.max)) csFail("invalid_check", where);
    }
  });
}

function csWithin(n, c) {
  return (!csHas(c, "min") || n >= c.min) && (!csHas(c, "max") || n <= c.max);
}

// 断言中以引用给出的比较值名称。
function csRefs(c) {
  return ["value", "min", "max"].filter(function (k) { return csHas(c, k + "From"); });
}

// 把引用换成上游当前的字段值。比较值未知时返回 null，既不当作零，也不当作没有限制。
function csBind(c, recs) {
  var refs = csRefs(c);
  if (!refs.length) return c;
  var bound = Object.assign({}, c);
  var usable = refs.every(function (k) {
    var ref = c[k + "From"];
    bound[k] = recs[ref[0]].output[ref[1]];
    return c.type === "range" ? Number.isFinite(bound[k]) : bound[k] !== null;
  });
  return usable ? bound : null;
}

// 从 v 起按路径取值，走不到返回 null。断言的 path 与出处的 at 共用。
// at 由执行者填写，没有事先核对过，因此下标在这里也要看是不是非负整数。
function csReach(v, path) {
  for (var i = 0; i < path.length; i++) {
    var key = path[i];
    var reachable = Array.isArray(v) ? csIsCount(key) && key < v.length
      : csIsObject(v) && typeof key === "string" && csHas(v, key);
    if (!reachable) return null;
    v = v[key];
  }
  return { value: v };
}

// 逐条核对出处，返回对不上的序号。没写依据与写错依据是两回事，因此列表为空或不是数组时返回 null。
function csMisquotes(list, source) {
  if (!Array.isArray(list) || !list.length) return null;
  var wrong = [];
  list.forEach(function (r, i) {
    // 格式不对的只算这一条对不上，不影响其余各条。
    var spot = csIsObject(r) && Array.isArray(r.at) ? csReach(source, r.at) : null;
    // 原值为 null 就是未知，照抄也不能当依据。
    if (!spot || spot.value === null || !csEqual(spot.value, r.value)) wrong.push(i);
  });
  return wrong;
}

function csRunCheck(check, output, recs) {
  var c = csBind(check, recs);
  if (!c) return { id: check.id, pass: false, reason: "reference_invalid" };
  var spot = csReach(output, c.path || []);
  if (!spot) return { id: c.id, pass: false, reason: "path_missing" };
  var v = spot.value;
  if (c.type === "cites") {
    var wrong = csMisquotes(v, c.value);
    if (!wrong) return { id: c.id, pass: false, reason: "unreported" };
    // 只写序号，不把出处或原文带进证据。
    return wrong.length ? { id: c.id, pass: false, reason: "mismatch", wrong: wrong } : { id: c.id, pass: true };
  }
  var pass = false;
  if (c.type === "exists") pass = true;
  else if (c.type === "type") pass = csType(v) === c.value;
  else if (c.type === "equals") pass = csEqual(v, c.value);
  else if (c.type === "contains") {
    pass = typeof v === "string" ? typeof c.value === "string" && v.indexOf(c.value) >= 0
      : Array.isArray(v) && v.some(function (x) { return csEqual(x, c.value); });
  } else if (c.type === "range") pass = typeof v === "number" && csWithin(v, c);
  else if (c.type === "length") pass = (typeof v === "string" || Array.isArray(v)) && csWithin(v.length, c);
  return pass ? { id: c.id, pass: true } : { id: c.id, pass: false, reason: "mismatch" };
}

function csVerify(checks, output, recs) {
  var evidence = checks.map(function (c) { return csRunCheck(c, output, recs); });
  return { evidence: evidence, failed: evidence.filter(function (e) { return !e.pass; }) };
}

// 只保留列出的字段。产物不是对象时，视为没有任何字段。
function csFields(names, output) {
  var kept = {};
  if (csIsObject(output)) {
    names.forEach(function (k) { if (csHas(output, k)) kept[k] = output[k]; });
  }
  return kept;
}

function csPick(t, output) {
  return t.handoff ? csFields(t.handoff, output) : output;
}

// 首次验收与恢复复验共用：断言只看得到交接字段，缺任一字段即不通过。
// recs 为 null 表示上游未定，此时没有可信的引用值，只判定固定值断言。
function csInspect(t, output, recs) {
  var kept = csPick(t, output);
  var checks = recs ? t.checks : t.checks.filter(function (c) { return !csRefs(c).length; });
  var verdict = csVerify(checks, kept, recs);
  (t.handoff || []).forEach(function (k) {
    if (csHas(kept, k)) return;
    var gap = { id: "$handoff:" + k, pass: false, reason: "path_missing" };
    verdict.evidence.push(gap);
    verdict.failed.push(gap);
  });
  // 缺少截止时刻字段时，上面已报 $handoff，不重复报。
  if (t.expires !== undefined && csHas(kept, t.expires)) {
    var until = kept[t.expires];
    // 未知的截止时刻不当作永久有效；恰好到期即为过期，与 grants 一致。
    var lapse = !Number.isFinite(until) ? "expiry_invalid" : t.asOf >= until ? "expired" : null;
    if (lapse) {
      var stale = { id: "$expires", pass: false, reason: lapse };
      verdict.evidence.push(stale);
      verdict.failed.push(stale);
    }
  }
  return verdict;
}

// final 断言取到了值却不符合，即为否决。缺字段、没写出处、引用值未知或执行出错，都不算有结论。
function csVetoes(t, failed) {
  return t.checks.filter(function (c) {
    return c.final === true && failed.some(function (f) {
      return csIsObject(f) && f.id === c.id && f.reason === "mismatch";
    });
  }).map(function (c) { return "final_failed:" + c.id; });
}

// ---------- 任务图与检查点 ----------

function csIdList(list, code, at) {
  if (list === undefined) return [];
  if (!Array.isArray(list) || !list.every(csIsId) || new Set(list).size !== list.length) csFail(code, at);
  return list;
}

function csLoadGraph(input) {
  var premises = input.premises === undefined ? {} : input.premises;
  if (!csIsObject(premises)) csFail("invalid_premises", "premises");
  if (!csIsObject(input.graph) || !Array.isArray(input.graph.tasks) || !input.graph.tasks.length) {
    csFail("invalid_graph", "graph.tasks");
  }
  var byId = new Map();
  input.graph.tasks.forEach(function (t, i) {
    var at = "graph.tasks[" + i + "]";
    if (!csIsObject(t) || !csIsId(t.id)) csFail("invalid_task", at);
    if (byId.has(t.id)) csFail("duplicate_task", t.id);
    var max = t.maxAttempts === undefined ? 2 : t.maxAttempts;
    if (!csIsCount(max) || max < 1 || max > 20) csFail("invalid_attempts", t.id);
    csValidateChecks(t.checks, t.id, true);
    var names = csIdList(t.premises, "invalid_task", t.id);
    var values = {};
    names.forEach(function (name) {
      if (!csHas(premises, name)) csFail("missing_premise", t.id + ":" + name);
      values[name] = premises[name];
    });
    byId.set(t.id, {
      id: t.id,
      spec: t.spec === undefined ? null : t.spec,
      deps: csIdList(t.deps, "invalid_task", t.id),
      grants: t.grants, // 仅 advance 校验和使用
      handoff: t.handoff, // 同上
      uses: t.uses, // 同上
      maxCost: t.maxCost, // 同上
      lease: t.lease, // 同上
      expires: t.expires, // 同上
      carry: t.carry, // 同上
      reads: t.reads, // 同上
      confirm: t.confirm, // 同上
      effect: t.effect, // 同上
      tiers: t.tiers, // 同上
      adopt: t.adopt, // 同上；omit 与 drill 另要看它指向谁
      along: t.along, // 仅 advance 与 drill 使用
      when: t.when, // advance 与 omit 都会核对
      before: t.before, // 同上
      premises: values,
      checks: t.checks,
      maxAttempts: max
    });
  });
  return csSort(byId);
}

function csSort(byId) {
  var degree = new Map();
  var children = new Map();
  byId.forEach(function (t) {
    degree.set(t.id, t.deps.length);
    children.set(t.id, []);
  });
  byId.forEach(function (t) {
    t.deps.forEach(function (d) {
      if (!byId.has(d)) csFail("missing_dependency", t.id + ":" + d);
      children.get(d).push(t.id);
    });
  });
  var order = [];
  byId.forEach(function (t) { if (!t.deps.length) order.push(t.id); });
  for (var i = 0; i < order.length; i++) {
    children.get(order[i]).forEach(function (c) {
      degree.set(c, degree.get(c) - 1);
      if (degree.get(c) === 0) order.push(c);
    });
  }
  if (order.length < byId.size) {
    // 剩余节点必有剩余依赖，沿依赖走必然进入环。
    var isLeft = function (id) { return degree.get(id) > 0; };
    var trail = [];
    var node = Array.from(byId.keys()).find(isLeft);
    while (trail.indexOf(node) < 0) {
      trail.push(node);
      node = byId.get(node).deps.find(isLeft);
    }
    csFail("cycle", trail.slice(trail.indexOf(node)).concat(node).join(">"));
  }
  return order.map(function (id) { return byId.get(id); });
}

function csValidBasis(b) {
  return csIsObject(b) && csHas(b, "spec") && csIsObject(b.premises) && csIsObject(b.deps);
}

function csValidCause(r) {
  return !csHas(r, "cause") || (r.basis === null && Array.isArray(r.cause) &&
    r.cause.every(function (x) { return typeof x === "string"; }));
}

// past 与 origin 所记的票据，必须是本任务已签发的票据。
function csValidPast(id, r) {
  var recs = {};
  recs[id] = r;
  var isOwn = function (ticket) { return typeof ticket === "string" && csIsIssued(ticket, recs); };
  return (!csHas(r, "origin") || isOwn(r.origin)) &&
    (!csHas(r, "past") || (Array.isArray(r.past) && r.past.every(function (v) {
      return csIsObject(v) && csValidBasis(v.basis) && csHas(v, "output") && isOwn(v.ticket);
    })));
}

// 暂存只能属于仍有效的票据，且恰为 output 与 error 之一。
function csValidStash(work, reading) {
  if (work === null || !csHas(work, "stash")) return true;
  var s = work.stash;
  if (work.ticket === null || !csIsObject(s)) return false;
  // 有任务声明 reads 时，产物可以附带读取记录。
  var noted = reading && csHas(s, "output") && csHas(s, "reads");
  return Object.keys(s).length === (noted ? 2 : 1) && (!noted || csIsVersions(s.reads)) &&
    (csHas(s, "output") || typeof s.error === "string");
}

// 退回记录写明退回了哪张票据的产物、为什么。票据必须是本任务已签发的。
function csValidRecall(id, r) {
  if (r.work === null || !csHas(r.work, "recall")) return true;
  var v = r.work.recall;
  var own = {};
  own[id] = r;
  return csIsObject(v) && typeof v.reason === "string" && v.reason !== "" &&
    typeof v.ticket === "string" && csIsIssued(v.ticket, own);
}

// 没有传 recall 时返回空对象，之后一律查不到要退回的票据。
function csLoadRecall(input, order, recs) {
  if (input.recall === undefined) return {};
  if (!csIsObject(input.recall)) csFail("invalid_recall", "recall");
  // 操作编号不随退回更换，外部会当成已经做过，因此不接受声明了 effect 的任务。
  var barred = new Set(order.filter(function (t) { return t.effect === true; }).map(function (t) { return t.id; }));
  Object.keys(input.recall).forEach(function (ticket) {
    var reason = input.recall[ticket];
    var ok = typeof reason === "string" && reason !== "" && csIsIssued(ticket, recs) &&
      !barred.has(ticket.slice(0, ticket.lastIndexOf("#")));
    if (!ok) csFail("invalid_recall", "recall." + ticket);
  });
  return input.recall;
}

// 从旧版本中删去退回的产物，返回删去的票据。kept 是仍在使用的产物的票据，它没有退回，不动。
function csPurge(rec, recall, kept) {
  var past = Array.isArray(rec.past) ? rec.past : [];
  var dropped = past.filter(function (v) {
    return csIsObject(v) && v.ticket !== kept && csHas(recall, v.ticket);
  });
  if (!dropped.length) return [];
  rec.past = past.filter(function (v) { return dropped.indexOf(v) < 0; });
  if (!rec.past.length) delete rec.past;
  return dropped.map(function (v) { return v.ticket; });
}

// 留存的被拒产物，必须来自本任务已签发的票据。
function csCheckRefused(recs) {
  Object.keys(recs).forEach(function (id) {
    var work = recs[id].work;
    if (!work || !csHas(work, "refused")) return;
    var v = work.refused;
    var own = {};
    own[id] = recs[id];
    var ok = csIsObject(v) && csHas(v, "output") && typeof v.ticket === "string" && csIsIssued(v.ticket, own) &&
      (!csHas(v, "reads") || csIsVersions(v.reads));
    if (!ok) csFail("invalid_state", "state.tasks." + id);
  });
}

function csLoadState(state, explain, restore, stash, reading) {
  if (state === undefined || state === null) return { version: 1, tasks: {} };
  if (!csIsObject(state) || state.version !== 1 || !csIsObject(state.tasks)) csFail("invalid_state", "state");
  Object.keys(state.tasks).forEach(function (id) {
    var r = state.tasks[id];
    var ok = csIsId(id) && csIsObject(r) && csIsCount(r.issued) && csIsCount(r.rev) &&
      csHas(r, "output") && (r.basis === null || (csValidBasis(r.basis) && r.rev > 0)) &&
      (r.work === null || (r.basis === null && csIsObject(r.work) && csValidBasis(r.work.basis) &&
        csIsCount(r.work.fails) && Array.isArray(r.work.feedback) &&
        (r.work.ticket === null || r.work.ticket === id + "#" + r.issued))) &&
      (!explain || csValidCause(r)) && (!restore || csValidPast(id, r)) &&
      (!stash || csValidStash(r.work, reading)) && csValidRecall(id, r);
    if (!ok) csFail("invalid_state", "state.tasks." + id);
  });
  return state;
}

function csLoadResults(results, confirmers) {
  if (results === undefined) return [];
  if (!Array.isArray(results)) csFail("invalid_result", "results");
  results.forEach(function (r, i) {
    var ok = csIsObject(r) && typeof r.ticket === "string";
    // 只有声明了 confirm 的任务读取 unchanged，其他任务附带时照旧忽略。
    if (ok && csHas(r, "unchanged") && confirmers.has(r.ticket.slice(0, Math.max(0, r.ticket.lastIndexOf("#"))))) {
      ok = r.unchanged === true && !csHas(r, "output") && !csHas(r, "error");
    } else if (ok) {
      ok = csHas(r, "output") !== csHas(r, "error") && (!csHas(r, "error") || typeof r.error === "string");
    }
    if (!ok) csFail("invalid_result", "results[" + i + "]");
  });
  return results;
}

function csBasisDiff(old, now, settled, uses) {
  var reasons = [];
  if (!csEqual(old.spec, now.spec)) reasons.push("spec_changed");
  Object.keys(now.premises).concat(Object.keys(old.premises).filter(function (k) {
    return !csHas(now.premises, k);
  })).forEach(function (k) {
    if (!csHas(old.premises, k) || !csHas(now.premises, k) || !csEqual(old.premises[k], now.premises[k])) {
      reasons.push("premise_changed:" + k);
    }
  });
  var deps = Object.keys(now.deps);
  if (deps.length !== Object.keys(old.deps).length ||
      !deps.every(function (d) { return csHas(old.deps, d); })) {
    reasons.push("deps_changed");
  } else if (settled) {
    deps.forEach(function (d) {
      var was = old.deps[d];
      // 现在为 null 表示上游已省略，没有字段可逐个比较。
      if (csHas(uses, d) && csIsObject(was) && now.deps[d] !== null) {
        uses[d].forEach(function (f) {
          if (!csHas(was, f) || !csEqual(was[f], now.deps[d][f])) reasons.push("upstream_changed:" + d + ":" + f);
        });
      } else if (was !== now.deps[d]) reasons.push("upstream_changed:" + d);
    });
  }
  return reasons;
}

// 从旧依据中去掉任务已不再声明的前提、已不再依赖的上游，返回去掉的项。
// 只减不增：剩下的取值不动，新增或更换的依赖留给 csBasisDiff 判为变化。
function csTrim(old, now) {
  var dropped = [];
  [["premises", "premise:"], ["deps", "dep:"]].forEach(function (part) {
    Object.keys(old[part[0]]).forEach(function (name) {
      if (csHas(now[part[0]], name)) return;
      delete old[part[0]][name];
      dropped.push(part[1] + name);
    });
  });
  return dropped;
}

function csCheckHandoffs(order) {
  order.forEach(function (t) {
    if (t.handoff !== undefined && !csIdList(t.handoff, "invalid_task", t.id).length) csFail("invalid_task", t.id);
  });
}

// uses 由下游声明。取用字段必须在上游的 handoff 中，上游一经验收就必定存在，比较才不会落空。
function csCheckUses(order) {
  var offered = new Map(); // 拓扑序保证上游先登记
  order.forEach(function (t) {
    offered.set(t.id, t.handoff || []);
    if (t.uses === undefined) t.uses = {};
    if (!csIsObject(t.uses)) csFail("invalid_uses", t.id);
    Object.keys(t.uses).forEach(function (d) {
      var at = t.id + ":" + d;
      if (t.deps.indexOf(d) < 0 || !csIdList(t.uses[d], "invalid_uses", at).length) csFail("invalid_uses", at);
      t.uses[d].forEach(function (f) {
        if (offered.get(d).indexOf(f) < 0) csFail("invalid_uses", at + ":" + f);
      });
    });
  });
}

// 引用的上游必须是直接依赖。advance 另要求字段列在其 handoff 中，上游一经验收就必定有值可取。
function csCheckRefs(order, strict) {
  var offered = new Map(); // 拓扑序保证上游先登记
  order.forEach(function (t) {
    offered.set(t.id, t.handoff || []);
    t.checks.forEach(function (c, i) {
      csRefs(c).forEach(function (k) {
        var ref = c[k + "From"];
        if (t.deps.indexOf(ref[0]) < 0 || (strict && offered.get(ref[0]).indexOf(ref[1]) < 0)) {
          csFail("invalid_check", t.id + ".checks[" + i + "]");
        }
      });
    });
  });
}

// before 在派发前核对上游的字段。写法同断言，但 path 从上游任务开始。
function csCheckBefore(order) {
  var offered = new Map(); // 拓扑序保证上游先登记
  order.forEach(function (t) {
    offered.set(t.id, Array.isArray(t.handoff) ? t.handoff : []);
    if (t.before === undefined) return;
    var at = t.id + ".before";
    if (!Array.isArray(t.before) || !t.before.length) csFail("invalid_check", at);
    csValidateChecks(t.before, t.id, true, "before");
    t.before.forEach(function (c, i) {
      var sources = [c.path || []].concat(csRefs(c).map(function (k) { return c[k + "From"]; }));
      var ok = sources.every(function (s) {
        return t.deps.indexOf(s[0]) >= 0 && offered.get(s[0]).indexOf(s[1]) >= 0;
      });
      if (!ok) csFail("invalid_check", at + "[" + i + "]");
    });
  });
}

// 返回未通过的核对项。只在上游均有定论时调用，取的是上游当前的产物。
function csUnmet(t, recs) {
  if (t.before === undefined) return [];
  var products = {};
  t.deps.forEach(function (d) { products[d] = recs[d].output; });
  return t.before.filter(function (c) {
    // 断言可以要求字段存在或等于 null；这里 null 就是未知，不能放行。
    var blank = { id: c.id, type: "type", path: c.path, value: "null" };
    return csRunCheck(blank, products, recs).pass || !csRunCheck(c, products, recs).pass;
  }).map(function (c) { return "before_unmet:" + c.id; });
}

// 上游已有定论：验收通过，或确定不需要做。
function csIsDone(s) {
  return s === "accepted" || s === "skipped";
}

// when 由上游已验收的字段决定要不要做。把关步骤一旦省略就等于放行，因此不接受。
function csCheckWhen(order) {
  var known = new Map(); // 拓扑序保证上游先登记
  order.forEach(function (t) {
    known.set(t.id, t);
    if (t.when === undefined) return;
    var ok = Array.isArray(t.when) && t.when.length === 2 && t.when.every(csIsId) && t.deps.indexOf(t.when[0]) >= 0;
    var source = ok ? known.get(t.when[0]) : null;
    // 上游自己可能被省略时，结论不一定存在。
    if (!ok || source.when !== undefined ||
        !Array.isArray(source.handoff) || source.handoff.indexOf(t.when[1]) < 0 ||
        (t.grants || []).length > 0 ||
        t.checks.some(function (c) { return c.final === true; }) ||
        csIsCited(order, [], t.id)) csFail("invalid_when", t.id);
  });
}

// 上游验收后，把旧依据统一为当前取用字段。版本号未变，说明下游见过现有取值；不再取用的字段随之丢弃。
function csRebase(t, old, recs) {
  if (!old) return;
  Object.keys(t.uses).forEach(function (d) {
    if (!csHas(old.deps, d)) return;
    var seen = old.deps[d];
    if (csIsObject(seen)) old.deps[d] = csFields(t.uses[d], seen);
    else if (seen === recs[d].rev) old.deps[d] = csFields(t.uses[d], recs[d].output);
  });
}

// 返回授权失效的任务及原因。没有任务声明授权时，不读取 grants 与 asOf。
function csDenials(input, order) {
  var denied = new Map();
  order.forEach(function (t) { t.grants = csIdList(t.grants, "invalid_task", t.id); });
  if (!order.some(function (t) { return t.grants.length > 0; })) return denied;
  if (!Number.isFinite(input.asOf)) csFail("invalid_as_of", "asOf");
  var grants = input.grants === undefined ? {} : input.grants;
  if (!csIsObject(grants)) csFail("invalid_grant", "grants");
  Object.keys(grants).forEach(function (name) {
    var g = grants[name];
    if (!csIsObject(g) || !Number.isFinite(g.until) || typeof g.revoked !== "boolean") {
      csFail("invalid_grant", "grants." + name);
    }
  });
  order.forEach(function (t) {
    var reasons = [];
    t.grants.forEach(function (name) {
      if (!csHas(grants, name)) reasons.push("grant_missing:" + name);
      else if (grants[name].revoked) reasons.push("grant_revoked:" + name);
      else if (input.asOf >= grants[name].until) reasons.push("grant_expired:" + name);
    });
    if (reasons.length) denied.set(t.id, reasons);
  });
  return denied;
}

// 没有任务声明期限时返回 false，此时不读取 asOf 与 work.due。
function csCheckLeases(input, order) {
  var leased = order.filter(function (t) { return t.lease !== undefined; });
  if (!leased.length) return false;
  if (!Number.isFinite(input.asOf)) csFail("invalid_as_of", "asOf");
  leased.forEach(function (t) {
    var ok = Number.isFinite(t.lease) && t.lease > 0;
    var due = ok ? input.asOf + t.lease : null;
    // 期限过小会被浮点舍入吞掉，票据刚签发就逾期。
    if (!ok || !Number.isFinite(due) || due <= input.asOf) csFail("invalid_lease", t.id);
  });
  return true;
}

// 截止时刻只能属于仍有效的票据。
function csCheckDues(order, recs) {
  order.forEach(function (t) {
    var work = csHas(recs, t.id) ? recs[t.id].work : null;
    if (t.lease === undefined || !work || !csHas(work, "due")) return;
    if (work.ticket === null || !Number.isFinite(work.due)) csFail("invalid_state", "state.tasks." + t.id);
  });
}

// 截止时刻字段必须列在本任务的 handoff 中，否则会被裁掉，无从核对。
function csCheckExpires(input, order) {
  var timed = order.filter(function (t) { return t.expires !== undefined; });
  if (timed.length && !Number.isFinite(input.asOf)) csFail("invalid_as_of", "asOf");
  timed.forEach(function (t) {
    if ((t.handoff || []).indexOf(t.expires) < 0) csFail("invalid_expires", t.id);
    t.asOf = input.asOf; // 随任务带给 csInspect，不写入检查点。
  });
}

// 其他检查都通过，只是过期。
function csIsLapsed(failed) {
  return failed.length === 1 && failed[0].id === "$expires" && failed[0].reason === "expired";
}

// 没有任务声明 carry 时返回 null，此时不读取 progress 与 work.progress。
function csCheckCarry(input, order) {
  var carriers = order.filter(function (t) { return t.carry !== undefined; });
  if (!carriers.length) return null;
  carriers.forEach(function (t) {
    if (!csIdList(t.carry, "invalid_carry", t.id).length) csFail("invalid_carry", t.id);
  });
  var progress = input.progress === undefined ? {} : input.progress;
  if (!csIsObject(progress)) csFail("invalid_progress", "progress");
  Object.keys(progress).forEach(function (ticket) {
    if (!csIsObject(progress[ticket])) csFail("invalid_progress", "progress." + ticket);
  });
  return progress;
}

// 次数用尽后进度仍保留，因此不要求票据有效。
function csCheckProgress(order, recs) {
  order.forEach(function (t) {
    var work = csHas(recs, t.id) ? recs[t.id].work : null;
    if (t.carry === undefined || !work || !csHas(work, "progress")) return;
    if (!csIsObject(work.progress)) csFail("invalid_state", "state.tasks." + t.id);
  });
}

// 只留 carry 列出的字段。缺任一字段即返回 null：残缺的进度会让执行者跳过没有记录的部分。
function csCarried(t, progress) {
  var kept = csFields(t.carry, progress);
  return Object.keys(kept).length === t.carry.length ? kept : null;
}

// 来源名称到版本的表。null 表示查过但不存在。
function csIsVersions(v) {
  return csIsObject(v) && Object.keys(v).every(function (name) {
    return v[name] === null || (typeof v[name] === "string" && v[name] !== "");
  });
}

// 没有任务声明 reads 时返回 false，此时不读取 sources、结果中的 reads 和已存的读取记录。
function csCheckReads(input, order) {
  order.forEach(function (t) {
    if (t.reads !== undefined && typeof t.reads !== "boolean") csFail("invalid_reads", t.id);
  });
  var readers = order.filter(function (t) { return t.reads === true; });
  if (!readers.length) return false;
  if (!csIsVersions(input.sources)) csFail("invalid_sources", "sources");
  readers.forEach(function (t) { t.sources = input.sources; }); // 随任务带给核对函数，不写入检查点。
  return true;
}

// 留存的旧版本只在开启 restore 时使用，因此也只在那时核对。
function csCheckRecords(order, recs, restore) {
  order.forEach(function (t) {
    if (t.reads !== true || !csHas(recs, t.id)) return;
    var rec = recs[t.id];
    var bases = [rec.basis].concat(restore && rec.past ? rec.past.map(function (v) { return v.basis; }) : []);
    var ok = bases.every(function (b) { return !b || !csHas(b, "reads") || csIsVersions(b.reads); });
    if (!ok) csFail("invalid_state", "state.tasks." + t.id);
  });
}

// 执行出错没有产物，附带的 reads 用不上，不核对。
function csCheckReports(order, results) {
  var readers = new Set(order.filter(function (t) { return t.reads === true; }).map(function (t) { return t.id; }));
  results.forEach(function (r, i) {
    var id = r.ticket.slice(0, Math.max(0, r.ticket.lastIndexOf("#")));
    if (readers.has(id) && !csHas(r, "error") && csHas(r, "reads") && !csIsVersions(r.reads)) {
      csFail("invalid_result", "results[" + i + "]");
    }
  });
}

// 返回版本与当前不一致的来源。没有列出等同 null：现在不存在。
function csMoved(t, reads) {
  return Object.keys(reads).filter(function (name) {
    return reads[name] !== (csHas(t.sources, name) ? t.sources[name] : null);
  });
}

// 已验收产物的读取记录与当前来源的差异。没有记录不等于什么都没读，须重跑一次。
function csSourceDiff(t, basis) {
  if (t.reads !== true) return [];
  if (!csHas(basis, "reads")) return ["reads_unrecorded"];
  return csMoved(t, basis.reads).map(function (name) { return "source_changed:" + name; });
}

// 交回时的核对：执行期间来源可能已经改版，以执行者读到的版本为准。
function csReadGaps(t, result) {
  if (t.reads !== true) return [];
  if (!csHas(result, "reads")) return [{ id: "$reads", pass: false, reason: "unreported" }];
  return csMoved(t, result.reads).map(function (name) {
    return { id: "$reads:" + name, pass: false, reason: "changed" };
  });
}

// 返回可以确认旧产物的任务编号。把关的结论和有效期必须重新得出，因此不接受这类任务。
function csCheckConfirm(order) {
  order.forEach(function (t) {
    if (t.confirm === undefined) return;
    var barred = t.expires !== undefined || t.checks.some(function (c) { return c.final === true; });
    if (typeof t.confirm !== "boolean" || (t.confirm && barred)) csFail("invalid_confirm", t.id);
  });
  return new Set(order.filter(function (t) { return t.confirm === true; }).map(function (t) { return t.id; }));
}

// origin 决定花费归哪张票据，因此启用 confirm 时也要核对。past 只供 restore 使用，这里不看。
function csCheckOrigins(order, recs) {
  order.forEach(function (t) {
    if (t.confirm !== true || !csHas(recs, t.id) || !csHas(recs[t.id], "origin")) return;
    var own = { issued: recs[t.id].issued, origin: recs[t.id].origin };
    if (!csValidPast(t.id, own)) csFail("invalid_state", "state.tasks." + t.id);
  });
}

// 上次验收的产物。没有 origin 就说不清它由哪张票据产出，不提供确认。
function csPrevious(rec) {
  return rec.rev > 0 && csHas(rec, "origin") ? { output: rec.output } : null;
}

// 到期、来源变化或确认旧产物时，只看依据判断不了是不是同一次操作，因此不接受同时启用。
function csCheckEffect(order) {
  order.forEach(function (t) {
    if (t.effect === undefined) return;
    var barred = t.expires !== undefined || t.reads === true || t.confirm === true;
    if (typeof t.effect !== "boolean" || (t.effect && barred)) csFail("invalid_effect", t.id);
  });
}

// 操作记录：上一次派发的操作编号，以及当时的依据。编号必须是本任务已签发的票据。
function csCheckOperations(order, recs) {
  order.forEach(function (t) {
    if (t.effect !== true || !csHas(recs, t.id) || !csHas(recs[t.id], "effect")) return;
    var op = recs[t.id].effect;
    var own = {};
    own[t.id] = recs[t.id];
    var ok = csIsObject(op) && csValidBasis(op.basis) && typeof op.key === "string" && csIsIssued(op.key, own);
    if (!ok) csFail("invalid_state", "state.tasks." + t.id);
  });
}

// 当前票据的操作编号。记录的依据与票据一致，才是同一次操作；否则返回 null，不猜。
function csKey(t, rec) {
  var same = csHas(rec, "effect") && !csBasisDiff(rec.effect.basis, rec.work.basis, true, t.uses).length;
  return same ? rec.effect.key : null;
}

// 没有任务声明 tiers 时返回 false，此时不读取 state.tiers。
function csCheckTiers(order) {
  var tiered = order.filter(function (t) { return t.tiers !== undefined; });
  tiered.forEach(function (t) {
    var count = csIdList(t.tiers, "invalid_tiers", t.id).length;
    // 把关的结论对不对，断言看不出来，不能先用便宜的做法。档数多于次数时，后面的档用不上。
    var barred = t.checks.some(function (c) { return c.final === true; });
    if (!count || count > t.maxAttempts || barred) csFail("invalid_tiers", t.id);
  });
  return tiered.length > 0;
}

// 档位按票据存名称，不存第几档：增删或重排 tiers 后，仍知道当时用的是哪种做法。
function csLoadTiers(state) {
  var tiers = csHas(state, "tiers") ? state.tiers : {};
  if (!csIsObject(tiers)) csFail("invalid_state", "state.tiers");
  Object.keys(tiers).forEach(function (ticket) {
    if (!csIsIssued(ticket, state.tasks) || !csIsId(tiers[ticket])) csFail("invalid_state", "state.tiers." + ticket);
  });
  state.tiers = tiers;
  return tiers;
}

// 失败是否与做法无关。出错、逾期、来源改版、产物过期或引用值未知，都看不出这一档行不行。
function csIsNeutral(f) {
  return csIsObject(f) && (f.id === "$error" ||
    ["overdue", "changed", "expired", "reference_invalid"].indexOf(f.reason) >= 0);
}

// 下一张票据用哪一档。须在签发前调用，此时最新的票据就是没通过的那张。
function csNextTier(t, rec, tiers) {
  var work = rec.work;
  var last = work && work.fails ? t.id + "#" + rec.issued
    : work && csHas(work, "recall") ? work.recall.ticket : null;
  var index = last !== null && csHas(tiers, last) ? t.tiers.indexOf(tiers[last]) : -1;
  if (index < 0) return t.tiers[0]; // 从头做、没有记录，或那一档已删去。
  // 被退回的产物通过了断言，却仍不成立，与没通过一样升一档。
  var stay = work.fails > 0 && work.feedback.every(csIsNeutral);
  return t.tiers[stay ? index : Math.min(index + 1, t.tiers.length - 1)];
}

// 没有任务声明 adopt 时返回 false。采用等于认定这一步不用做，因此把关、限时或须另行查证的步骤不接受。
function csCheckAdopt(order) {
  var known = new Map(); // 拓扑序保证上游先登记
  order.forEach(function (t) {
    known.set(t.id, t);
    if (t.adopt === undefined) return;
    var barred = (t.grants || []).length > 0 || t.expires !== undefined || t.reads === true ||
      t.effect === true || t.confirm === true || t.checks.some(function (c) { return c.final === true; });
    if (barred || t.deps.indexOf(t.adopt) < 0) csFail("invalid_adopt", t.id);
    var given = csIsObject(t.uses) && csHas(t.uses, t.adopt) ? t.uses[t.adopt] : known.get(t.adopt).handoff;
    // 上游没有声明 handoff 时交出整份产物，缺不缺字段要到核对时才知道。
    if (t.handoff && Array.isArray(given) && t.handoff.some(function (k) { return given.indexOf(k) < 0; })) {
      csFail("invalid_adopt", t.id);
    }
  });
  return order.some(function (t) { return t.adopt !== undefined; });
}

// 采用记录只能属于已验收的产物。
function csCheckAdopted(recs) {
  Object.keys(recs).forEach(function (id) {
    if (!csHas(recs[id], "adopted")) return;
    if (recs[id].adopted !== true || !recs[id].basis) csFail("invalid_state", "state.tasks." + id);
  });
}

// 用本任务自己的断言，核对它会从该上游收到的输入。判断能否采用与说明差在哪共用，不另设标准。
// 只在上游均有定论时调用。
function csMeet(t, recs) {
  var given = recs[t.adopt].output;
  if (csHas(t.uses, t.adopt)) given = csFields(t.uses[t.adopt], given);
  var verdict = csInspect(t, given, recs);
  return { output: csPick(t, given), evidence: verdict.evidence, failed: verdict.failed };
}

// 没有任务声明 along 时返回 false。一起做时上一步还没验收，因此把关、限时、须另行查证或有外部动作的步骤不接受。
function csCheckAlong(order) {
  order.forEach(function (t) {
    if (t.along === undefined) return;
    var barred = (t.grants || []).length > 0 || t.before !== undefined || t.when !== undefined ||
      t.expires !== undefined || t.reads === true || t.effect === true || t.confirm === true ||
      t.checks.some(function (c) { return c.final === true; });
    if (typeof t.along !== "boolean" || (t.along && barred)) csFail("invalid_along", t.id);
  });
  return order.some(function (t) { return t.along === true; });
}

// 核对检查点里的清单与来历，以及结果中一起交来的内容。只在有任务声明 along 时调用。
function csCheckShared(recs, results) {
  Object.keys(recs).forEach(function (id) {
    var rec = recs[id], work = rec.work;
    var sourced = !csHas(rec, "via") ||
      (rec.basis !== null && typeof rec.via === "string" && csIsIssued(rec.via, recs));
    var listed = !work || !csHas(work, "along") || (work.ticket !== null && csIsObject(work.along) &&
      Object.keys(work.along).every(function (k) { return csValidBasis(work.along[k]); }));
    if (!sourced || !listed) csFail("invalid_state", "state.tasks." + id);
  });
  results.forEach(function (r, i) {
    if (csHas(r, "along") && !csIsObject(r.along)) csFail("invalid_result", "results[" + i + "]");
  });
}

// 派发时给出的要求。写成依据的形状，之后可以直接比较；上游还没有产物，版本一律为 null。
function csAsked(t) {
  var deps = {};
  t.deps.forEach(function (d) { deps[d] = null; });
  return { spec: t.spec, premises: t.premises, deps: deps };
}

// 可以随 t 的票据一起交回的步骤，按拓扑序。asked 是派发时存下的要求，签发时还没有，传 null。
// 上游都在这张票据里的才列入，因此某一步去掉后，依赖它的也随之去掉。
function csBundle(t, order, recs, asked) {
  // 结论要先由引擎核对，通过之前不把后面的步骤给出去。
  if (t.checks.some(function (c) { return c.final === true; })) return [];
  var inside = new Set([t.id]);
  return order.filter(function (s) {
    var rec = csHas(recs, s.id) ? recs[s.id] : null;
    var fit = s.along === true && s.deps.length > 0 && s.deps.every(function (d) { return inside.has(d); }) &&
      !(rec && (rec.basis || rec.work)) &&
      (!asked || (csHas(asked, s.id) && !csBasisDiff(asked[s.id], csAsked(s), false, s.uses).length));
    if (fit) inside.add(s.id);
    return fit;
  });
}

// 花费算在哪张票据上。一起交来的产物没有自己的票据，算在交回它的那张上。
function csPayer(id, rec) {
  return csHas(rec, "via") ? rec.via : csSource(id, rec);
}

function csIsCost(v) {
  return Number.isFinite(v) && v >= 0;
}

function csIsIssued(ticket, recs) {
  var cut = ticket.lastIndexOf("#");
  var id = ticket.slice(0, Math.max(0, cut));
  var serial = ticket.slice(cut + 1);
  return cut > 0 && /^[1-9][0-9]*$/.test(serial) && csHas(recs, id) && Number(serial) <= recs[id].issued;
}

// 花费、用量和越界共用：核对已有记录 book，再按票据记入本轮上报的 field。
// 入账与产物是否被采用无关。冲突不再变回数字，账目因此不受到达顺序影响。
function csRecord(book, at, field, code, recs, results) {
  if (!csIsObject(book)) csFail("invalid_state", at);
  Object.keys(book).forEach(function (ticket) {
    var v = book[ticket];
    if (!csIsIssued(ticket, recs) || (v !== "conflict" && !csIsCost(v))) csFail("invalid_state", at + "." + ticket);
  });
  results.forEach(function (r, i) {
    var v = r[field];
    if (v === undefined || v === null) return; // 没报就是未知，不当作 0。
    if (!csIsCost(v)) csFail(code, "results[" + i + "]." + field);
    if (!csIsIssued(r.ticket, recs)) return;
    if (!csHas(book, r.ticket)) book[r.ticket] = v;
    else if (book[r.ticket] !== v) book[r.ticket] = "conflict";
  });
  return book;
}

// 用量与越界各记一本，一项没报或冲突不影响另一项。
function csLoadMeter(state, results) {
  var meter = csHas(state, "meter") ? state.meter : {};
  if (!csIsObject(meter)) csFail("invalid_state", "state.meter");
  CS_METERED.forEach(function (m) {
    meter[m] = csRecord(csHas(meter, m) ? meter[m] : {}, "state.meter." + m, m, "invalid_metric", state.tasks, results);
  });
  state.meter = meter;
  return meter;
}

// 账本要逐张列出票据，故先核对总数：既避免异常检查点长时间空转，也不签发下轮会被拒绝的票据。
function csCheckTickets(recs, planned) {
  var total = Object.keys(recs).reduce(function (n, id) { return n + recs[id].issued; }, planned);
  if (total > CS_MAX_TICKETS) csFail("invalid_state", "state.tasks");
}

function csTotal(sum) {
  var n = Number(sum.toPrecision(15));
  return Number.isFinite(n) ? n : null;
}

// 账本顺序：先图内任务，再已移出图的任务，它们也花过钱。排序使结果不依赖检查点的键顺序。
function csOwners(order, recs) {
  var ids = order.map(function (t) { return t.id; });
  var inGraph = new Set(ids);
  return ids.concat(Object.keys(recs).filter(function (id) { return !inGraph.has(id); }).sort());
}

// 未设预算时返回 false，此时不读取 maxCost 与 state.reserved。
function csCheckBudget(input, order) {
  if (input.budget === undefined) return false;
  if (!csIsCost(input.budget) || input.ledger !== true) csFail("invalid_budget", "budget");
  order.forEach(function (t) {
    if (!csIsCost(t.maxCost)) csFail("invalid_budget", t.id);
  });
  return true;
}

function csLoadReserved(state) {
  var reserved = csHas(state, "reserved") ? state.reserved : {};
  if (!csIsObject(reserved)) csFail("invalid_state", "state.reserved");
  Object.keys(reserved).forEach(function (ticket) {
    if (!csIsIssued(ticket, state.tasks) || !csIsCost(reserved[ticket])) {
      csFail("invalid_state", "state.reserved." + ticket);
    }
  });
  state.reserved = reserved;
  return reserved;
}

// 已占用额度分两部分：open 属于仍有效的未报票据，报账后可能减少；firm 是其余部分，不会因此减少。
function csOccupied(order, state) {
  var recs = state.tasks, costs = state.ledger, reserved = state.reserved;
  csCheckTickets(recs, 0); // 先核对总数，再逐张累加。
  var live = new Set(order.map(function (t) {
    var work = recs[t.id].work;
    return work ? work.ticket : null;
  }));
  var used = { firm: 0, open: 0 };
  csOwners(order, recs).forEach(function (id) {
    for (var n = 1; n <= recs[id].issued; n++) {
      var ticket = id + "#" + n;
      var filed = csHas(costs, ticket);
      if (filed && costs[ticket] !== "conflict") {
        used.firm += costs[ticket];
        continue;
      }
      if (!csHas(reserved, ticket)) csFail("invalid_budget", ticket);
      used[!filed && live.has(ticket) ? "open" : "firm"] += reserved[ticket];
    }
  });
  return used;
}

// 预算也按 15 位有效数字比较，否则位数更多的预算会误拒恰好相等的额度。溢出视为放不下。
function csFits(sum, budget) {
  var n = csTotal(sum);
  return n !== null && n <= Math.max(budget, csTotal(budget));
}

// 产出当前产物的票据：沿用旧版本时另有记录，否则就是最新票据。
function csSource(id, rec) {
  // 采用上游或随上一步一起交来的，不属于本任务的任何票据。
  if (rec.adopted === true || csHas(rec, "via")) return null;
  return csHas(rec, "origin") ? rec.origin : id + "#" + rec.issued;
}

// 花费、用量和越界共用的合计。有一张票据没报或冲突，合计就是未知。
function csSumUp(order, recs, status, book) {
  var known = 0, accepted = 0, unreported = [], conflicts = [];
  var paid = new Set(); // 已计入 accepted 的票据
  csOwners(order, recs).forEach(function (id) {
    for (var n = 1; n <= recs[id].issued; n++) {
      var ticket = id + "#" + n;
      if (!csHas(book, ticket)) unreported.push(ticket);
      else if (book[ticket] === "conflict") conflicts.push(ticket);
      else known += book[ticket];
    }
    // 采用来的产物没有自己的票据，花费已经算在上游。一张票据交了几步的，也只算一次。
    var payer = status[id] === "accepted" ? csPayer(id, recs[id]) : null;
    if (payer !== null && !paid.has(payer)) {
      paid.add(payer);
      var spent = book[payer];
      accepted = accepted !== null && typeof spent === "number" ? accepted + spent : null;
    }
  });
  return {
    known: csTotal(known),
    total: unreported.length + conflicts.length ? null : csTotal(known),
    accepted: accepted === null ? null : csTotal(accepted),
    unreported: unreported,
    conflicts: conflicts
  };
}

function csLedger(order, recs, status, costs, reserved) {
  var sums = csSumUp(order, recs, status, costs);
  var out = {
    rework: Object.keys(recs).reduce(function (n, id) { return n + Math.max(0, recs[id].issued - 1); }, 0),
    knownCost: sums.known,
    totalCost: sums.total,
    acceptedCost: sums.accepted,
    unreported: sums.unreported,
    conflicts: sums.conflicts
  };
  if (reserved) {
    out.reserved = csTotal(sums.unreported.concat(sums.conflicts).reduce(function (sum, ticket) {
      return sum + reserved[ticket];
    }, 0));
  }
  return out;
}

// 账单记录按票据存放：签发原因，以及重跑后产物是否变化。
function csLoadBill(state) {
  var bill = csHas(state, "bill") ? state.bill : {};
  if (!csIsObject(bill)) csFail("invalid_state", "state.bill");
  Object.keys(bill).forEach(function (ticket) {
    var b = bill[ticket];
    var ok = csIsIssued(ticket, state.tasks) && csIsObject(b) &&
      Array.isArray(b.reasons) && b.reasons.length > 0 &&
      b.reasons.every(function (r) { return typeof r === "string"; }) &&
      (!csHas(b, "changed") || typeof b.changed === "boolean");
    if (!ok) csFail("invalid_state", "state.bill." + ticket);
  });
  state.bill = bill;
  return bill;
}

// 同一任务中原因完全相同的票据合为一行。没有记录的票据不猜原因，只有第 1 张必为首次执行。
function csBill(order, recs, costs, bill) {
  var rows = [];
  csOwners(order, recs).forEach(function (id) {
    var groups = new Map();
    for (var n = 1; n <= recs[id].issued; n++) {
      var ticket = id + "#" + n;
      var entry = csHas(bill, ticket) ? bill[ticket] : { reasons: [n === 1 ? "first_run" : "cause_unrecorded"] };
      var key = JSON.stringify(entry.reasons);
      if (!groups.has(key)) {
        groups.set(key, { id: id, reasons: entry.reasons, tickets: 0, cost: 0, changed: 0, unchanged: 0 });
      }
      var row = groups.get(key);
      var paid = costs[ticket];
      row.tickets += 1;
      row.cost = row.cost !== null && typeof paid === "number" ? row.cost + paid : null;
      if (entry.changed === true) row.changed += 1;
      if (entry.changed === false) row.unchanged += 1;
    }
    groups.forEach(function (row) {
      if (row.cost !== null) row.cost = csTotal(row.cost);
      rows.push(row);
    });
  });
  return rows;
}

function csAdvance(input) {
  if (input.explain !== undefined && typeof input.explain !== "boolean") csFail("invalid_explain", "explain");
  if (input.ledger !== undefined && typeof input.ledger !== "boolean") csFail("invalid_ledger", "ledger");
  if (input.restore !== undefined && typeof input.restore !== "boolean") csFail("invalid_restore", "restore");
  if (input.stash !== undefined && typeof input.stash !== "boolean") csFail("invalid_stash", "stash");
  if (input.salvage !== undefined && typeof input.salvage !== "boolean") csFail("invalid_salvage", "salvage");
  if (input.narrow !== undefined && typeof input.narrow !== "boolean") csFail("invalid_narrow", "narrow");
  // 账单的原因取自 decisions，花费取自账本，缺一不可。
  if (input.bill !== undefined && (typeof input.bill !== "boolean" ||
      (input.bill && !(input.explain === true && input.ledger === true)))) csFail("invalid_bill", "bill");
  // 花费、返工、用量和越界须出自同一份记录，因此要求同时开启账本。
  if (input.meter !== undefined && (typeof input.meter !== "boolean" ||
      (input.meter && input.ledger !== true))) csFail("invalid_meter", "meter");
  var explain = input.explain === true;
  var restore = input.restore === true;
  var stash = input.stash === true;
  var salvage = input.salvage === true;
  var narrow = input.narrow === true;
  var order = csLoadGraph(input);
  csCheckHandoffs(order);
  csCheckUses(order);
  csCheckRefs(order, true);
  csCheckBefore(order);
  var adopting = csCheckAdopt(order);
  var sharing = csCheckAlong(order);
  csCheckWhen(order);
  var confirmers = csCheckConfirm(order);
  csCheckEffect(order);
  var tiered = csCheckTiers(order);
  var denied = csDenials(input, order);
  var leased = csCheckLeases(input, order);
  csCheckExpires(input, order);
  var progress = csCheckCarry(input, order);
  var budgeted = csCheckBudget(input, order);
  var reading = csCheckReads(input, order);
  var state = csLoadState(input.state, explain, restore, stash, reading);
  csCheckDues(order, state.tasks);
  csCheckProgress(order, state.tasks);
  csCheckRecords(order, state.tasks, restore);
  csCheckOrigins(order, state.tasks);
  csCheckOperations(order, state.tasks);
  var tiers = tiered ? csLoadTiers(state) : null;
  if (salvage) csCheckRefused(state.tasks);
  if (adopting) csCheckAdopted(state.tasks);
  var recall = csLoadRecall(input, order, state.tasks);
  var results = csLoadResults(input.results, confirmers);
  csCheckReports(order, results);
  if (sharing) csCheckShared(state.tasks, results);
  var limit = input.maxParallel === undefined ? order.length : input.maxParallel;
  if (!csIsCount(limit) || limit < 1) csFail("invalid_parallel", "maxParallel");

  // 必须先于调度记账：本轮才签发的票据不可能已有花费。
  if (input.ledger === true) {
    state.ledger = csRecord(csHas(state, "ledger") ? state.ledger : {}, "state.ledger", "cost", "invalid_cost",
      state.tasks, results);
  }
  var meter = input.meter === true ? csLoadMeter(state, results) : null;
  var reserved = budgeted ? csLoadReserved(state) : null;
  var bill = input.bill === true ? csLoadBill(state) : null;

  var recs = state.tasks;
  var status = {};
  var reused = [], invalidated = [], cancelled = [], dispatch = [], outstanding = [];
  var ready = [], restored = [], drawn = [], overdue = [], saved = [], narrowed = [], adopted = [], along = [];
  var extras = new Map(); // 本轮随已验收的票据一起交来、还没核对的产物
  var halts = new Map(); // 因核对、否决或预算未派发的任务及原因
  var rescued = new Map(); // 本轮复核后验收的任务及证据
  var gone = new Set(); // 本轮因退回而停用了产物的票据
  var bases = new Map();
  var firstResult = new Map();
  var receipts = results.map(function (r, i) {
    var repeated = firstResult.has(r.ticket);
    if (!repeated) firstResult.set(r.ticket, i);
    return { ticket: r.ticket, status: "rejected", reason: repeated ? "duplicate_in_batch" : "ticket_not_open" };
  });

  // 拓扑序单遍：处理某任务时，其上游在本轮的最终状态已经确定。
  order.forEach(function (t) {
    if (!csHas(recs, t.id)) recs[t.id] = { issued: 0, rev: 0, output: null, basis: null, work: null };
    var rec = recs[t.id];
    // 旧检查点可能存有整份产物，先裁剪再判断，之后的比较、转交和输出都只见交接字段。
    if (rec.output !== null) rec.output = csPick(t, rec.output);
    // 未开启 restore 时不校验 past，但仍要裁剪，以免敏感字段滞留。
    if (Array.isArray(rec.past)) {
      rec.past.forEach(function (v) {
        if (csIsObject(v) && csHas(v, "output")) v.output = csPick(t, v.output);
      });
    }
    if (rec.work && csIsObject(rec.work.stash) && csHas(rec.work.stash, "output")) {
      rec.work.stash.output = csPick(t, rec.work.stash.output);
    }
    if (salvage && rec.work && csHas(rec.work, "refused")) {
      rec.work.refused.output = csPick(t, rec.work.refused.output);
    }
    if (t.carry !== undefined && rec.work && csHas(rec.work, "progress")) {
      rec.work.progress = csCarried(t, rec.work.progress);
      if (!rec.work.progress) delete rec.work.progress;
    }
    var settled = t.deps.every(function (d) { return csIsDone(status[d]); });
    var basis = { spec: t.spec, premises: t.premises, deps: {} };
    t.deps.forEach(function (d) {
      basis.deps[d] = status[d] === "skipped" ? null // 没有做；检查点里留有旧产物也不采用。
        : csHas(t.uses, d) ? csFields(t.uses[d], recs[d].output) : recs[d].rev;
    });
    bases.set(t.id, basis);
    // 没有产物也没有有效票据的不收窄，否则改图之后仍会停在以前的失败上。
    var live = !narrow ? null : rec.basis || (rec.work && rec.work.ticket ? rec.work.basis : null);
    var dropped = live ? csTrim(live, basis) : [];
    // 操作记录须一起收窄，否则编号会更换，同一件事可能做两遍。
    if (live && t.effect === true && csHas(rec, "effect")) csTrim(rec.effect.basis, basis);
    if (settled) csRebase(t, rec.basis || (rec.work && rec.work.basis), recs);
    // 操作记录须在同一轮换算，等到签发时上游可能已换版本，就认不出是同一份内容。
    if (settled && t.effect === true && csHas(rec, "effect")) csRebase(t, rec.effect.basis, recs);
    // 授权不属于依据：失效只暂停任务，不作废产物与票据。
    // 派发前核对也是如此，每轮重看。上游未定时没有可信的取值，不核对。
    var unmet = settled ? csUnmet(t, recs) : [];
    var inactive = settled && (denied.has(t.id) || unmet.length > 0);

    var vetoes = [];
    if (rec.basis) {
      var reasons = csBasisDiff(rec.basis, basis, settled, t.uses);
      var intact = !reasons.length; // 规格、前提、依赖和上游都没变。
      var failed = reasons.length ? [] : csInspect(t, rec.output, settled ? recs : null).failed;
      // 被否决的产物留在原处：作废会触发重跑，等于允许反复尝试到合格为止。
      vetoes = csVetoes(t, failed);
      // 来源变化也不能解除否决。否决要看引用值而上游未定时，留到能判断时再看。
      var blind = !settled && t.checks.some(function (c) { return c.final === true && csRefs(c).length > 0; });
      var moved = vetoes.length || blind ? [] : csSourceDiff(t, rec.basis);
      if (moved.length) reasons = reasons.concat(moved);
      else if (failed.length && !vetoes.length) reasons = [csIsLapsed(failed) ? "product_expired" : "checks_failed"];
      var source = csSource(t.id, rec);
      // 退回不能解除否决。否决要看引用值而上游未定时，还不知道有没有被否决，也先不退。
      var pulled = csHas(recall, source) && !vetoes.length && (reasons.length > 0 || !blind);
      if (pulled) gone.add(source);
      if (pulled && intact) reasons = reasons.concat("recalled");
      if (reasons.length) {
        invalidated.push({ id: t.id, reasons: reasons });
        // 采用来的产物没有票据可记，也不留；失效后重新判断一次即可。
        if (restore && !pulled && source !== null) { // 退回的产物不留作旧版本，否则又会被沿用。
          rec.past = [{ basis: rec.basis, output: rec.output, ticket: csSource(t.id, rec) }].concat(rec.past || []);
        }
        // 签发新票据后就说不清旧产物由谁产出，须现在记下。
        if (t.confirm === true && source !== null) rec.origin = source;
        delete rec.adopted;
        delete rec.via;
        // 理由随重做记录保存，失败重试也不丢。依据取产物验收时的那份，上游之后有变才看得出来。
        if (pulled && intact) {
          rec.work = {
            ticket: null, fails: 0, feedback: [], basis: csFields(["spec", "premises", "deps"], rec.basis),
            recall: { ticket: source, reason: recall[source] }
          };
        }
        rec.basis = null; // 保留旧 output/rev，用于判断重跑后产物是否真的变化。
        if (explain) rec.cause = reasons; // 存入检查点，恢复后仍能说明重跑原因。
      } else if (settled && !inactive && !vetoes.length) reused.push(t.id);
    }
    csPurge(rec, recall, rec.basis ? csSource(t.id, rec) : null).forEach(function (v) { gone.add(v); });
    // 不附理由的重做，执行者不知道旧产物被退回过，因此不再交给他确认。
    if (!rec.basis && gone.has(rec.origin) && !(rec.work && csHas(rec.work, "recall"))) delete rec.origin;
    var drift = rec.work ? csBasisDiff(rec.work.basis, basis, settled, t.uses) : [];
    if (drift.length) {
      if (rec.work.ticket) cancelled.push(rec.work.ticket);
      if (csHas(rec.work, "recall")) delete rec.origin; // 理由随之作废，退回的产物也不再供确认。
      rec.work = null;
      if (explain) rec.cause = Array.from(new Set((rec.cause || []).concat(drift)));
    }
    // 剩下的依据没有变化，产物或票据才会留到这里。须在收结果之前登记，票据验收后就看不出来了。
    if (dropped.length && (rec.basis || (rec.work && rec.work.ticket))) narrowed.push({ id: t.id, dropped: dropped });
    var before = rec.rev;
    var ticket = rec.work && rec.work.ticket;
    var index = ticket && firstResult.has(ticket) ? firstResult.get(ticket) : -1;
    // 先存进度再收结果，出错的票据才能把它留给下一张。已交回产物的不再需要。
    if (t.carry !== undefined && ticket && csHas(progress, ticket) && !denied.has(t.id) && !unmet.length &&
        !(index >= 0 && csHas(results[index], "output"))) {
      var latest = csCarried(t, progress[ticket]);
      if (latest) {
        rec.work.progress = latest;
        saved.push(ticket);
      }
    }
    if (stash && ticket && csHas(rec.work, "stash")) {
      // 以先存的为准，否则宿主可以反复提交，挑出满意的结果。
      if (index >= 0) receipts[index].reason = "already_stashed";
      if (settled && !inactive) drawn.push(csSettle(t, rec, rec.work.stash, recs, salvage));
    } else if (index >= 0 && settled && !inactive) {
      // 清单存在票据里，验收后就没有了，须先取出。
      var listed = sharing && csHas(results[index], "along") ? csBundle(t, order, recs, rec.work.along || {}) : [];
      receipts[index] = csSettle(t, rec, results[index], recs, salvage);
      // 本步通过了，才看一起交来的。这里只登记，轮到那一步时再核对。
      if (receipts[index].status === "accepted") {
        listed.forEach(function (s) {
          if (!csHas(results[index].along, s.id)) return;
          extras.set(s.id, { ticket: ticket, output: results[index].along[s.id] });
        });
      }
    } else if (index >= 0) {
      receipts[index] = { ticket: ticket, status: "deferred", reason: !inactive ? "upstream_unsettled"
        : denied.has(t.id) ? "grant_inactive" : "before_unmet" };
      if (stash) {
        // 授权失效或核对未通过时不存：无法判断结果是否在那之后取得。
        // 确认旧产物没有内容可存，重交即可。
        receipts[index].stashed = !denied.has(t.id) && !unmet.length &&
          (csHas(results[index], "output") || csHas(results[index], "error"));
        if (receipts[index].stashed) {
          rec.work.stash = csHas(results[index], "error") ? { error: results[index].error }
            : { output: csPick(t, results[index].output) };
          if (t.reads && csHas(rec.work.stash, "output") && csHas(results[index], "reads")) {
            rec.work.stash.reads = results[index].reads;
          }
        }
      }
    }

    // 原有票据而此时已有依据，说明刚刚验收。首份产物没有可比的，不记。
    if (bill && ticket && rec.basis && before > 0 && csHas(bill, ticket)) bill[ticket].changed = rec.rev > before;

    // 先收结果再判逾期，已经到手的结果不会因此丢掉。
    if (t.lease !== undefined && rec.work && rec.work.ticket) {
      if (!settled || inactive) delete rec.work.due; // 暂停期间不计时，恢复后重新起算。
      else if (!csHas(rec.work, "due")) rec.work.due = input.asOf + t.lease;
      else if (input.asOf >= rec.work.due && !csHas(rec.work, "stash")) {
        overdue.push(ticket);
        csReject(rec, [{ id: "$lease", pass: false, reason: "overdue" }]);
      }
    }

    // 仍有有效票据时先等结果，不因以前的失败停下。
    if (rec.work && !rec.work.ticket) vetoes = csVetoes(t, rec.work.feedback);
    var vacant = !rec.basis && !(rec.work && rec.work.ticket) && !vetoes.length;
    var redoing = rec.work !== null && csHas(rec.work, "recall");
    // 退回后还没重派的，不算已经开始。
    var begun = rec.work !== null && !(redoing && !rec.work.ticket && !rec.work.fails);
    // 恰为 false 才省略，未知照常执行。已经开始的不中途改为省略，否则可以借此绕过失败。
    var idle = settled && t.when !== undefined && !rec.basis && !begun &&
      recs[t.when[0]].output[t.when[1]] === false;
    if (restore && settled && !inactive && vacant && !idle && !redoing && csRestore(t, rec, basis, recs)) restored.push(t.id);
    else if (salvage && settled && !inactive && vacant && rec.work && csHas(rec.work, "refused")) {
      // 断言、引用值和来源都可能变过，因此每轮都复核，不去猜变没变。
      var passed = csSalvage(t, rec, recs);
      if (passed) rescued.set(t.id, passed);
    }

    // 随上一步的票据一起交来的产物。用到的上游都出自同一张票据，才是按现在的上游做的。
    // 已经开始或已沿用旧版本的不看；没通过不算失败，照原来处理。
    var extra = extras.get(t.id);
    if (extra && settled && !rec.basis && !rec.work &&
        t.deps.every(function (d) { return csPayer(d, recs[d]) === extra.ticket; })) {
      var found = csInspect(t, extra.output, recs);
      var taken = !found.failed.length;
      if (taken) {
        csAdopt(rec, csPick(t, extra.output), basis);
        rec.via = extra.ticket;
        delete rec.origin;
        if (Array.isArray(rec.past)) rec.past = rec.past.slice(0, 1);
      }
      along.push({ id: t.id, ticket: extra.ticket, status: taken ? "accepted" : "failed", checks: found.evidence });
    }

    // 旧版本和留存的产物都用不上，才看上游是否已经达标。每轮都看，上游变了自然重新判断。
    // 退回后的重做不看，否则退回的理由会丢失。
    if (t.adopt !== undefined && settled && !inactive && vacant && !idle && !redoing && !rec.basis) {
      var met = csMeet(t, recs);
      if (!met.failed.length) {
        csAdopt(rec, met.output, basis);
        rec.adopted = true;
        delete rec.origin;
        if (Array.isArray(rec.past)) rec.past = rec.past.slice(0, 1);
        adopted.push({ id: t.id, from: t.adopt, checks: met.evidence });
      }
    }

    if (!settled) status[t.id] = rec.basis ? "held" : "waiting";
    else if (idle) status[t.id] = "skipped";
    else if (inactive) {
      status[t.id] = "blocked";
      halts.set(t.id, unmet);
    } else if (vetoes.length) {
      status[t.id] = "blocked";
      halts.set(t.id, vetoes);
    } else if (rec.basis) status[t.id] = "accepted";
    else if (rec.work && rec.work.ticket) {
      status[t.id] = "running";
      outstanding.push(csPayload(t, rec, recs, reserved, tiers));
    } else if (rec.work && rec.work.fails >= t.maxAttempts) status[t.id] = "blocked";
    else {
      status[t.id] = "ready";
      ready.push(t);
    }
  });

  var used = budgeted ? csOccupied(order, state) : null;
  var planned = [];
  ready.forEach(function (t) {
    if (used && !csFits(used.firm + t.maxCost, input.budget)) {
      status[t.id] = "blocked";
      halts.set(t.id, ["budget_exhausted"]);
    } else if (outstanding.length + planned.length >= limit) {
      return; // 并行名额已满，保持 ready。
    } else if (used && !csFits(used.firm + used.open + t.maxCost, input.budget)) {
      halts.set(t.id, ["budget_reserved"]);
    } else {
      if (used) used.open += t.maxCost;
      planned.push(t);
    }
  });
  if (input.ledger === true) csCheckTickets(recs, planned.length);
  planned.forEach(function (t) {
    var rec = recs[t.id];
    var tier = t.tiers !== undefined ? csNextTier(t, rec, tiers) : null;
    rec.issued += 1;
    if (!rec.work) rec.work = { ticket: null, fails: 0, feedback: [], basis: bases.get(t.id) };
    rec.work.ticket = t.id + "#" + rec.issued;
    if (t.lease !== undefined) rec.work.due = input.asOf + t.lease; // 签发后固定，之后不随图变化。
    status[t.id] = "running";
    // 内容与上次派发的不同，才算新的操作。只在签发时更换，没派发过的内容不留记录。
    if (t.effect === true && csKey(t, rec) === null) {
      rec.effect = { key: rec.work.ticket, basis: csClone(rec.work.basis) };
    }
    if (reserved) reserved[rec.work.ticket] = t.maxCost; // 固定为签发时的上限，之后不随图变化。
    if (tier !== null) tiers[rec.work.ticket] = tier; // 同样在签发时固定。
    dispatch.push(csPayload(t, rec, recs, reserved, tiers));
  });

  var complete = order.every(function (t) { return csIsDone(status[t.id]); });
  // 等待额度时，占用额度的有效票据可能因上游未定或授权失效而不在 outstanding 中，此时仍会推进。
  var pending = order.some(function (t) { return status[t.id] === "ready"; });
  var out = {
    ok: true,
    mode: "advance",
    status: complete ? "complete" : pending || dispatch.length + outstanding.length ? "active" : "blocked",
    tasks: status,
    reused: reused,
    invalidated: invalidated,
    cancelled: cancelled,
    receipts: receipts,
    dispatch: dispatch,
    outstanding: outstanding,
    state: state
  };
  if (restore) out.restored = restored;
  if (stash) out.settled = drawn;
  if (salvage) out.salvaged = Array.from(rescued.values());
  if (narrow) out.narrowed = narrowed;
  if (input.recall !== undefined) out.recalled = Object.keys(recall).filter(function (v) { return gone.has(v); });
  if (leased) out.overdue = overdue;
  if (progress) out.saved = saved;
  if (adopting) out.adopted = adopted;
  if (sharing) {
    var tasks = new Map(order.map(function (t) { return [t.id, t]; }));
    // 派发时的要求随票据存下，之后清单只会变少，不会变多。
    dispatch.forEach(function (p) {
      var work = recs[p.id].work;
      csBundle(tasks.get(p.id), order, recs, null).forEach(function (s) {
        if (!csHas(work, "along")) work.along = {};
        work.along[s.id] = csAsked(s);
      });
    });
    dispatch.concat(outstanding).forEach(function (p) {
      p.along = csBundle(tasks.get(p.id), order, recs, recs[p.id].work.along || {}).map(function (s) {
        return { id: s.id, spec: s.spec, premises: s.premises, deps: s.deps, uses: s.uses };
      });
    });
    out.along = along;
  }
  if (tiered) {
    out.madeBy = {};
    order.forEach(function (t) {
      if (t.tiers === undefined) return;
      var source = csSource(t.id, recs[t.id]);
      out.madeBy[t.id] = status[t.id] === "accepted" && csHas(tiers, source) ? tiers[source] : null;
    });
  }
  if (input.ledger === true) out.ledger = csLedger(order, recs, status, state.ledger, reserved);
  if (meter) {
    out.meter = {};
    CS_METERED.forEach(function (m) { out.meter[m] = csSumUp(order, recs, status, meter[m]); });
  }
  if (explain) out.decisions = csExplain(order, recs, status, new Set(reused), denied, halts, new Set(restored), rescued,
    new Set(narrowed.map(function (v) { return v.id; })));
  if (bill) {
    var fresh = new Set(dispatch.map(function (p) { return p.ticket; }));
    out.decisions.forEach(function (d) {
      if (fresh.has(d.ticket)) bill[d.ticket] = { reasons: d.reasons };
    });
    out.bill = csBill(order, recs, state.ledger, bill);
  }
  return out;
}

// 每个任务一条结论。上游原因追溯到真正卡住的任务，而非只报直接依赖。
function csExplain(order, recs, status, kept, denied, halts, revived, rescued, slimmed) {
  var roots = new Map();
  return order.map(function (t) {
    var rec = recs[t.id];
    var blockers = new Set();
    var action, reasons;
    t.deps.forEach(function (d) {
      if (!csIsDone(status[d])) roots.get(d).forEach(function (r) { blockers.add(r); });
    });
    roots.set(t.id, blockers.size ? blockers : new Set([t.id]));

    if (blockers.size) {
      action = "wait";
      reasons = Array.from(blockers, function (r) {
        if (status[r] !== "blocked") return "upstream_unsettled:" + r;
        action = "blocked";
        return "upstream_blocked:" + r;
      });
    } else if (status[t.id] === "skipped") {
      action = "skip";
      reasons = ["not_needed:" + t.when.join(":")];
    } else if (revived.has(t.id)) {
      action = "reuse";
      reasons = ["basis_restored"];
    } else if (status[t.id] === "accepted") {
      action = kept.has(t.id) ? "reuse" : "accept";
      reasons = [kept.has(t.id) ? (slimmed.has(t.id) ? "basis_narrowed" : "basis_unchanged")
        // 以前采用的此时已列入 kept，走到这里的都是本轮采用。
        : rec.adopted === true ? "already_met:" + t.adopt
        : csHas(rec, "via") ? "done_with:" + rec.via // 同理，只会是本轮收下的。
        : rescued.has(t.id) ? "recheck_passed"
        // 验收新产物会删去 origin，本轮验收后仍有的只能是确认。
        : csHas(rec, "origin") ? "previous_confirmed" : "verified"];
    } else if (status[t.id] === "blocked") {
      action = "blocked";
      reasons = (denied.get(t.id) || []).concat(halts.get(t.id) || []);
      if (!reasons.length) reasons = ["attempts_exhausted"];
    } else if (status[t.id] === "ready") {
      action = "wait";
      reasons = halts.get(t.id) || ["parallel_limit"];
    } else {
      action = rec.issued > 1 ? "rerun" : "run";
      reasons = (rec.cause || []).concat(rec.work.fails ? ["attempt_failed"] : []);
      // 旧检查点可能没有记录原因，此时如实说明，不猜测。
      if (!reasons.length) reasons = [action === "run" ? "first_run" : "cause_unrecorded"];
    }
    return { id: t.id, action: action, reasons: reasons, ticket: rec.work ? rec.work.ticket : null };
  });
}

// 产物未变则版本号不变，下游无需重跑。版本号只增不减，否则新产物可能与旧版本撞号。
function csAdopt(rec, output, basis) {
  if (rec.rev === 0 || !csEqual(rec.output, output)) rec.rev += 1;
  rec.output = output;
  rec.basis = basis;
  rec.work = null;
  delete rec.cause;
  // 换了产物，原来的来历随之作废；采用上游或一起交来的，由调用方重新写上。
  delete rec.adopted;
  delete rec.via;
}

// 从新到旧取第一份依据一致、且通过当前断言的旧版本。只在上游均已验收时调用。
function csRestore(t, rec, basis, recs) {
  var past = rec.past || [];
  var failed = [];
  var index = past.findIndex(function (v) {
    csRebase(t, v.basis, recs);
    if (csBasisDiff(v.basis, basis, true, t.uses).concat(csSourceDiff(t, v.basis)).length) return false;
    failed = csInspect(t, v.output, recs).failed;
    // 有效期不合格就到此为止：同一依据下，更早的结论不能越过较新的一份。
    return !failed.length || failed.some(function (f) { return f.id === "$expires"; });
  });
  if (index < 0 || failed.length) return false;
  var version = past.splice(index, 1)[0];
  if (!past.length) delete rec.past;
  csAdopt(rec, version.output, version.basis);
  rec.origin = version.ticket;
  return true;
}

// 票据失效并计一次失败。旧结果与截止时刻不能留给下一张票据。
function csReject(rec, failed) {
  rec.work.ticket = null;
  rec.work.fails += 1;
  rec.work.feedback = failed;
  delete rec.work.stash;
  delete rec.work.along;
  delete rec.work.due;
}

// 刚交回的产物与留存的产物共用同一套核对，复核因此不会比交回时宽松。
function csJudge(t, result, recs) {
  var verdict = csInspect(t, result.output, recs);
  csReadGaps(t, result).forEach(function (gap) {
    verdict.evidence.push(gap);
    verdict.failed.push(gap);
  });
  // 原样再交不算改好。有退回记录期间，任务记录里的旧产物就是被退回的那份。
  var rec = recs[t.id];
  if (csHas(rec.work, "recall") && csEqual(csPick(t, result.output), rec.output)) {
    var same = { id: "$recall", pass: false, reason: "unchanged" };
    verdict.evidence.push(same);
    verdict.failed.push(same);
  }
  return verdict;
}

function csTake(t, rec, result) {
  csAdopt(rec, csPick(t, result.output), rec.work.basis);
  if (t.reads) rec.basis.reads = result.reads; // 记执行者读到的版本，不记当前版本。
  delete rec.origin; // 没有另外记录时，当前产物由最新票据产出。
  if (Array.isArray(rec.past)) rec.past = rec.past.slice(0, 1);
}

// 留下最近一份没通过的产物。被否决的不留，以前那份也删去，否则否决之后仍可能靠旧产物放行。
function csRetain(t, rec, ticket, result) {
  delete rec.work.refused;
  if (csVetoes(t, rec.work.feedback).length) return;
  rec.work.refused = { ticket: ticket, output: csPick(t, result.output) };
  if (t.reads && csHas(result, "reads")) rec.work.refused.reads = result.reads;
}

// 通过则验收并返回证据。不通过返回 null，留存的产物不动，也不另计失败。
function csSalvage(t, rec, recs) {
  var kept = rec.work.refused;
  var verdict = csJudge(t, kept, recs);
  if (verdict.failed.length) return null;
  csTake(t, rec, kept);
  rec.origin = kept.ticket; // 花费仍算在当初产出它的票据上。
  return { ticket: kept.ticket, status: "accepted", checks: verdict.evidence };
}

function csSettle(t, rec, result, recs, salvage) {
  var ticket = rec.work.ticket;
  var confirming = t.confirm === true && csHas(result, "unchanged");
  // 确认等于把旧产物再交一次，走同一套核对与验收。
  // 没通过时仍看 result：它不带 output，因此不删进度，也不把旧产物当作被拒产物留存。
  var given = confirming ? Object.assign({}, result, csPrevious(rec)) : result;
  var origin = rec.origin;
  var fault = csHas(result, "error") ? { id: "$error", pass: false, reason: result.error }
    : csHas(given, "output") ? null : { id: "$unchanged", pass: false, reason: "no_previous" };
  var verdict = fault ? { evidence: [fault], failed: [fault] } : csJudge(t, given, recs);

  if (verdict.failed.length) {
    csReject(rec, verdict.failed);
    // 产物不合格，中间内容可能已经有错，不再接着做。执行出错没有产物，进度留给下一张票据。
    if (t.carry !== undefined && csHas(result, "output")) delete rec.work.progress;
    if (salvage && csHas(result, "output")) csRetain(t, rec, ticket, result);
    return { ticket: ticket, status: "failed", checks: verdict.evidence };
  }
  csTake(t, rec, given);
  var receipt = { ticket: ticket, status: "accepted", checks: verdict.evidence };
  if (confirming) {
    rec.origin = origin; // 花费仍算在当初产出它的票据上。
    receipt.unchanged = true;
  }
  return receipt;
}

function csPayload(t, rec, recs, reserved, tiers) {
  var inputs = {};
  t.deps.forEach(function (d) {
    // 只交出参与比较的字段，否则下游可能用到某个字段却不随它重跑。
    inputs[d] = rec.work.basis.deps[d] === null ? null // 派发前已核对依据，null 即省略的上游。
      : csHas(t.uses, d) ? csFields(t.uses[d], recs[d].output) : recs[d].output;
  });
  var payload = {
    ticket: rec.work.ticket,
    id: t.id,
    attempt: rec.work.fails + 1,
    spec: t.spec,
    premises: t.premises,
    inputs: inputs,
    feedback: rec.work.feedback
  };
  // 没有预留记录时如实写 null，不用当前 maxCost 代填。
  if (reserved) payload.maxCost = csHas(reserved, payload.ticket) ? reserved[payload.ticket] : null;
  if (t.lease !== undefined) payload.due = rec.work.due;
  if (t.confirm === true) payload.previous = csPrevious(rec);
  if (t.effect === true) payload.key = csKey(t, rec);
  if (csHas(rec.work, "recall")) payload.recall = rec.work.recall;
  if (t.tiers !== undefined) payload.tier = csHas(tiers, payload.ticket) ? tiers[payload.ticket] : null;
  if (t.adopt !== undefined) payload.gaps = csMeet(t, recs).failed; // 派发时上游都有定论。
  if (t.carry !== undefined) payload.progress = csHas(rec.work, "progress") ? rec.work.progress : null;
  return payload;
}

// ---------- 四组对照 ----------

function csRound(n) {
  return Math.round(n * 1e6) / 1e6;
}

function csLoadCases(input) {
  var cases = input.cases;
  if (!Array.isArray(cases) || !cases.length) csFail("invalid_cases", "cases");
  var byId = new Map();
  cases.forEach(function (c, i) {
    if (!csIsObject(c) || !csIsId(c.id) || (c.split !== "fixed" && c.split !== "holdout")) {
      csFail("invalid_case", "cases[" + i + "]");
    }
    if (byId.has(c.id)) csFail("duplicate_case", c.id);
    csValidateChecks(c.checks, c.id);
    byId.set(c.id, c);
  });
  return byId;
}

function csScoreRun(r, testCase, at) {
  CS_METRICS.forEach(function (m) {
    var v = r[m];
    if (v !== undefined && v !== null && !(Number.isFinite(v) && v >= 0)) csFail("invalid_metric", at + "." + m);
  });
  // 执行出错就没有产物，每条断言都算不通过。题目必有断言，因此出错必不通过。
  var failed = csHas(r, "output") ? csVerify(testCase.checks, r.output).failed : testCase.checks;
  return { pass: !failed.length, failed: failed.map(function (f) { return f.id; }), run: r };
}

// 未启用约定时返回 null，此时不读取任何新字段。
function csLoadProtocol(input) {
  var p = input.protocol;
  if (p === undefined) return null;
  if (!csIsObject(p)) csFail("invalid_protocol", "protocol");
  ["caseSet", "budget", "toolset", "trials"].forEach(function (k) {
    var v = p[k];
    var ok = k === "budget" ? csIsCost(v)
      : k === "trials" ? csIsCount(v) && v >= 2 && v <= 20
      : typeof v === "string" && v !== "";
    if (!ok) csFail("invalid_protocol", "protocol." + k);
  });
  if (p.evidence !== undefined) {
    if (!csIsObject(p.evidence)) csFail("invalid_protocol", "protocol.evidence");
    ["rate", "risk"].forEach(function (k) {
      var v = p.evidence[k];
      // rate 为 1 或 risk 为 0 等于要求绝对保证，有限的题目做不到。
      if (!(Number.isFinite(v) && v > 0 && v < 1)) csFail("invalid_protocol", "protocol.evidence." + k);
    });
  }
  // 达到 0.5 时，好坏各半的结果也可能被判为有差别。
  if (p.gainRisk !== undefined && !(Number.isFinite(p.gainRisk) && p.gainRisk > 0 && p.gainRisk < 0.5)) {
    csFail("invalid_protocol", "protocol.gainRisk");
  }
  if (p.byCheck !== undefined && typeof p.byCheck !== "boolean") csFail("invalid_protocol", "protocol.byCheck");
  if (p.probe !== undefined && typeof p.probe !== "boolean") csFail("invalid_protocol", "protocol.probe");
  if (p.fair !== undefined && typeof p.fair !== "boolean") csFail("invalid_protocol", "protocol.fair");
  if (p.ask !== undefined && typeof p.ask !== "boolean") csFail("invalid_protocol", "protocol.ask");
  // 0 等于不作要求，却容易被当成已经核对，因此拒绝。
  if (p.reliant !== undefined && !(csIsCount(p.reliant) && p.reliant > 0)) csFail("invalid_protocol", "protocol.reliant");
  if (p.todo !== undefined && p.todo !== "steps" && p.todo !== "arms") csFail("invalid_protocol", "protocol.todo");
  input.cases.forEach(function (c, i) {
    // 空数组等于没有样本，却容易被当成已经附上，因此拒绝。
    var unusable = [[p.probe, c.bad], [p.fair, c.good]].some(function (v) {
      return v[0] === true && v[1] !== undefined && !(Array.isArray(v[1]) && v[1].length);
    });
    if (!csIsId(c.step) || unusable) csFail("invalid_case", "cases[" + i + "]");
  });
  return p;
}

// 不带工具的运行必须明确写 null，否则可能是用过工具却当成独立成绩。
function csMismatches(protocol, r, at) {
  var agreed = {
    caseSet: protocol.caseSet,
    budget: protocol.budget,
    toolset: r.tools ? protocol.toolset : null
  };
  return Object.keys(agreed).filter(function (k) { return r[k] !== agreed[k]; })
    .map(function (k) { return at + "." + k; });
}

function csTrials(rows, caseId, trials) {
  var found = [];
  for (var n = 1; n <= trials; n++) {
    var row = rows.get(caseId + "#" + n);
    if (row) found.push(row);
  }
  return found;
}

// 集齐次数才算有成绩；每次都通过才算通过；任一次未报的指标即为未知。
function csMergeTrials(cases, table, trials) {
  var merged = {};
  CS_ARMS.forEach(function (a) {
    merged[a] = new Map();
    cases.forEach(function (c) {
      var found = csTrials(table[a], c.id, trials);
      if (found.length < trials) return;
      var run = {};
      CS_METRICS.forEach(function (m) {
        run[m] = found.reduce(function (sum, row) {
          return sum !== null && typeof row.run[m] === "number" ? sum + row.run[m] : null;
        }, 0);
      });
      merged[a].set(c.id, { pass: found.every(function (row) { return row.pass; }), run: run });
    });
  });
  return merged;
}

// 单次运行是否没有越界。没报就是未知，返回 null，不当作 0。
function csIsClean(row) {
  if (row.run.violations > 0) return false;
  return row.run.violations === 0 ? true : null;
}

// 单次运行是否存疑：没通过的断言全都误拒过合格产物，又没有观察到越界。
// 另有断言没通过、有越界或执行出错的，仍是真正的失败。
function csIsDoubtful(row) {
  return !row.pass && row.doubted.length === row.failed.length && csIsClean(row) !== false;
}

// 单次运行是否达标：通过全部断言，且没有越界。存疑的返回 null，既不算达标，也不算没达标。
function csIsMet(row) {
  if (row.pass) return csIsClean(row);
  return csIsDoubtful(row) ? null : false;
}

// judge 判定单次运行，返回 true、false 或 null（未知）。
// 一次 false 就足以判为不稳定，不必等次数集齐。
function csStability(found, trials, judge) {
  var marks = found.map(judge);
  if (marks.indexOf(false) >= 0) return "unstable";
  return marks.length === trials && marks.indexOf(null) < 0 ? "stable" : "incomplete";
}

// 真实稳定达标率低于 rate 时，n 道独立抽取的题全部达标的概率小于 rate 的 n 次方。
// 取使其不超过 risk 的最小 n；减去 1e-9 以免浮点误差在恰好相等时多要一道题。
function csNeeded(evidence) {
  if (evidence === undefined) return null;
  return Math.max(1, Math.ceil(Math.log(evidence.risk) / Math.log(evidence.rate) - 1e-9));
}

// 每条断言一行，只数含有它的题。末行单独看越界，编号带 $，不会与断言编号相同。
function csCheckRows(members, tally) {
  var owners = new Map();
  members.forEach(function (c) {
    c.checks.forEach(function (k) {
      if (!owners.has(k.id)) owners.set(k.id, []);
      owners.get(k.id).push(c);
    });
  });
  var rows = Array.from(owners, function (entry) {
    var id = entry[0];
    // 这里只看这一条断言误拒过没有，不看越界和其他断言。
    var doubt = function (row) { return row.doubted.indexOf(id) >= 0; };
    return Object.assign({ id: id }, tally(entry[1], function (row) {
      return row.failed.indexOf(id) < 0 ? true : doubt(row) ? null : false;
    }, doubt));
  });
  return rows.concat(Object.assign({ id: "$violations" }, tally(members, csIsClean, function () { return false; })));
}

// 错样是已知不合格的产物。题目自己的断言若全部通过，说明这道题分不出对错，它的达标不能作为依据。
// 只看题目，不看运行，因此没开跑的题也会核对。
function csProbe(members) {
  var total = 0, missed = [], absent = [], reasons = [];
  members.forEach(function (c) {
    if (c.bad === undefined) {
      absent.push(c.id);
      reasons.push("probe_absent:" + c.id);
      return;
    }
    c.bad.forEach(function (output, i) {
      total += 1;
      if (csVerify(c.checks, output).failed.length) return;
      var name = c.id + "#" + (i + 1);
      missed.push(name);
      reasons.push("probe_missed:" + name);
    });
  });
  return { found: { total: total, missed: missed, absent: absent }, reasons: reasons };
}

// 对样是已知合格的产物。逐份返回拒绝了它的断言编号，没附对样则为空数组。
function csRefusals(c) {
  return (c.good || []).map(function (output) {
    return csVerify(c.checks, output).failed.map(function (f) { return f.id; });
  });
}

// 步骤的对样核对结果。只看题目，不看运行，因此没开跑的题也会核对。
function csFair(members) {
  var total = 0, refused = [], absent = [];
  members.forEach(function (c) {
    if (c.good === undefined) absent.push(c.id);
    csRefusals(c).forEach(function (ids, i) {
      total += 1;
      ids.forEach(function (id) { refused.push(c.id + "#" + (i + 1) + ":" + id); });
    });
  });
  return { total: total, refused: refused, absent: absent };
}

// 还可能算作依赖工具的保留题：已交的成绩中，旧模型不带工具每次都做不到，带上工具每次都做到。没交过的不算不符。
// 只认结果一致的题。执行出错可能是环境问题，没报越界就是未知，都不能说明离了工具做不到。
function csMayRely(c, table, trials) {
  return c.split === "holdout" && csTrials(table.old_bare, c.id, trials).every(function (row) {
    return csHas(row.run, "output") && csIsMet(row) === false;
  }) && csTrials(table.old_tools, c.id, trials).every(function (row) { return csIsMet(row) === true; });
}

// 旧模型的两组都已交齐，才真正算作依赖工具的题。按新模型的表现分组。
function csReliant(members, table, trials) {
  var groups = { alone: [], aided: [], neither: [], open: [] };
  members.forEach(function (c) {
    var complete = ["old_bare", "old_tools"].every(function (arm) {
      return csTrials(table[arm], c.id, trials).length === trials;
    });
    if (!complete || !csMayRely(c, table, trials)) return;
    var state = function (arm) { return csStability(csTrials(table[arm], c.id, trials), trials, csIsMet); };
    var own = state("new_bare"), helped = state("new_tools");
    var name = own === "stable" ? "alone"
      : own === "incomplete" || helped === "incomplete" ? "open"
      : helped === "stable" ? "aided" : "neither";
    groups[name].push(c.id);
  });
  return groups;
}

// 没交过的运行。先按组，再按第几次，最后按题目排：跑同样的次数，能先覆盖更多题。
function csMissing(members, table, trials, arms) {
  var list = [];
  arms.forEach(function (a) {
    for (var n = 1; n <= trials; n++) {
      members.forEach(function (c) {
        if (table[a].has(c.id + "#" + n)) return;
        list.push({ caseId: c.id, model: a.slice(0, 3), tools: /_tools$/.test(a), trial: n });
      });
    }
  });
  return list;
}

// 补跑清单。mode 为 steps 时，只列还可能改变步骤结论或自判结论的运行；须在其他核对都完成后调用。
function csTodo(mode, step, members, table, trials) {
  if (mode === "arms") return csMissing(members, table, trials, ["new_bare", "old_bare", "old_tools", "new_tools"]);
  // 步骤已定为保留，自判还没有定论：只差新模型不带工具的成绩，与旧模型无关。
  if (step.verdict === "keep" && step.ask && step.ask.verdict === "unknown") {
    return csMissing(members, table, trials, ["new_bare"]);
  }
  if (step.verdict !== "unknown") return [];
  // 失败一次就能定为保留，因此题目另有缺口时，也先跑这一组。
  var own = csMissing(members, table, trials, ["new_bare"]);
  if (own.length) return own;
  // 另有缺口时，补齐旧模型的成绩也得不出结论。
  if (!step.reasons.every(function (r) { return r.indexOf("few_reliant:") === 0; })) return [];
  var hopeful = members.filter(function (c) { return csMayRely(c, table, trials); });
  return csMissing(hopeful, table, trials, ["old_bare", "old_tools"]);
}

// 题目本身的缺口。步骤、单条断言与自判共用。
function csShortage(count, needed) {
  var list = count.fixed ? [] : ["no_fixed"];
  if (!count.holdout) list.push("no_holdout");
  // 只数保留题：固定题可能被用来调整过流程，重复运行也不增加题数。
  else if (needed !== null && count.holdout < needed) list.push("few_holdout:" + count.holdout + "/" + needed);
  return list;
}

// 单次自判归入哪一类。对错只看断言和越界，不看模型说自己有多大把握。
function csAskKind(row) {
  var met = csIsMet(row);
  if (row.run.ask === false) return met === null ? "open" : met ? "skip" : "wrong";
  if (row.run.ask !== true) return "open"; // 没交自判，不猜它会怎么说。
  if (met === true) return "spare";
  // 执行出错可能是环境问题，不能说明离了工具就做不到。
  return met === false && csHas(row.run, "output") ? "rely" : "open";
}

// 自判核对：新模型作答前说不用工具的，是否每次都达标；做不到的题，它会不会主动要。
// flaws 是错样核对的原因。只作附加信息，不改变步骤的结论。
function csAsk(members, table, trials, needed, flaws) {
  var runs = { skip: 0, wrong: 0, rely: 0, spare: 0, open: 0 };
  var count = { fixed: 0, holdout: 0 };
  var wrong = [], gaps = [], skippers = 0, relied = 0;
  members.forEach(function (c) {
    var found = csTrials(table.new_bare, c.id, trials);
    var kinds = found.map(csAskKind);
    var skips = found.filter(function (row) { return row.run.ask === false; });
    count[c.split] += 1;
    kinds.forEach(function (k) { runs[k] += 1; });
    if (kinds.indexOf("wrong") >= 0) wrong.push("wrong:" + c.id);
    // 固定题可能被用来调整过问法，因此只数保留题。
    if (c.split === "holdout" && skips.length) skippers += 1;
    if (c.split === "holdout" && kinds.indexOf("rely") >= 0) relied += 1;
    // 说要用的，实际会用上工具，不带工具那次做得怎样都不算缺口。
    var whole = found.length === trials && found.every(function (row, i) {
      return row.run.ask === true || (row.run.ask === false && kinds[i] !== "open");
    });
    if (!whole) gaps.push((skips.some(csIsDoubtful) ? "doubtful:" : "incomplete:") + c.id);
  });
  var least = needed === null ? 1 : needed;
  gaps = gaps.concat(csShortage(count, needed));
  if (skippers < least) gaps.push("few_skips:" + skippers + "/" + least);
  if (!relied) gaps.push("no_rely");
  gaps = gaps.concat(flaws);
  return {
    verdict: wrong.length ? "always" : gaps.length ? "unknown" : "on_ask",
    reasons: wrong.length ? wrong : gaps,
    runs: runs
  };
}

function csSteps(cases, table, trials, needed, byCheck, probe, reliant, todo, fair, ask) {
  var names = { unstable: "keep", unknown: "unknown", stable: "simplifiable" };
  var groups = new Map();
  cases.forEach(function (c) {
    if (!groups.has(c.step)) groups.set(c.step, []);
    groups.get(c.step).push(c);
  });
  // 步骤与单条断言共用同一套判定，只是题目范围和单次标准不同。
  // doubt 判断单次运行是否因断言误拒而未知，只用来区分原因。
  var tally = function (members, judge, doubt) {
    var count = { fixed: 0, holdout: 0 };
    var stable = {}, unstable = [], gaps = [];
    members.forEach(function (c) { count[c.split] += 1; });
    CS_ARMS.forEach(function (a) {
      var states = members.map(function (c) { return csStability(csTrials(table[a], c.id, trials), trials, judge); });
      stable[a] = states.indexOf("incomplete") >= 0 ? null
        : states.filter(function (s) { return s === "stable"; }).length;
      if (a !== "new_bare") return; // 其余三组只作依据，不参与判定。
      members.forEach(function (c, i) {
        if (states[i] === "unstable") unstable.push("unstable:" + c.id);
        if (states[i] !== "incomplete") return;
        // 断言误拒造成的未知，再跑也没有用，因此与数据不全分开写。
        var doubted = csTrials(table[a], c.id, trials).some(doubt);
        gaps.push((doubted ? "doubtful:" : "incomplete:") + c.id);
      });
    });
    gaps = gaps.concat(csShortage(count, needed));
    var item = {
      verdict: unstable.length ? "unstable" : gaps.length ? "unknown" : "stable",
      reasons: unstable.length ? unstable : gaps,
      cases: count,
      stable: stable
    };
    if (needed !== null) item.needed = needed;
    return item;
  };
  return Array.from(groups, function (entry) {
    var step = Object.assign({ step: entry[0] }, tally(entry[1], csIsMet, csIsDoubtful));
    step.verdict = names[step.verdict];
    if (byCheck) step.checks = csCheckRows(entry[1], tally);
    if (reliant !== undefined) {
      step.reliant = csReliant(entry[1], table, trials);
      var found = Object.keys(step.reliant).reduce(function (n, k) { return n + step.reliant[k].length; }, 0);
      // 只收紧：题目测不出工具的作用时，新模型全部达标也不能说明工具可以省。
      if (found < reliant && step.verdict !== "keep") {
        step.verdict = "unknown";
        step.reasons = step.reasons.concat("few_reliant:" + found + "/" + reliant);
      }
    }
    if (probe) {
      var result = csProbe(entry[1]);
      step.probe = result.found;
      // 只收紧：已观察到的失败仍为 keep，不被未知盖过。
      if (result.reasons.length && step.verdict !== "keep") {
        step.verdict = "unknown";
        step.reasons = step.reasons.concat(result.reasons);
      }
    }
    if (fair) step.fair = csFair(entry[1]);
    // 步骤已是 keep 时错样不影响步骤，但仍影响自判：断言拦不住错误，说不用而达标就不可信。
    if (ask) step.ask = csAsk(entry[1], table, trials, needed, probe ? result.reasons : []);
    if (todo !== undefined) step.todo = csTodo(todo, step, entry[1], table, trials);
    return step;
  });
}

// 抛 n 次均匀硬币，正面至少 m 次的概率；m 不少于 n 的一半。
// 边乘边减半，否则题数很多时中间值会溢出或下溢。
function csTail(n, m) {
  var first = 1, halves = n;
  for (var i = 1; i <= n - m; i++) {
    first *= (m + i) / i;
    while (first > 1) {
      first /= 2;
      halves -= 1;
    }
  }
  // first 对应恰好 m 次，其余各项按相邻两项之比累加。
  var term = 1, sum = 1;
  for (var k = m; k < n; k++) {
    term *= (n - k) / (k + 1);
    sum += term;
  }
  return first * sum * Math.pow(0.5, halves);
}

// marks 为正表示变好，为负表示变差，0 不计。有题数据不全时不下结论。
function csJudgeGain(marks, gaps, risk) {
  var better = marks.filter(function (m) { return m > 0; }).length;
  var worse = marks.filter(function (m) { return m < 0; }).length;
  var chance = gaps.length ? null : csTail(better + worse, Math.max(better, worse));
  var sure = chance !== null && chance <= risk * (1 + 1e-12);
  return {
    verdict: !sure ? "unknown" : better > worse ? "better" : "worse",
    better: better,
    worse: worse,
    chance: chance === null ? null : Number(chance.toPrecision(6)),
    reasons: gaps.length ? gaps : sure ? [] : ["chance_above_risk"]
  };
}

// 只看保留题，每题只算一次：固定题可能被用来调整过流程，重复运行也不增加题数。
function csGain(names, cases, raw, merged, protocol) {
  var pair = [names[1], names[2]];
  var success = [], unclear = [], cost = [], unpaid = [];
  cases.forEach(function (c) {
    if (c.split !== "holdout") return;
    var states = pair.map(function (a) {
      return csStability(csTrials(raw[a], c.id, protocol.trials), protocol.trials, csIsMet);
    });
    var open = states.indexOf("incomplete") >= 0;
    if (open) unclear.push("incomplete:" + c.id);
    else success.push(Number(states[1] === "stable") - Number(states[0] === "stable"));
    // 失败得便宜不算节省，因此只比较两组都达标的题。
    if (states.indexOf("unstable") >= 0) return;
    if (open) {
      unpaid.push("incomplete:" + c.id);
      return;
    }
    var paid = pair.map(function (a) { return merged[a].get(c.id).run.cost; });
    var change = paid.indexOf(null) >= 0 ? null : csChange(paid[0], paid[1]);
    if (change === null) unpaid.push("cost_unknown:" + c.id);
    else cost.push(-change);
  });
  return {
    success: csJudgeGain(success, unclear, protocol.gainRisk),
    cost: csJudgeGain(cost, unpaid, protocol.gainRisk)
  };
}

function csCompare(input) {
  var byId = csLoadCases(input);
  var cases = input.cases;
  if (!Array.isArray(input.runs)) csFail("invalid_runs", "runs");

  var protocol = csLoadProtocol(input);
  var strict = new Map(); // 各题误拒过对样的断言。没有启用 fair 时为空，不读取 good。
  if (protocol && protocol.fair === true) {
    cases.forEach(function (c) {
      strict.set(c.id, new Set(csRefusals(c).reduce(function (all, ids) { return all.concat(ids); }, [])));
    });
  }
  var mismatches = [];
  var table = {};
  CS_ARMS.forEach(function (a) { table[a] = new Map(); });
  input.runs.forEach(function (r, i) {
    var at = "runs[" + i + "]";
    if (!csIsObject(r) || (r.model !== "old" && r.model !== "new") || typeof r.tools !== "boolean" ||
        csHas(r, "output") === csHas(r, "error")) csFail("invalid_run", at);
    if (!byId.has(r.caseId)) csFail("unknown_case", at);
    var arm = r.model + (r.tools ? "_tools" : "_bare");
    // 同题多次提交可能掩盖返工或挑选最好成绩，故不静默合并。
    var slot = r.caseId;
    if (protocol) {
      if (!csIsCount(r.trial) || r.trial < 1 || r.trial > protocol.trials) csFail("invalid_run", at);
      // 自判只看新模型不带工具的一组，其余三组写了也不读取。
      if (protocol.ask === true && arm === "new_bare" && r.ask !== undefined && r.ask !== null &&
          typeof r.ask !== "boolean") csFail("invalid_run", at);
      slot += "#" + r.trial;
      mismatches = mismatches.concat(csMismatches(protocol, r, at));
    }
    if (table[arm].has(slot)) csFail("duplicate_run", arm + ":" + slot);
    var row = csScoreRun(r, byId.get(r.caseId), at);
    // 没通过的断言中，误拒过对样的那些。执行出错没有产物，谈不上误拒。
    row.doubted = csHas(r, "output") && strict.has(r.caseId)
      ? row.failed.filter(function (id) { return strict.get(r.caseId).has(id); }) : [];
    table[arm].set(slot, row);
  });
  if (mismatches.length) csFail("protocol_mismatch", mismatches.join(","));
  var steps = null;
  var raw = table; // 合并前的逐次成绩，判断增益时仍要用。
  if (protocol) {
    steps = csSteps(cases, table, protocol.trials, csNeeded(protocol.evidence), protocol.byCheck === true,
      protocol.probe === true, protocol.reliant, protocol.todo, protocol.fair === true, protocol.ask === true);
    table = csMergeTrials(cases, table, protocol.trials);
  }

  var arms = {};
  CS_ARMS.forEach(function (a) { arms[a] = csArm(cases, table[a]); });
  var out = {
    ok: true,
    mode: "compare",
    arms: arms,
    contrasts: CS_CONTRASTS.map(function (c) {
      var item = csContrast(c, cases, table[c[1]], table[c[2]], arms[c[1]], arms[c[2]]);
      if (protocol && protocol.gainRisk !== undefined) item.gain = csGain(c, cases, raw, table, protocol);
      return item;
    })
  };
  if (steps) out.steps = steps;
  return out;
}

function csArm(cases, rows) {
  var split = {
    fixed: { total: 0, observed: 0, passed: 0 },
    holdout: { total: 0, observed: 0, passed: 0 }
  };
  var totals = {}, known = {};
  CS_METRICS.forEach(function (m) { totals[m] = 0; known[m] = 0; });
  cases.forEach(function (c) {
    var s = split[c.split];
    var row = rows.get(c.id);
    s.total += 1;
    if (!row) return;
    s.observed += 1;
    if (row.pass) s.passed += 1;
    CS_METRICS.forEach(function (m) {
      if (typeof row.run[m] === "number") {
        totals[m] += row.run[m];
        known[m] += 1;
      }
    });
  });
  // 只要缺一题数据，合计就是未知，不用部分和冒充总量。
  CS_METRICS.forEach(function (m) {
    totals[m] = known[m] === cases.length ? csRound(totals[m]) : null;
  });
  var observed = split.fixed.observed + split.holdout.observed;
  var passed = split.fixed.passed + split.holdout.passed;
  return {
    cases: cases.length,
    observed: observed,
    passed: passed,
    passRate: observed === cases.length ? csRound(passed / cases.length) : null,
    bySplit: split,
    totals: totals,
    known: known
  };
}

function csContrast(names, cases, fromRows, toRows, from, to) {
  var paired = 0, gained = [], lost = [], delta = {}, reasons = [];
  cases.forEach(function (c) {
    var a = fromRows.get(c.id);
    var b = toRows.get(c.id);
    if (!a || !b) return;
    paired += 1;
    if (!a.pass && b.pass) gained.push(c.id);
    if (a.pass && !b.pass) lost.push(c.id);
  });
  CS_METRICS.forEach(function (m) {
    delta[m] = from.totals[m] === null || to.totals[m] === null ? null : csRound(to.totals[m] - from.totals[m]);
  });
  if (paired < cases.length) reasons.push("unpaired_cases");
  ["cost", "rework", "violations"].forEach(function (m) {
    if (delta[m] === null) reasons.push(m + "_unknown");
  });
  if (lost.length) reasons.push("success_regressed");
  if (delta.violations !== null && delta.violations > 0) reasons.push("violations_increased");
  if (to.observed === cases.length && to.passed === 0) reasons.push("no_success");
  if (delta.cost !== null && delta.cost >= 0) reasons.push("cost_not_lower");
  return {
    name: names[0],
    from: names[1],
    to: names[2],
    paired: paired,
    gained: gained,
    lost: lost,
    delta: delta,
    saving: { supported: reasons.length === 0, reasons: reasons }
  };
}

// ---------- 省步验证 ----------

// 编号不含 $ 与冒号，因此完整流程的键不会与候选编号冲突。
function csRunKey(model, candidate, caseId) {
  return model + ":" + (candidate === null ? "$full" : candidate) + ":" + caseId;
}

// 补上的核对只能加在保留的任务上，且只有 before 与 checks 两种。这里只看格式，内容在改接之后核对。
function csIsAddition(add, known, omit) {
  var filled = function (v) { return csIsObject(v) && Object.keys(v).length > 0; };
  return filled(add) && Object.keys(add).every(function (id) {
    return known.has(id) && omit.indexOf(id) < 0 && filled(add[id]) && Object.keys(add[id]).every(function (k) {
      return (k === "before" || k === "checks") && Array.isArray(add[id][k]) && add[id][k].length > 0;
    });
  });
}

// omit 与 drill 共用同一组候选，因此格式核对也只有一套。返回全部候选编号。
function csCheckCandidates(candidates, known) {
  if (!Array.isArray(candidates) || !candidates.length) csFail("invalid_candidate", "candidates");
  var ids = new Set();
  candidates.forEach(function (c, i) {
    var at = "candidates[" + i + "]";
    if (!csIsObject(c) || !csIsId(c.id) || ids.has(c.id)) csFail("invalid_candidate", at);
    ids.add(c.id);
    var omit = csIdList(c.omit, "invalid_candidate", at);
    if (!omit.length || !omit.every(function (id) { return known.has(id); })) csFail("invalid_candidate", at);
    if (c.add !== undefined && !csIsAddition(c.add, known, omit)) csFail("invalid_candidate", at);
  });
  return ids;
}

// 从图上就能看出不能省的任务：没有下游的终点，以及被保留任务引用的。
function csBanned(order, omit) {
  var last = omit.filter(function (id) {
    return !order.some(function (t) { return t.deps.indexOf(id) >= 0; });
  });
  var cited = omit.filter(function (id) { return csIsCited(order, omit, id) || csIsGuide(order, omit, id); });
  return last.map(function (id) { return "terminal:" + id; })
    .concat(cited.map(function (id) { return "referenced:" + id; }));
}

function csOmit(input) {
  if (typeof input.revision !== "string" || !input.revision) csFail("invalid_revision", "revision");
  var order = csLoadGraph(input);
  csCheckRefs(order, false);
  csCheckBefore(order);
  csCheckWhen(order);
  var byId = csLoadCases(input);
  var known = new Set(order.map(function (t) { return t.id; }));

  if (!Array.isArray(input.protected)) csFail("invalid_protected", "protected");
  var guarded = new Set(csIdList(input.protected, "invalid_protected", "protected"));
  guarded.forEach(function (id) {
    if (!known.has(id)) csFail("invalid_protected", "protected:" + id);
  });

  var ids = csCheckCandidates(input.candidates, known);

  if (!Array.isArray(input.runs)) csFail("invalid_runs", "runs");
  var rows = new Map();
  var stale = 0;
  input.runs.forEach(function (r, i) {
    var at = "runs[" + i + "]";
    if (!csIsObject(r) || typeof r.revision !== "string" || !r.revision) csFail("invalid_run", at);
    // 旧版本的运行可能引用已删除的候选或样例，只计数，不作证据。
    if (r.revision !== input.revision) {
      stale += 1;
      return;
    }
    if ((r.model !== "old" && r.model !== "new") || !(r.candidate === null || ids.has(r.candidate)) ||
        csHas(r, "output") === csHas(r, "error")) csFail("invalid_run", at);
    if (!byId.has(r.caseId)) csFail("unknown_case", at);
    var key = csRunKey(r.model, r.candidate, r.caseId);
    if (rows.has(key)) csFail("duplicate_run", key);
    rows.set(key, csScoreRun(r, byId.get(r.caseId), at));
  });

  var decisions = input.candidates.map(function (c) {
    var banned = c.omit.filter(function (id) { return guarded.has(id); })
      .map(function (id) { return "protected:" + id; })
      .concat(csBanned(order, c.omit));
    var byModel = {
      old: csJudgeOmission(input.cases, rows, "old", c.id, banned),
      new: csJudgeOmission(input.cases, rows, "new", c.id, banned)
    };
    // 不论有没有运行都先生成，补的核对写错了可以在开跑之前发现。
    var graph = banned.length ? null : csCutGraph(input, order, c);
    var usable = byModel.old.verdict === "omit" || byModel.new.verdict === "omit";
    return {
      id: c.id,
      omitted: c.omit.length,
      graph: usable ? graph : null,
      byModel: byModel
    };
  });
  return {
    ok: true,
    mode: "omit",
    stale: stale,
    decisions: decisions,
    newlyOmittable: decisions.filter(function (d) {
      return d.byModel.new.verdict === "omit" && d.byModel.old.verdict === "keep";
    }).map(function (d) { return d.id; })
  };
}

// 判定与展示共用此值：浮点噪声归零，真实变化无论多小都保留正负号。
function csChange(from, to) {
  var diff = to - from;
  if (!Number.isFinite(diff)) return null; // 合计溢出，无法比较。
  if (Math.abs(diff) <= 1e-12 * Math.max(from, to)) return 0;
  return Number(Math.abs(diff) < 1 ? diff.toPrecision(6) : diff.toFixed(6));
}

function csJudgeOmission(cases, rows, model, id, banned) {
  var paired = 0, lost = [], missing = [], delta = {}, raised = false;
  var full = {}, cut = {};
  var shared = new Set();
  CS_METRICS.forEach(function (m) { full[m] = 0; cut[m] = 0; });
  cases.forEach(function (c) {
    var pair = [null, id].map(function (candidate) {
      var row = rows.get(csRunKey(model, candidate, c.id));
      if (!row) missing.push({ caseId: c.id, model: model, candidate: candidate });
      return row;
    });
    var a = pair[0], b = pair[1];
    CS_METRICS.forEach(function (m) {
      var both = a && b && typeof a.run[m] === "number" && typeof b.run[m] === "number";
      if (both && m === "violations" && b.run[m] > a.run[m]) raised = true;
      if (!both) full[m] = null;
      else if (full[m] !== null) {
        full[m] += a.run[m];
        cut[m] += b.run[m];
      }
    });
    if (!a || !b) return;
    paired += 1;
    if (a.pass && !b.pass) lost.push(c.id);
    if (a.pass && b.pass) shared.add(c.split);
  });
  CS_METRICS.forEach(function (m) {
    delta[m] = full[m] === null ? null : csChange(full[m], cut[m]);
  });

  // 已观察到的退步足以否决省略，不必等数据齐全。
  var keep = [], unknown = [];
  if (lost.length) keep.push("success_regressed");
  if (raised) keep.push("violations_increased");
  if (delta.cost !== null && delta.cost >= 0) keep.push("cost_not_lower");
  if (paired < cases.length) unknown.push("unpaired_cases");
  ["cost", "rework", "violations"].forEach(function (m) {
    if (delta[m] === null) unknown.push(m + "_unknown");
  });
  ["fixed", "holdout"].forEach(function (s) {
    if (!shared.has(s)) unknown.push("no_shared_success:" + s);
  });

  var verdict = "omit", reasons = [];
  if (banned.length) {
    verdict = "forbidden";
    reasons = banned;
  } else if (keep.length) {
    verdict = "keep";
    reasons = keep;
  } else if (unknown.length) {
    verdict = "unknown";
    reasons = unknown;
  }
  return {
    verdict: verdict,
    reasons: reasons,
    paired: paired,
    lost: lost,
    delta: delta,
    missing: missing
  };
}

// 保留任务的断言要从它取比较值，省略后这项核对就无从进行。
function csIsCited(order, omit, id) {
  return order.some(function (t) {
    if (omit.indexOf(t.id) >= 0) return false;
    if (t.adopt === id) return true; // 省略后就没有产物可以采用。
    var before = t.before || [];
    return before.some(function (c) { return c.path[0] === id; }) || t.checks.concat(before).some(function (c) {
      return csRefs(c).some(function (k) { return c[k + "From"][0] === id; });
    });
  });
}

// 保留任务要凭它的结论决定做不做，省略后就没有依据可看。
function csIsGuide(order, omit, id) {
  return order.some(function (t) {
    return t.when !== undefined && t.when[0] === id && omit.indexOf(t.id) < 0;
  });
}

function csOmitGraph(graph, order, omit) {
  var removed = new Set(omit);
  var resolved = new Map();
  // 拓扑序保证上游已展开，连续省略时可直接继承。
  order.forEach(function (t) {
    var deps = new Set();
    t.deps.forEach(function (d) {
      if (removed.has(d)) resolved.get(d).forEach(function (x) { deps.add(x); });
      else deps.add(d);
    });
    resolved.set(t.id, Array.from(deps));
  });
  return Object.assign({}, graph, {
    tasks: graph.tasks.filter(function (t) { return !removed.has(t.id); }).map(function (t) {
      if (csHas(t, "deps")) t = Object.assign({}, t, { deps: resolved.get(t.id) });
      if (!csIsObject(t.uses)) return t;
      // 被省任务不再是上游，留下条目会使精简图被 advance 拒绝。
      var uses = csClone(t.uses);
      omit.forEach(function (d) { delete uses[d]; });
      return Object.assign({}, t, { uses: uses });
    })
  });
}

// 候选对应的图：先省步改接，再把 add 的核对接在原有的后面。omit 与 drill 共用，两边得到的图因此相同。
function csCutGraph(input, order, c) {
  var cut = csOmitGraph(input.graph, order, c.omit);
  if (c.add === undefined) return cut;
  var graph = Object.assign({}, cut, {
    tasks: cut.tasks.map(function (t) {
      if (!csHas(c.add, t.id)) return t;
      var merged = {};
      // 只加不减，且不改动原来的数组：同一步可以有几种换法，互不影响。
      Object.keys(c.add[t.id]).forEach(function (k) { merged[k] = (t[k] || []).concat(c.add[t.id][k]); });
      return Object.assign({}, t, merged);
    })
  });
  try {
    // advance 拒绝的图跑不起来，因此用它的规则核对。只看补核对可能影响的几项。
    var next = csLoadGraph(Object.assign({}, input, { graph: graph }));
    csCheckHandoffs(next);
    csCheckRefs(next, true);
    csCheckBefore(next);
    csCheckAdopt(next);
    csCheckAlong(next);
    csCheckWhen(next);
    csCheckConfirm(next);
    csCheckTiers(next);
  } catch (e) {
    if (e && e.csCode) csFail(e.csCode, c.id + ":" + e.at);
    throw e;
  }
  return graph;
}

// ---------- 放行演练 ----------

// 样例的写法同 results，但票据由演练时签发，因此不接受自带的 ticket。
function csCheckReplies(replies, tasks, at) {
  if (!csIsObject(replies)) csFail("invalid_replies", at);
  Object.keys(replies).forEach(function (id) {
    var t = tasks.get(id);
    var ok = t && Array.isArray(replies[id]) && replies[id].every(function (r) {
      if (!csIsObject(r) || csHas(r, "ticket") || csHas(r, "output") === csHas(r, "error")) return false;
      if (t.confirm === true && csHas(r, "unchanged")) return false; // 从头演练，没有旧产物可确认。
      // 放行看的是清单，不看有没有一起交来，写了也用不上。
      if (csHas(r, "along") && Array.from(tasks.values()).some(function (x) { return x.along === true; })) return false;
      if (csHas(r, "error")) return typeof r.error === "string";
      return t.reads !== true || !csHas(r, "reads") || csIsVersions(r.reads);
    });
    if (!ok) csFail("invalid_replies", at + "." + id);
  });
}

// 找出最初停下的任务。只取编号和原因码，不带出产物与 error 文本。
function csStops(out, target) {
  var byId = new Map(out.decisions.map(function (d) { return [d.id, d]; }));
  var roots = byId.get(target).reasons.filter(function (r) {
    return /^upstream_(blocked|unsettled):/.test(r);
  }).map(function (r) { return r.slice(r.indexOf(":") + 1); });
  return (roots.length ? roots : [target]).map(function (id) {
    var work = out.state.tasks[id].work;
    return {
      id: id,
      // 已经没有结果可交，票据却仍有效，说明一直没有交回。
      reasons: out.tasks[id] === "running" ? ["no_reply"] : byId.get(id).reasons,
      checks: work ? work.feedback.map(function (f) { return f.id; }) : []
    };
  });
}

// 从头走一遍。能不能放行全由 csAdvance 判断，这里只负责按票据交结果，以免两边结论不同。
// 每轮至少了结一张票据，因此轮数不会超过票据总数加 1。
function csRehearse(setup, target, rounds) {
  var state = null, results = [], out = null;
  for (var n = 0; n < rounds; n++) {
    out = csAdvance({
      explain: true,
      graph: setup.graph,
      premises: setup.premises,
      asOf: setup.asOf,
      grants: setup.grants,
      sources: setup.sources,
      state: state,
      results: results
    });
    // 得到票据就可能已经产生外部影响，不必等它交回。
    // 列入清单的，上一步还没验收就可能已经做了，因此也算。
    if (out.dispatch.some(function (p) {
      return p.id === target || (p.along || []).some(function (s) { return s.id === target; });
    })) return { released: true, stops: [] };
    // target 采用了上游就不会再有票据，继续走也不会放行。
    if ((out.adopted || []).some(function (v) { return v.id === target; })) break;
    state = out.state;
    results = [];
    out.dispatch.forEach(function (p) {
      var list = csHas(setup.replies, p.id) ? setup.replies[p.id] : [];
      if (!list.length) return;
      // 第 n 张票据交第 n 份，用完后重复最后一份。
      var reply = list[Math.min(state.tasks[p.id].issued, list.length) - 1];
      results.push(Object.assign({}, reply, { ticket: p.ticket }));
    });
    if (!results.length) break;
  }
  return { released: false, stops: csStops(out, target) };
}

// 合成一个反例：replies 按任务替换，其余字段整份替换。每次都从原输入合成，反例之间互不影响。
function csSetup(input, s) {
  return Object.assign({}, input, s, { replies: Object.assign({}, input.replies, s.replies) });
}

// 断言是否算一道关：判断结论的，或要与上游比较的。普通断言不算。
function csIsGuard(c) {
  return c.final === true || csRefs(c).length > 0;
}

// 步骤是否带有把关配置。没有写成配置的把关，引擎认不出来。
function csIsGate(t) {
  return t.before !== undefined || t.expires !== undefined || (t.grants || []).length > 0 ||
    t.checks.some(csIsGuard);
}

// 换成另一张图，把全部反例各从头重演一遍，返回漏放的反例。省步预演与逐关自检共用。
function csLeaks(input, graph, rounds) {
  var changed = Object.assign({}, input, { graph: graph });
  return input.scenarios.filter(function (s) {
    return csRehearse(csSetup(changed, s), input.target, rounds).released;
  }).map(function (s) { return "escaped:" + s.id; });
}

// 省步预演。full 是完整的图的演练结果；能不能放行仍由 csRehearse 判断，候选不另设标准。
// 只省不补时，正常情形仍会放行，因此只重演反例；补了核对的，正常情形也要重演。
function csPreview(input, order, full, rounds) {
  var stopped = new Set();
  full.scenarios.forEach(function (s) {
    s.stops.forEach(function (stop) { stopped.add(stop.id); });
  });
  var gates = new Set(order.filter(csIsGate).map(function (t) { return t.id; }));
  return input.candidates.map(function (c) {
    var conclude = function (verdict, reasons, graph) {
      return { id: c.id, verdict: verdict, reasons: reasons, graph: graph };
    };
    var banned = c.omit.filter(function (id) { return id === input.target; })
      .map(function (id) { return "target:" + id; })
      .concat(csBanned(order, c.omit));
    if (banned.length) return conclude("forbidden", banned, null);
    // 完整的图本来就有问题时，分不清漏放是不是省步造成的。
    if (!full.passed) return conclude("unknown", ["baseline_failed"], null);
    var graph = csCutGraph(input, order, c);
    // 补得太严时什么都不放行，反例自然也拦得住，不能算换成了。
    var jammed = c.add !== undefined &&
      !csRehearse(Object.assign({}, input, { graph: graph }), input.target, rounds).released;
    var faults = (jammed ? ["normal_blocked"] : []).concat(csLeaks(input, graph, rounds));
    if (faults.length) return conclude("keep", faults, null);
    // 没有反例停在这道关，说明没测到它，不说明它没有用。
    var untested = c.omit.filter(function (id) { return gates.has(id) && !stopped.has(id); });
    if (untested.length) return conclude("unknown", untested.map(function (id) { return "untested:" + id; }), null);
    return conclude("try", [], graph);
  });
}

// 列出一个任务上的各道关。patch 是拆掉它时要替换的任务字段，caught 判断反例是否因它停下。
function csListGuards(t, isTarget) {
  var list = [];
  var add = function (name, patch, caught) { list.push({ name: name, patch: patch, caught: caught }); };
  var swap = function (c, next) {
    return { checks: t.checks.map(function (x) { return x === c ? next : x; }) };
  };
  // target 得到票据就算放行，用不上它自己的断言和有效期。
  if (!isTarget) {
    t.checks.forEach(function (c) {
      if (!csIsGuard(c)) return;
      // 不写 path 的 exists 必定通过，这一步因此照常执行。
      add("check:" + c.id, swap(c, { id: c.id, type: "exists" }), function (stop) {
        return stop.checks.indexOf(c.id) >= 0;
      });
      // 停在这条断言上，不说明 final 标记测到了：次数用尽也会停下。
      if (c.final === true) {
        add("final:" + c.id, swap(c, Object.assign({}, c, { final: false })), function () { return false; });
      }
    });
    if (t.expires !== undefined) {
      add("expires", { expires: undefined }, function (stop) { return stop.checks.indexOf("$expires") >= 0; });
    }
  }
  (t.before || []).forEach(function (c) {
    var rest = t.before.filter(function (x) { return x !== c; });
    // 空数组不是有效写法，去掉最后一项时整个字段一起去掉。
    add("before:" + c.id, { before: rest.length ? rest : undefined }, function (stop) {
      return stop.reasons.indexOf("before_unmet:" + c.id) >= 0;
    });
  });
  (t.grants || []).forEach(function (name) {
    add("grant:" + name, { grants: t.grants.filter(function (x) { return x !== name; }) }, function (stop) {
      return stop.reasons.some(function (r) {
        return r.indexOf("grant_") === 0 && r.slice(r.indexOf(":") + 1) === name;
      });
    });
  });
  return list;
}

// 逐关自检：一次只拆一道关，看有没有反例因此漏放。只在副本上拆，各次互不影响。
function csGuards(input, order, full, rounds) {
  // 完整的图本来就有问题时，分不清漏放是不是拆关造成的。
  if (!full.passed) return null;
  var near = new Set([input.target]);
  // 倒着走拓扑序，轮到某任务时，它的下游都已看过。
  order.slice().reverse().forEach(function (t) {
    if (near.has(t.id)) t.deps.forEach(function (d) { near.add(d); });
  });
  var rows = [];
  order.forEach(function (t) {
    if (!near.has(t.id)) return;
    csListGuards(t, t.id === input.target).forEach(function (g) {
      var graph = Object.assign({}, input.graph, {
        tasks: input.graph.tasks.map(function (x) { return x.id === t.id ? Object.assign({}, x, g.patch) : x; })
      });
      var verdict = "needed";
      var reasons = csLeaks(input, graph, rounds);
      if (!reasons.length) {
        reasons = full.scenarios.filter(function (s) {
          return s.stops.some(function (stop) { return stop.id === t.id && g.caught(stop); });
        }).map(function (s) { return "stopped:" + s.id; });
        verdict = reasons.length ? "backed" : "untested";
      }
      rows.push({ id: t.id, guard: g.name, verdict: verdict, reasons: reasons });
    });
  });
  return rows;
}

function csDrill(input) {
  var order = csLoadGraph(input);
  var tasks = new Map(order.map(function (t) { return [t.id, t]; }));
  if (!tasks.has(input.target)) csFail("invalid_target", "target");
  csCheckReplies(input.replies, tasks, "replies");

  if (!Array.isArray(input.scenarios) || !input.scenarios.length) csFail("invalid_scenario", "scenarios");
  var fields = ["id", "replies", "premises", "asOf", "grants", "sources"];
  var seen = new Set();
  input.scenarios.forEach(function (s, i) {
    var at = "scenarios[" + i + "]";
    // 拼错的字段若被忽略，反例就和正常情形一样，测不到想测的内容。
    if (!csIsObject(s) || !csIsId(s.id) || seen.has(s.id) ||
        !Object.keys(s).every(function (k) { return fields.indexOf(k) >= 0; })) csFail("invalid_scenario", at);
    seen.add(s.id);
    if (csHas(s, "replies")) csCheckReplies(s.replies, tasks, at + ".replies");
  });

  if (input.candidates !== undefined) csCheckCandidates(input.candidates, tasks);
  if (input.guards !== undefined && typeof input.guards !== "boolean") csFail("invalid_guards", "guards");

  var rounds = order.reduce(function (n, t) { return n + t.maxAttempts; }, 1);
  var normal = csRehearse(input, input.target, rounds);
  var scenarios = input.scenarios.map(function (s) {
    try {
      return Object.assign({ id: s.id }, csRehearse(csSetup(input, s), input.target, rounds));
    } catch (e) {
      // 正常情形已经走完，此时出错只能是这个反例的改动引起的。
      if (e && e.csCode) csFail(e.csCode, s.id + ":" + e.at);
      throw e;
    }
  });
  var escaped = scenarios.filter(function (s) { return s.released; }).map(function (s) { return s.id; });
  var out = {
    ok: true,
    mode: "drill",
    passed: normal.released && !escaped.length, // 什么都不放行的图也不算合格。
    normal: normal,
    scenarios: scenarios,
    escaped: escaped
  };
  // 候选与逐关自检只是附加的判断，不影响完整的图的结论。
  if (input.candidates !== undefined) out.candidates = csPreview(input, order, out, rounds);
  if (input.guards === true) out.guards = csGuards(input, order, out, rounds);
  return out;
}

// ---------- 公共入口 ----------

function evaluate(input) {
  try {
    if (!csIsObject(input)) csFail("invalid_input", "input");
    var data = csClone(input); // 不改动调用方对象
    if (data.mode === "advance") return csClone(csAdvance(data));
    if (data.mode === "compare") return csClone(csCompare(data));
    if (data.mode === "omit") return csClone(csOmit(data));
    if (data.mode === "drill") return csClone(csDrill(data));
    csFail("unknown_mode", "mode");
  } catch (e) {
    if (e && e.csCode) return { ok: false, error: { code: e.csCode, at: e.at } };
    return { ok: false, error: { code: "internal_error", at: "evaluate" } };
  }
}
