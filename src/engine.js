/* GageQuery SQL engine: sql.js (SQLite) + a MySQL compatibility layer.
   Runs inside a Web Worker (preferred) or on the main thread as a fallback. */
(function (G) {
  'use strict';
  var SQL = null, ready = null;
  var pristine = {};   // dataset id -> Uint8Array of the untouched database
  var working = {};    // dataset id -> Database the learner is changing

  /* ------------------------------------------------------------ MySQL functions */
  var MONTHS = ['January','February','March','April','May','June','July','August','September','October','November','December'];
  var DAYS = ['Sunday','Monday','Tuesday','Wednesday','Thursday','Friday','Saturday'];
  function pad(n, w) { n = String(n); while (n.length < (w || 2)) n = '0' + n; return n; }
  function pd(s) {
    if (s == null) return null;
    var m = /^(\d{4})[-\/.](\d{2})[-\/.](\d{2})(?:[ T](\d{2}):(\d{2})(?::(\d{2}))?)?/.exec(String(s));
    if (!m) return null;
    return new Date(Date.UTC(+m[1], +m[2] - 1, +m[3], +(m[4] || 0), +(m[5] || 0), +(m[6] || 0)));
  }
  function dateFormat(s, f) {
    var d = pd(s); if (!d || f == null) return null;
    var Y = d.getUTCFullYear(), M = d.getUTCMonth(), D = d.getUTCDate(), W = d.getUTCDay(), H = d.getUTCHours();
    var doy = Math.floor((d - Date.UTC(Y, 0, 1)) / 864e5) + 1;
    return String(f).replace(/%([a-zA-Z%])/g, function (a, c) {
      switch (c) {
        case 'Y': return Y; case 'y': return pad(Y % 100); case 'm': return pad(M + 1); case 'c': return M + 1;
        case 'd': return pad(D); case 'e': return D; case 'b': return MONTHS[M].slice(0, 3); case 'M': return MONTHS[M];
        case 'a': return DAYS[W].slice(0, 3); case 'W': return DAYS[W]; case 'w': return W; case 'j': return pad(doy, 3);
        case 'H': return pad(H); case 'h': case 'I': return pad(H % 12 || 12); case 'i': return pad(d.getUTCMinutes());
        case 's': case 'S': return pad(d.getUTCSeconds()); case 'p': return H < 12 ? 'AM' : 'PM'; case '%': return '%';
        default: return a;
      }
    });
  }
  function dayNum(d) { return Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate()) / 864e5; }
  /* Move the decimal point by text, so 1.005 and very small numbers round as MySQL DECIMALs do; n may be negative. */
  function shift(x, k) { var p = String(x).split('e'); return Number(p[0] + 'e' + ((+p[1] || 0) + k)); }
  function roundAt(v, n, how) {
    var r = shift(how(shift(Math.abs(Number(v.toPrecision(12))), n)), -n);
    return v < 0 && r ? -r : r;
  }
  function iso(d, time) { var t = d.toISOString(); return time ? t.slice(0, 19).replace('T', ' ') : t.slice(0, 10); }
  var MS = { SECOND: 1e3, MINUTE: 6e4, HOUR: 36e5, DAY: 864e5, WEEK: 6048e5 }, MON = { MONTH: 1, QUARTER: 3, YEAR: 12 };
  function shiftDate(s, n, unit) {
    var d = pd(s); if (!d || n == null) return null;
    n = Math.trunc(Number(n)); unit = String(unit).toUpperCase();
    if (MS[unit]) d = new Date(d.getTime() + n * MS[unit]);
    else {
      var day = d.getUTCDate(); d.setUTCDate(1); d.setUTCMonth(d.getUTCMonth() + n * MON[unit]);
      d.setUTCDate(Math.min(day, new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + 1, 0)).getUTCDate()));
    }
    return iso(d, String(s).length > 10 || /SECOND|MINUTE|HOUR/.test(unit));
  }
  function stampDiff(u, a, b) {
    var x = pd(a), y = pd(b); if (!x || !y) return null;
    u = String(u).toUpperCase();
    if (MS[u]) return Math.trunc((y - x) / MS[u]) + 0;
    var sign = y < x ? -1 : 1, lo = sign < 0 ? y : x, hi = sign < 0 ? x : y;
    var m = (hi.getUTCFullYear() - lo.getUTCFullYear()) * 12 + hi.getUTCMonth() - lo.getUTCMonth();
    function rest(d) { return d.getUTCDate() * 864e5 + d.getTime() % 864e5; }
    if (rest(hi) < rest(lo)) m--;
    return sign * Math.floor(m / MON[u]) + 0;
  }
  function strToDate(s, f) {
    if (s == null || f == null) return null;
    var keys = [], two = '(\\d{1,2})', re = String(f).replace(/[.*+?^${}()|[\]\\]/g, '\\$&').replace(/%([a-zA-Z])/g, function (a, c) {
      keys.push(c); return c === 'Y' ? '(\\d{4})' : c === 'b' || c === 'M' ? '([A-Za-z]+)' : two;
    }), m = new RegExp('^\\s*' + re).exec(String(s)); if (!m) return null;
    var g = {}; keys.forEach(function (k, i) { g[k] = m[i + 1]; });
    var y = g.Y ? +g.Y : g.y ? (+g.y < 70 ? 2000 : 1900) + +g.y : 0, mon = +(g.m || g.c || 0), day = +(g.d || g.e || 0), name = g.b || g.M;
    if (name) MONTHS.forEach(function (x, i) { if (x.slice(0, 3).toLowerCase() === name.slice(0, 3).toLowerCase()) mon = i + 1; });
    var d = new Date(Date.UTC(y, mon - 1, day, +(g.H || 0), +(g.i || 0), +(g.s || g.S || 0)));
    return !y || d.getUTCMonth() !== mon - 1 || d.getUTCDate() !== day ? null : iso(d, g.H != null);
  }
  function register(db) {
    function variadic(name, fn) { Object.defineProperty(fn, 'length', { value: -1 }); db.create_function(name, fn); }
    variadic('CONCAT', function () {
      var a = Array.prototype.slice.call(arguments);
      for (var i = 0; i < a.length; i++) if (a[i] == null) return null;
      return a.join('');
    });
    variadic('CONCAT_WS', function () {
      var a = Array.prototype.slice.call(arguments), sep = a.shift();
      if (sep == null) return null;
      return a.filter(function (x) { return x != null; }).join(sep);
    });
    variadic('ROUND', function (x, n) {          // MySQL DECIMAL-style half-up rounding
      if (x == null) return null;
      var v = Number(x); if (!isFinite(v)) return null;
      return roundAt(v, n == null ? 0 : Math.trunc(n), Math.round);
    });
    db.create_function('DATE_FORMAT', function (s, f) { return dateFormat(s, f); });
    db.create_function('YEAR', function (s) { var d = pd(s); return d ? d.getUTCFullYear() : null; });
    db.create_function('MONTH', function (s) { var d = pd(s); return d ? d.getUTCMonth() + 1 : null; });
    db.create_function('DAY', function (s) { var d = pd(s); return d ? d.getUTCDate() : null; });
    db.create_function('DAYOFMONTH', function (s) { var d = pd(s); return d ? d.getUTCDate() : null; });
    db.create_function('QUARTER', function (s) { var d = pd(s); return d ? Math.floor(d.getUTCMonth() / 3) + 1 : null; });
    db.create_function('DAYNAME', function (s) { var d = pd(s); return d ? DAYS[d.getUTCDay()] : null; });
    db.create_function('MONTHNAME', function (s) { var d = pd(s); return d ? MONTHS[d.getUTCMonth()] : null; });
    db.create_function('DATEDIFF', function (a, b) { var x = pd(a), y = pd(b); return x && y ? Math.round(dayNum(x) - dayNum(y)) : null; });
    db.create_function('CURDATE', function () { return '2025-12-31'; });
    db.create_function('NOW', function () { return '2025-12-31 00:00:00'; });
    db.create_function('DATE_ADD', function (s, n, u) { return shiftDate(s, n, u); });
    db.create_function('DATE_SUB', function (s, n, u) { return n == null ? null : shiftDate(s, -n, u); });
    db.create_function('TIMESTAMPDIFF', function (u, a, b) { return stampDiff(u, a, b); });
    db.create_function('LAST_DAY', function (s) { var d = pd(s); return d ? iso(new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + 1, 0))) : null; });
    db.create_function('STR_TO_DATE', function (s, f) { return strToDate(s, f); });
    db.create_function('DAYOFWEEK', function (s) { var d = pd(s); return d ? d.getUTCDay() + 1 : null; });
    db.create_function('WEEKDAY', function (s) { var d = pd(s); return d ? (d.getUTCDay() + 6) % 7 : null; });
    db.create_function('DAYOFYEAR', function (s) { var d = pd(s); return d ? dayNum(d) - Date.UTC(d.getUTCFullYear(), 0, 1) / 864e5 + 1 : null; });
    db.create_function('WEEK', function (s) { var d = pd(s); return d ? Math.floor((dayNum(d) - Date.UTC(d.getUTCFullYear(), 0, 1) / 864e5 + 7 - d.getUTCDay()) / 7) : null; });
    db.create_function('HOUR', function (s) { var d = pd(s); return d ? d.getUTCHours() : null; });
    db.create_function('MINUTE', function (s) { var d = pd(s); return d ? d.getUTCMinutes() : null; });
    db.create_function('SECOND', function (s) { var d = pd(s); return d ? d.getUTCSeconds() : null; });
    db.create_function('CHAR_LENGTH', function (s) { return s == null ? null : Array.from(String(s)).length; });
    db.create_function('SUBSTRING_INDEX', function (s, d, n) {
      if (s == null || d == null || n == null) return null;
      if (d === '' || n === 0) return '';
      var p = String(s).split(d); return (n > 0 ? p.slice(0, n) : p.slice(n)).join(d);
    });
    db.create_function('RPAD', function (s, n, p) { if (s == null) return null; s = String(s); p = p == null || p === '' ? ' ' : String(p); while (s.length < n) s += p; return s.slice(0, n); });
    db.create_function('REGEXP', function (p, s) { return p == null || s == null ? null : new RegExp(p, 'i').test(String(s)) ? 1 : 0; });
    db.create_function('MOD', function (a, b) { return a == null || b == null || Number(b) === 0 ? null : a % b; });
    db.create_function('INTDIV', function (a, b) { return a == null || b == null || Number(b) === 0 ? null : Math.trunc(a / b) + 0; });
    db.create_function('CEILING', function (x) { return x == null ? null : Math.ceil(x) + 0; });
    db.create_function('TRUNCATE', function (x, n) { return x == null || n == null ? null : roundAt(Number(x), Math.trunc(n), Math.trunc); });
    db.create_function('FORMAT', function (x, n) {
      if (x == null || n == null) return null;
      n = Math.max(0, Math.trunc(n)); return roundAt(Number(x), n, Math.round).toLocaleString('en-US', { minimumFractionDigits: n, maximumFractionDigits: n });
    });
    function pick(sign) { return function () {
      var a = Array.prototype.slice.call(arguments), num = a.every(function (x) { return typeof x === 'number'; });
      if (a.some(function (x) { return x == null; })) return null;
      return a.reduce(function (p, x) { var q = num ? x : String(x), r = num ? p : String(p); return (q > r ? 1 : -1) === sign && q !== r ? x : p; });
    }; }
    variadic('GREATEST', pick(1)); variadic('LEAST', pick(-1));
    db.create_function('LEFT', function (s, n) { return s == null || n == null ? null : String(s).slice(0, Math.max(0, n)); });
    db.create_function('RIGHT', function (s, n) { return s == null || n == null ? null : (n <= 0 ? '' : String(s).slice(-n)); });
    db.create_function('LOCATE', function (sub, s) { return s == null || sub == null ? null : String(s).toLowerCase().indexOf(String(sub).toLowerCase()) + 1; });
    db.create_function('LPAD', function (s, n, p) { if (s == null) return null; s = String(s); p = p == null ? ' ' : String(p); while (s.length < n) s = p + s; return s.slice(0, n); });
    db.create_function('REVERSE', function (s) { return s == null ? null : String(s).split('').reverse().join(''); });
  }

  /* ------------------------------------------------------------ statements */
  function splitSql(sql) {
    var out = [], cur = '', i = 0, q = null, n = sql.length;
    while (i < n) {
      var ch = sql[i], two = sql.substr(i, 2);
      if (q) { cur += ch; if (ch === q) { if (sql[i + 1] === q) { cur += sql[++i]; } else q = null; } i++; continue; }
      if (ch === "'" || ch === '"' || ch === '`') { q = ch; cur += ch; i++; continue; }
      if (two === '--' || ch === '#') { var e = sql.indexOf('\n', i); if (e < 0) e = n; i = e; continue; }
      if (two === '/*') { var e2 = sql.indexOf('*/', i + 2); i = e2 < 0 ? n : e2 + 2; continue; }
      if (ch === ';') { if (cur.trim()) out.push(cur.trim()); cur = ''; i++; continue; }
      cur += ch; i++;
    }
    if (cur.trim()) out.push(cur.trim());
    return out;
  }
  /* MySQL syntax SQLite does not know. Quoted text is replaced by \u0001n\u0002 first, so only real SQL is changed.
     Must match mysql_syntax() in scripts/build_content.py. Returns { error } for what cannot be translated. */
  var PAREN = '\\((?:[^()]|\\((?:[^()]|\\([^()]*\\))*\\))*\\)', OP = '(?:\\u0001\\d+\\u0002|' + PAREN + '|\\w+(?:\\.\\w+)?(?:' + PAREN + ')?)';
  var UNIT = '(SECOND|MINUTE|HOUR|DAY|WEEK|MONTH|QUARTER|YEAR)', AMOUNT = '(-?' + OP + '(?:\\s*[*+-]\\s*' + OP + ')*)';
  var NOT_VALUE = /^(SELECT|AS|BY|WHERE|AND|OR|NOT|ON|FROM|DISTINCT|ASC|DESC|WHEN|THEN|ELSE|IN|LIMIT|HAVING|UNION|JOIN|SET|ORDER|GROUP)$/i;
  function needsServer(what) { return { error: what + ' works in MySQL but is not available in GageQuery.' }; }
  function mysqlSyntax(sql, notes) {
    var keep = [], t = sql.replace(/'(?:[^']|'')*'|"(?:[^"]|"")*"|`[^`]*`/g, function (q) { keep.push(q); return '\u0001' + (keep.length - 1) + '\u0002'; }), again;
    if (/\bWITH\s+ROLLUP\b/i.test(t)) return needsServer('WITH ROLLUP');
    if (/^\s*UPDATE\b(?:(?!\bSET\b)[\s\S])*\bJOIN\b/i.test(t)) return needsServer('UPDATE with JOIN');
    if (/^\s*DELETE\s+\w+\s+FROM\b/i.test(t)) return needsServer('DELETE with JOIN');
    if (/^\s*(DELETE|UPDATE)\b[\s\S]*\bLIMIT\s+\d+\s*$/i.test(t)) return needsServer('LIMIT in UPDATE or DELETE');
    if (/^\s*ALTER\s+TABLE\b[\s\S]*\b(MODIFY|CHANGE)\b/i.test(t)) return needsServer('ALTER TABLE ... MODIFY');
    /* dates: "today" is fixed */
    if (/\b(CURDATE|NOW)\s*\(|\bCURRENT_(DATE|TIMESTAMP)\b/i.test(t)) notes.push('Today is fixed at 2025-12-31 so that answers stay the same.');
    t = t.replace(/\bON\s+UPDATE\s+CURRENT_TIMESTAMP\b(\s*\(\s*\))?/gi, '')
      .replace(/\bDEFAULT\s+CURRENT_DATE\b(\s*\(\s*\))?/gi, "DEFAULT '2025-12-31'").replace(/\bDEFAULT\s+(?:CURRENT_TIMESTAMP\b(\s*\(\s*\))?|NOW\s*\(\s*\))/gi, "DEFAULT '2025-12-31 00:00:00'")
      .replace(/\bCURRENT_DATE\b(\s*\(\s*\))?/gi, 'CURDATE()').replace(/\bCURRENT_TIMESTAMP\b(\s*\(\s*\))?/gi, 'NOW()');
    t = t.replace(new RegExp('\\bEXTRACT\\s*\\(\\s*' + UNIT + '\\s+FROM\\b', 'gi'), '$1(').replace(new RegExp('\\bTIMESTAMPDIFF\\s*\\(\\s*' + UNIT + '\\s*,', 'gi'), "TIMESTAMPDIFF('$1',");
    do { again = t; t = t.replace(new RegExp('(' + OP + ')\\s*([+-])\\s*INTERVAL\\s+' + AMOUNT + '\\s+' + UNIT + '\\b', 'i'), function (a, x, sign, n, u) { return (sign === '+' ? 'DATE_ADD(' : 'DATE_SUB(') + x + ', ' + n + ", '" + u + "')"; }); } while (t !== again);
    t = t.replace(new RegExp(',\\s*INTERVAL\\s+' + AMOUNT + '\\s+' + UNIT + '\\b', 'gi'), ", $1, '$2'");
    /* operators */
    t = t.replace(/&&/g, ' AND ').replace(/\bRLIKE\b/gi, 'REGEXP');
    t = t.replace(/(\w+|[)\u0002])(\s+)MOD\s+(?=(\w+|\u0001))/gi, function (a, l, sp, r) { return NOT_VALUE.test(l) || NOT_VALUE.test(r) ? a : l + ' % '; });
    var div = new RegExp('([*/%]\\s*)?(' + OP + ')\\s+DIV\\s+(' + OP + ')', 'i'), bad = false;
    do { again = t; t = t.replace(div, function (a, before, x, y) { if (NOT_VALUE.test(x) || NOT_VALUE.test(y)) return a; if (before) bad = true; return 'INTDIV(' + x + ', ' + y + ')'; }); } while (t !== again && !bad);
    if (bad) return { error: 'GageQuery needs brackets here: write (a * b) DIV c, so it is clear what is divided.' };
    t = t.replace(/\//g, '*1.0/');       // MySQL division keeps decimals (7 / 2 = 3.5); SQLite drops them for whole numbers
    /* GROUP_CONCAT(x ORDER BY y SEPARATOR ', ') */
    t = t.replace(new RegExp('\\bGROUP_CONCAT\\s*(' + PAREN + ')', 'gi'), function (a, args) {
      var m = /^\(\s*(DISTINCT\s+)?([\s\S]*?)(\s+ORDER\s+BY\s+[\s\S]*?)?\s+SEPARATOR\s+([\s\S]+?)\s*\)$/i.exec(args), o;
      if (!m) return a;
      o = m[3] || '';
      if (!m[1]) return 'GROUP_CONCAT(' + m[2] + ', ' + m[4] + o + ')';
      return "REPLACE(REPLACE(GROUP_CONCAT(DISTINCT REPLACE(" + m[2] + ", ',', CHAR(1))" + o + "), ',', " + m[4] + "), CHAR(1), ',')";
    });
    /* inserts and tables */
    t = t.replace(/^(\s*INSERT)\s+IGNORE\b(\s+INTO\b)?/i, '$1 OR IGNORE INTO');
    var dup = /\bON\s+DUPLICATE\s+KEY\s+UPDATE\b/i.exec(t);
    if (dup) t = t.slice(0, dup.index) + 'ON CONFLICT DO UPDATE SET' + t.slice(dup.index + dup[0].length).replace(/\bVALUES\s*\(\s*([^()\s]+)\s*\)/gi, 'excluded.$1');
    if (/^\s*CREATE\s+(TEMPORARY\s+)?TABLE\b/i.test(t)) t = t.replace(/\b(?:TINY|SMALL|MEDIUM|BIG)?INT(?:EGER)?(?:\s*\(\s*\d+\s*\))?(?:\s+UNSIGNED)?(?=[^,]*\bAUTO_INCREMENT\b(?!\s*=))/gi, 'INTEGER');   // INTEGER keys number themselves in SQLite
    t = t.replace(/\bENGINE\s*=\s*\w+/gi, '').replace(/\bAUTO_INCREMENT\b(\s*=\s*\d+)?/gi, '');
    return { sql: t.replace(/\u0001(\d+)\u0002/g, function (a, n) { return keep[+n]; }) };
  }
  function rewrite(st) {
    var notes = [], t = st;
    if (/^\s*(ATTACH|DETACH)\b/i.test(t) || /writable_schema|max_page_count|hard_heap_limit|soft_heap_limit/i.test(t)) return { error: 'That command is switched off in GageQuery.' };
    if (/^\s*USE\s+/i.test(t)) return { sql: null, notes: ['USE is ignored: each dataset is a single database.'] };
    if (/^\s*SHOW\s+TABLES\s*$/i.test(t)) return { sql: "SELECT name AS table_name FROM sqlite_master WHERE type IN ('table','view') AND name NOT LIKE 'sqlite_%' ORDER BY name", notes: notes };
    var d = /^\s*(?:DESCRIBE|DESC|SHOW\s+COLUMNS\s+FROM)\s+`?([A-Za-z_]\w*)`?\s*$/i.exec(t);
    if (d) return { sql: "SELECT name AS Field, type AS Type, CASE WHEN \"notnull\"=1 THEN 'NO' ELSE 'YES' END AS \"Null\", CASE WHEN pk>0 THEN 'PRI' ELSE '' END AS \"Key\" FROM pragma_table_info('" + d[1] + "')", notes: notes };
    var ix = /^\s*SHOW\s+(?:INDEX|INDEXES|KEYS)\s+(?:FROM|IN)\s+`?(\w+)`?\s*$/i.exec(t);
    if (ix) return { sql: "SELECT l.name AS Key_name, i.name AS Column_name, 1 - l.\"unique\" AS Non_unique FROM pragma_index_list('" + ix[1] + "') l JOIN pragma_index_info(l.name) i ORDER BY l.seq, i.seqno", notes: notes };
    var ct = /^\s*SHOW\s+CREATE\s+TABLE\s+`?(\w+)`?\s*$/i.exec(t);
    if (ct) return { sql: "SELECT name AS \"Table\", REPLACE(sql, ' COLLATE NOCASE', '') AS \"Create Table\" FROM sqlite_master WHERE LOWER(name) = LOWER('" + ct[1] + "')", notes: notes };
    if (/^\s*SHOW\s+(DATABASES|SCHEMAS)\s*$/i.test(t)) return { error: 'Each GageQuery dataset is a single database, so there is no list to show. Try SHOW TABLES.' };
    var tr = /^\s*TRUNCATE\s+(?:TABLE\s+)?`?([A-Za-z_]\w*)`?\s*$/i.exec(t);
    if (tr) return { sql: 'DELETE FROM ' + tr[1], notes: ['TRUNCATE runs as DELETE in this browser engine. On a MySQL server it is faster, resets AUTO_INCREMENT and cannot be rolled back.'] };
    if (/^\s*START\s+TRANSACTION\b/i.test(t)) t = t.replace(/^\s*START\s+TRANSACTION/i, 'BEGIN');
    if (/^\s*EXPLAIN\s+(SELECT|WITH)/i.test(t)) { t = t.replace(/^\s*EXPLAIN\s+/i, 'EXPLAIN QUERY PLAN '); notes.push('EXPLAIN shows the browser engine’s plan. SCAN means a full table read (type ALL in MySQL); SEARCH means an index is used.'); }
    var cr = /^\s*CREATE\s+OR\s+REPLACE\s+VIEW\s+(\w+)/i.exec(t);
    if (cr) t = 'DROP VIEW IF EXISTS ' + cr[1] + ';\n' + t.replace(/^\s*CREATE\s+OR\s+REPLACE\s+VIEW/i, 'CREATE VIEW');
    t = t.replace(/\bAS\s+(?:SIGNED|UNSIGNED)(?:\s+INTEGER)?\b/gi, 'AS INTEGER');
    t = t.replace(/^\s*DROP\s+INDEX\s+(IF\s+EXISTS\s+)?(\w+)\s+ON\s+\w+/i, function (a, ie, name) { return 'DROP INDEX ' + (ie || '') + name; });
    var my = mysqlSyntax(t, notes);
    if (my.error) return my;
    t = my.sql;
    return { sql: t, notes: notes };
  }
  function exec(db, sql, rowCap) {
    var t0 = Date.now(), res = { cols: null, rows: null, total: 0, error: null, notes: [], changed: 0, ran: 0, count: 0, stmt: 0 };
    var stmts = splitSql(sql); res.count = stmts.length;
    if (stmts.length && /^(START\s+TRANSACTION|BEGIN)\b/i.test(stmts[0])) { try { db.exec('ROLLBACK'); } catch (e) {} }
    for (var i = 0; i < stmts.length; i++) {
      var rw = rewrite(stmts[i]);
      if (rw.error) { res.error = rw.error; res.stmt = i + 1; break; }
      rw.notes.forEach(function (n) { if (res.notes.indexOf(n) < 0) res.notes.push(n); });
      if (!rw.sql) { res.ran++; continue; }
      try {
        if (/^\s*(SELECT|WITH|EXPLAIN|PRAGMA|VALUES)\b/i.test(rw.sql)) {
          var stm = db.prepare(rw.sql), rows = [];
          try { var cols = stm.getColumnNames(); while (stm.step()) { rows.push(stm.get()); } } finally { stm.free(); }
          res.ran++; res.cols = cols; res.total = rows.length; res.rows = rowCap ? rows.slice(0, rowCap) : rows;
        } else {
          db.exec(rw.sql); res.ran++; res.cols = null; res.rows = null; res.changed += db.getRowsModified();
        }
      } catch (e) { res.error = e.message; res.stmt = i + 1; res.failed = stmts[i]; break; }
    }
    res.ms = Date.now() - t0;
    return res;
  }
  /* Cap how big a learner's database can grow (about 32 MB), so a runaway INSERT cannot exhaust the browser's memory. */
  /* Match the verifier: foreign keys are off unless an exercise's setup switches them on. */
  function limit(d) { try { d.exec('PRAGMA max_page_count = 8000; PRAGMA foreign_keys = OFF'); } catch (e) {} return d; }
  function fresh(ds) { var d = new SQL.Database(pristine[ds]); register(d); return limit(d); }
  function quiet(db, sql) { if (!sql) return; splitSql(sql).forEach(function (s) { var r = rewrite(s); if (r.sql) try { db.exec(r.sql); } catch (e) {} }); }

  function schema(db) {
    var t = db.exec("SELECT name FROM sqlite_master WHERE type IN ('table','view') AND name NOT LIKE 'sqlite_%' ORDER BY type, rowid");
    if (!t.length) return [];
    return t[0].values.map(function (r) {
      var name = r[0];
      var cols = db.exec("SELECT name, type, pk FROM pragma_table_info('" + name + "')")[0].values;
      var fks = {};
      try { (db.exec("SELECT \"from\", \"table\" FROM pragma_foreign_key_list('" + name + "')")[0] || { values: [] }).values.forEach(function (f) { fks[f[0]] = f[1]; }); } catch (e) {}
      var n = db.exec('SELECT COUNT(*) FROM "' + name + '"')[0].values[0][0];
      return { name: name, rows: n, cols: cols.map(function (c) { return { name: c[0], type: String(c[1]).replace(/ COLLATE NOCASE/i, '').toLowerCase(), pk: !!c[2], fk: fks[c[0]] || null }; }) };
    });
  }
  function q1(db, sql) { var r = db.exec(sql); return r.length ? r[0].values : []; }
  function viz(db, s) {
    var matched = q1(db, 'SELECT p.' + s.pk + ', p.' + s.label + ' FROM ' + s.parent + ' p WHERE EXISTS (SELECT 1 FROM ' + s.child + ' c WHERE c.' + s.fk + ' = p.' + s.pk + ') ORDER BY p.' + s.pk + ' LIMIT 4');
    var unmatched = q1(db, 'SELECT p.' + s.pk + ', p.' + s.label + ' FROM ' + s.parent + ' p WHERE NOT EXISTS (SELECT 1 FROM ' + s.child + ' c WHERE c.' + s.fk + ' = p.' + s.pk + ') ORDER BY p.' + s.pk + ' LIMIT 2');
    var children = [];
    matched.forEach(function (m, i) {
      var lim = i === 0 ? 2 : 1;
      q1(db, 'SELECT ' + s.ck + ', ' + s.fk + ' FROM ' + s.child + ' WHERE ' + s.fk + ' = ' + JSON.stringify(m[0]) + ' ORDER BY ' + s.ck + ' LIMIT ' + lim).forEach(function (c) { children.push(c); });
    });
    var inner = q1(db, 'SELECT COUNT(*) FROM ' + s.parent + ' p JOIN ' + s.child + ' c ON c.' + s.fk + ' = p.' + s.pk)[0][0];
    var left = q1(db, 'SELECT COUNT(*) FROM ' + s.parent + ' p LEFT JOIN ' + s.child + ' c ON c.' + s.fk + ' = p.' + s.pk)[0][0];
    var right = q1(db, 'SELECT COUNT(*) FROM ' + s.child + ' c LEFT JOIN ' + s.parent + ' p ON c.' + s.fk + ' = p.' + s.pk)[0][0];
    return { matched: matched, unmatched: unmatched, children: children, inner: inner, left: left, right: right, full: left + right - inner };
  }

  function handle(m) {
    try {
      switch (m.cmd) {
        case 'open': {
          if (!pristine[m.ds]) {
            var d0 = new SQL.Database(); register(d0); d0.exec(m.sql);
            pristine[m.ds] = d0.export(); d0.close();
          }
          if (!working[m.ds]) working[m.ds] = fresh(m.ds);
          return { ok: true };
        }
        case 'run': {
          var db = working[m.ds];
          try { db.exec('PRAGMA foreign_keys = OFF'); } catch (e) {}   // only this run's setup may switch them on
          quiet(db, m.pre);
          return exec(db, m.sql, 500);
        }
        case 'check': {
          var a = fresh(m.ds), b = fresh(m.ds);
          quiet(a, m.pre); quiet(b, m.pre);
          var mine = exec(a, m.learner, 0);
          if (!mine.error && m.verify) mine = exec(a, m.verify, 0);
          var exp = exec(b, m.solution, 0);
          if (!exp.error && m.verify) exp = exec(b, m.verify, 0);
          a.close(); b.close();
          return { mine: mine, expected: exp };
        }
        case 'expected': {
          var e = fresh(m.ds);
          quiet(e, m.pre);
          var x = exec(e, m.solution, 0);
          if (!x.error && m.verify) x = exec(e, m.verify, 0);
          e.close();
          return x;
        }
        case 'snapshot': return { bytes: working[m.ds].export() };
        case 'restore': { try { working[m.ds].close(); } catch (e) {} working[m.ds] = new SQL.Database(m.bytes); register(working[m.ds]); limit(working[m.ds]); return { ok: true }; }
        case 'resetData': { try { working[m.ds].close(); } catch (e) {} working[m.ds] = fresh(m.ds); return { ok: true }; }
        case 'schema': return { tables: schema(working[m.ds]) };
        case 'viz': { var p = new SQL.Database(pristine[m.ds]); var out = viz(p, m.spec); p.close(); return out; }
        case 'selftest': {
          var bad = [], n = 0;
          m.items.forEach(function (it) {
            var d = fresh(it.ds); quiet(d, it.pre); var r = exec(d, it.sql, 0); if (!r.error && it.verify) r = exec(d, it.verify, 0); d.close(); n++;
            if (r.error) bad.push(it.label + ': ' + r.error);
            else if (it.expectRows != null && r.total !== it.expectRows) bad.push(it.label + ': ' + r.total + ' rows, expected ' + it.expectRows);
            else if (it.expectRows == null && !it.ddl && (!r.rows || !r.total) && !/NOT IN/i.test(it.sql)) bad.push(it.label + ': no rows');
          });
          return { checked: n, problems: bad };
        }
      }
      return { error: 'Unknown command' };
    } catch (e) { return { error: e.message }; }
  }

  function boot() {
    if (!ready) ready = G.initSqlJs().then(function (S) { SQL = S; });
    return ready;
  }
  var inWorker = typeof G.WorkerGlobalScope !== 'undefined' && G instanceof G.WorkerGlobalScope;
  if (inWorker) {
    G.onmessage = function (e) {
      var m = e.data;
      boot().then(function () { var r = handle(m); r.id = m.id; G.postMessage(r); })
        .catch(function (err) { G.postMessage({ id: m.id, error: 'Engine failed to start: ' + (err && err.message || err) }); });
    };
  } else {
    G.__qcEngine = { call: function (m) { return boot().then(function () { var r = handle(m); r.id = m.id; return r; }); } };
  }
})(self);
