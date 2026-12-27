#!/usr/bin/env python3
"""Build GageQuery course content and verify every query on every dataset.

Reads   content/*.py, content/concepts.json, datasets/*.sql
Writes  build/content.json        (bundled into the app by scripts/assemble.py)
        build/verify_report.json  (read by tests/test_content.py)
Exits with status 1 if any example or exercise fails verification.
"""
import calendar, hashlib, json, math, os, re, sqlite3, sys, datetime as dt
from decimal import Decimal, ROUND_DOWN, ROUND_HALF_UP

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, 'datasets')
OUT = os.path.join(ROOT, 'build')
sys.path.insert(0, ROOT)

# Window functions, RIGHT/FULL JOIN and the shims below need a recent SQLite (sql.js 1.10.3 ships 3.45).
# Some build hosts (Cloudflare Pages) link Python to an older SQLite; pysqlite3-binary brings a current one.
if sqlite3.sqlite_version_info < (3, 39, 0):
    try:
        import pysqlite3 as sqlite3
    except ImportError:
        pass
if sqlite3.sqlite_version_info < (3, 39, 0):
    sys.exit('GageQuery needs Python linked to SQLite 3.39 or newer; found %s. Try: pip install pysqlite3-binary' % sqlite3.sqlite_version)

from content.m00 import M0
from content.m01_m02 import M1, M2
from content.m03_m04 import M3, M4
from content.m05_m06 import M5, M6
from content.m07_m08 import M7, M8
from content.m09_m10 import M9, M10
from content.m11_m12 import M11, M12
from content.m13_m14 import M13, M14
from content.m15 import M15
from content import more_a, more_b

# Extra practice is appended after each module's original exercises, so existing exercise ids never move.
for _m, _extra in ((M1, more_a.EXTRA_M01), (M2, more_a.EXTRA_M02), (M3, more_a.EXTRA_M03), (M4, more_a.EXTRA_M04), (M5, more_a.EXTRA_M05),
                   (M7, more_b.EXTRA_M07), (M8, more_b.EXTRA_M08)):
    _m['exercises'] = list(_m['exercises']) + _extra
# "In other databases" cards for the join and window modules
M4['dialects'] = more_b.DIALECTS_JOINS
M7['dialects'] = more_b.DIALECTS_RANKING
M8['dialects'] = more_b.DIALECTS_TIME
M16 = more_b.M16

DS = ['sales', 'sport', 'fashion', 'politics', 'finance', 'healthcare']
META = {
 'sales': dict(name='ShopCorp', sector='Sales', icon='Cart', today='2025-12-31',
               story='ShopCorp is a mid-size online retailer selling electronics, apparel, home goods, books, sports gear and beauty products. You are its new analyst.',
               viz=dict(parent='customers', pk='customer_id', label='first_name', child='orders', ck='order_id', fk='customer_id', parentNoun='customers', childNoun='orders')),
 'sport': dict(name='Premier Five League', sector='Sport', icon='Ball', today='2025-12-31',
               story='A 12-club football league with two seasons of fixtures, goals and transfers. Riverside Rovers joined for 2026 and has no squad yet. You are the league\'s data analyst.',
               viz=dict(parent='players', pk='player_id', label='last_name', child='goals', ck='goal_id', fk='player_id', parentNoun='players', childNoun='goals')),
 'fashion': dict(name='Atelier Lagos', sector='Fashion', icon='Hanger', today='2025-12-31',
                 story='A multi-brand fashion retailer with stores in Lagos, Abuja, Accra and Nairobi plus an online shop. Discounts are stored as fractions (0.20 = 20% off). You analyse sales for the buying team.',
                 viz=dict(parent='customers', pk='customer_id', label='first_name', child='sales', ck='sale_id', fk='customer_id', parentNoun='customers', childNoun='sales')),
 'politics': dict(name='Republic of Aldoria', sector='Politics', icon='Ballot', today='2025-12-31',
                  story='An invented country with invented parties named by colour, three elections and two years of polls. You work for the independent electoral commission. All people and parties are fictional.',
                  viz=dict(parent='parties', pk='party_id', label='party_name', child='candidates', ck='candidate_id', fk='party_id', parentNoun='parties', childNoun='candidates')),
 'finance': dict(name='Harbor Microfinance Bank', sector='Finance', icon='Bank', today='2025-12-31',
                 story='A lender with eight branches, savings accounts, transactions, loans and monthly repayments. Amounts are in naira. You are a credit risk analyst.',
                 viz=dict(parent='customers', pk='customer_id', label='first_name', child='loans', ck='loan_id', fk='customer_id', parentNoun='customers', childNoun='loans')),
 'healthcare': dict(name='Riverside Clinics', sector='Healthcare', icon='Clinic', today='2025-12-31',
                    story='Six outpatient departments with doctors, patients, appointments, diagnoses and prescriptions. All data is synthetic. You analyse access and waiting times.',
                    viz=dict(parent='patients', pk='patient_id', label='first_name', child='appointments', ck='appointment_id', fk='patient_id', parentNoun='patients', childNoun='appointments')),
}

# ---------------------------------------------------------------- MySQL shims for verification
MONTHS = ['January','February','March','April','May','June','July','August','September','October','November','December']
DAYS = ['Monday','Tuesday','Wednesday','Thursday','Friday','Saturday','Sunday']


def pd(s):
    if s is None:
        return None
    m = re.match(r'(\d{4})[-/.](\d{2})[-/.](\d{2})(?:[ T](\d{2}):(\d{2})(?::(\d{2}))?)?', str(s))
    if not m:
        return None
    return dt.datetime(int(m[1]), int(m[2]), int(m[3]), int(m[4] or 0), int(m[5] or 0), int(m[6] or 0))


def date_format(s, f):
    d = pd(s)
    if d is None or f is None:
        return None
    rep = {'Y': '%04d' % d.year, 'y': '%02d' % (d.year % 100), 'm': '%02d' % d.month, 'c': str(d.month), 'd': '%02d' % d.day, 'e': str(d.day),
           'b': MONTHS[d.month - 1][:3], 'M': MONTHS[d.month - 1], 'H': '%02d' % d.hour, 'i': '%02d' % d.minute, 'W': DAYS[d.weekday()], 'a': DAYS[d.weekday()][:3]}
    return re.sub(r'%(.)', lambda m: rep.get(m[1], m[0]), f)


def sql_round(x, n=0):
    if x is None:
        return None
    q = Decimal(1).scaleb(-int(n))
    v = Decimal(repr(float(x)))
    v = Decimal(format(float(v), '.12g'))
    r = float(v.quantize(q, rounding=ROUND_HALF_UP))
    return int(r) if int(n) <= 0 else r


def iso(d, time=False):
    return d.strftime('%Y-%m-%d %H:%M:%S' if time else '%Y-%m-%d')


SECS = {'SECOND': 1, 'MINUTE': 60, 'HOUR': 3600, 'DAY': 86400, 'WEEK': 604800}
MONS = {'MONTH': 1, 'QUARTER': 3, 'YEAR': 12}


def shift_date(s, n, unit):
    d = pd(s)
    if d is None or n is None:
        return None
    n, unit = int(float(n)), unit.upper()
    if unit in SECS:
        d += dt.timedelta(seconds=n * SECS[unit])
    else:
        y, m = divmod(d.year * 12 + d.month - 1 + n * MONS[unit], 12)
        d = d.replace(year=y, month=m + 1, day=min(d.day, calendar.monthrange(y, m + 1)[1]))
    return iso(d, len(str(s)) > 10 or unit in ('SECOND', 'MINUTE', 'HOUR'))


def stamp_diff(u, a, b):
    x, y, u = pd(a), pd(b), u.upper()
    if x is None or y is None:
        return None
    if u in SECS:
        return int((y - x).total_seconds() / SECS[u])
    lo, hi = min(x, y), max(x, y)
    m = (hi.year - lo.year) * 12 + hi.month - lo.month - ((hi.day, hi.time()) < (lo.day, lo.time()))
    return (m // MONS[u]) * (-1 if y < x else 1)


def str_to_date(s, f):
    if s is None or f is None:
        return None
    try:
        return iso(dt.datetime.strptime(str(s).strip(), re.sub('%[icesM]', lambda m: {'%i': '%M', '%c': '%m', '%e': '%d', '%s': '%S', '%M': '%B'}[m[0]], f)), '%H' in f)
    except ValueError:
        return None


def round_at(x, n, how):
    if x is None or n is None:
        return None
    r = float(Decimal(format(float(x), '.12g')).quantize(Decimal(1).scaleb(-int(n)), rounding=how))
    return int(r) if r.is_integer() else r


def substring_index(s, d, n):
    if s is None or d is None or n is None:
        return None
    p = str(s).split(d) if d else []
    return d.join(p[:n] if n > 0 else p[n:]) if n else ''


def pick(how):
    return lambda *a: None if any(x is None for x in a) else how(a) if all(isinstance(x, (int, float)) for x in a) else how(a, key=str)


def on_date(fn):
    return lambda s: fn(pd(s)) if pd(s) else None


def add_mysql_functions(c):
    """The same extra functions as register() in src/engine.js."""
    for name, n, fn in [
        ('CURDATE', 0, lambda: '2025-12-31'), ('NOW', 0, lambda: '2025-12-31 00:00:00'), ('DATE_ADD', 3, shift_date),
        ('DATE_SUB', 3, lambda s, n, u: None if n is None else shift_date(s, -float(n), u)), ('TIMESTAMPDIFF', 3, stamp_diff), ('STR_TO_DATE', 2, str_to_date),
        ('LAST_DAY', 1, on_date(lambda d: iso(d.replace(day=calendar.monthrange(d.year, d.month)[1])))),
        ('DAYOFWEEK', 1, on_date(lambda d: d.isoweekday() % 7 + 1)), ('WEEKDAY', 1, on_date(lambda d: d.weekday())),
        ('DAYOFYEAR', 1, on_date(lambda d: d.timetuple().tm_yday)), ('WEEK', 1, on_date(lambda d: int(d.strftime('%U')))),
        ('HOUR', 1, on_date(lambda d: d.hour)), ('MINUTE', 1, on_date(lambda d: d.minute)), ('SECOND', 1, on_date(lambda d: d.second)),
        ('CHAR_LENGTH', 1, lambda s: None if s is None else len(str(s))), ('SUBSTRING_INDEX', 3, substring_index),
        ('RPAD', 3, lambda s, n, p: None if s is None else (str(s) + str(p or ' ') * n)[:n]),
        ('REGEXP', 2, lambda p, s: None if p is None or s is None else int(bool(re.search(p, str(s), re.I)))),
        ('MOD', 2, lambda a, b: None if a is None or not b else a - b * int(a / b)), ('INTDIV', 2, lambda a, b: None if a is None or not b else int(a / b)),
        ('CEILING', 1, lambda x: None if x is None else math.ceil(x)), ('TRUNCATE', 2, lambda x, n: round_at(x, n, ROUND_DOWN)),
        ('FORMAT', 2, lambda x, n: None if x is None or n is None else format(Decimal(repr(float(round_at(x, n, ROUND_HALF_UP)))), ',.%df' % n)),
        ('GREATEST', -1, pick(max)), ('LEAST', -1, pick(min))]:
        c.create_function(name, n, fn)


def connect(name):
    c = sqlite3.connect(':memory:', isolation_level=None)
    c.create_function('CONCAT', -1, lambda *a: None if any(x is None for x in a) else ''.join(str(int(x)) if isinstance(x, float) and x.is_integer() and False else str(x) for x in a))
    c.create_function('DATE_FORMAT', 2, date_format)
    add_mysql_functions(c)
    c.create_function('YEAR', 1, lambda s: pd(s).year if pd(s) else None)
    c.create_function('MONTH', 1, lambda s: pd(s).month if pd(s) else None)
    c.create_function('DATEDIFF', 2, lambda a, b: (pd(a).date() - pd(b).date()).days if pd(a) and pd(b) else None)
    c.create_function('LEFT', 2, lambda s, n: None if s is None else str(s)[:n])
    c.create_function('ROUND', -1, sql_round)
    c.create_function('QUARTER', 1, lambda s: (pd(s).month - 1) // 3 + 1 if pd(s) else None)
    c.create_function('DAY', 1, lambda s: pd(s).day if pd(s) else None)
    c.create_function('DAYNAME', 1, lambda s: DAYS[pd(s).weekday()] if pd(s) else None)
    c.create_function('MONTHNAME', 1, lambda s: MONTHS[pd(s).month - 1] if pd(s) else None)
    c.create_function('RIGHT', 2, lambda s, n: None if s is None else ('' if n <= 0 else str(s)[-n:]))
    c.create_function('LOCATE', 2, lambda sub, s: None if s is None or sub is None else str(s).lower().find(str(sub).lower()) + 1)
    c.create_function('LPAD', 3, lambda s, n, p: None if s is None else (str(p) * n + str(s))[-n:] if len(str(s)) < n else str(s)[:n])
    c.executescript(open(os.path.join(DATA, name + '.sql'), encoding='utf-8').read())
    return c


QUOTED = re.compile(r"""'(?:[^']|'')*'|"(?:[^"]|"")*"|`[^`]*`""")
PAREN = r'\((?:[^()]|\((?:[^()]|\([^()]*\))*\))*\)'
OP = r'(?:\x01\d+\x02|' + PAREN + r'|\w+(?:\.\w+)?(?:' + PAREN + r')?)'
UNIT = r'(SECOND|MINUTE|HOUR|DAY|WEEK|MONTH|QUARTER|YEAR)'
AMOUNT = r'(-?' + OP + r'(?:\s*[*+-]\s*' + OP + r')*)'
NOT_VALUE = re.compile(r'(SELECT|AS|BY|WHERE|AND|OR|NOT|ON|FROM|DISTINCT|ASC|DESC|WHEN|THEN|ELSE|IN|LIMIT|HAVING|UNION|JOIN|SET|ORDER|GROUP)$', re.I)


def group_concat(m):
    g = re.match(r'\(\s*(DISTINCT\s+)?(.*?)(\s+ORDER\s+BY\s+.*?)?\s+SEPARATOR\s+(.+?)\s*\)$', m[1], re.I | re.S)
    if not g:
        return m[0]
    if not g[1]:
        return 'GROUP_CONCAT(%s, %s%s)' % (g[2], g[4], g[3] or '')
    return "REPLACE(REPLACE(GROUP_CONCAT(DISTINCT REPLACE(%s, ',', CHAR(1))%s), ',', %s), CHAR(1), ',')" % (g[2], g[3] or '', g[4])


def mysql_syntax(sql):
    """MySQL syntax SQLite does not know. Must match mysqlSyntax() in src/engine.js."""
    keep = []
    def sub(pat, to, text, **k):
        return re.sub(pat, to, text, flags=re.I | re.A, **k)
    t = QUOTED.sub(lambda m: keep.append(m[0]) or '\x01%d\x02' % (len(keep) - 1), sql)
    for pat, what in [(r'\bWITH\s+ROLLUP\b', 'WITH ROLLUP'), (r'^\s*UPDATE\b(?:(?!\bSET\b)[\s\S])*\bJOIN\b', 'UPDATE with JOIN'), (r'^\s*DELETE\s+\w+\s+FROM\b', 'DELETE with JOIN'),
                      (r'^\s*(DELETE|UPDATE)\b[\s\S]*\bLIMIT\s+\d+\s*$', 'LIMIT in UPDATE or DELETE'), (r'^\s*ALTER\s+TABLE\b[\s\S]*\b(MODIFY|CHANGE)\b', 'ALTER TABLE ... MODIFY')]:
        if re.search(pat, t, re.I):
            raise ValueError(what + ' works in MySQL but is not available in GageQuery.')
    t = sub(r'\bON\s+UPDATE\s+CURRENT_TIMESTAMP\b(\s*\(\s*\))?', '', t)
    t = sub(r'\bDEFAULT\s+CURRENT_DATE\b(\s*\(\s*\))?', "DEFAULT '2025-12-31'", t)
    t = sub(r'\bDEFAULT\s+(?:CURRENT_TIMESTAMP\b(\s*\(\s*\))?|NOW\s*\(\s*\))', "DEFAULT '2025-12-31 00:00:00'", t)
    t = sub(r'\bCURRENT_DATE\b(\s*\(\s*\))?', 'CURDATE()', t)
    t = sub(r'\bCURRENT_TIMESTAMP\b(\s*\(\s*\))?', 'NOW()', t)
    t = sub(r'\bEXTRACT\s*\(\s*' + UNIT + r'\s+FROM\b', r'\1(', t)
    t = sub(r'\bTIMESTAMPDIFF\s*\(\s*' + UNIT + r'\s*,', r"TIMESTAMPDIFF('\1',", t)
    again = None
    while again != t:
        again = t
        t = sub('(' + OP + r')\s*([+-])\s*INTERVAL\s+' + AMOUNT + r'\s+' + UNIT + r'\b', lambda m: "DATE_%s(%s, %s, '%s')" % ('ADD' if m[2] == '+' else 'SUB', m[1], m[3], m[4]), t, count=1)
    t = sub(r',\s*INTERVAL\s+' + AMOUNT + r'\s+' + UNIT + r'\b', r", \1, '\2'", t)
    t = sub(r'\bRLIKE\b', 'REGEXP', t.replace('&&', ' AND '))
    t = sub(r'(\w+|[)\x02])\s+MOD\s+(?=(\w+|\x01))', lambda m: m[0] if NOT_VALUE.match(m[1]) or NOT_VALUE.match(m[2]) else m[1] + ' % ', t)
    def div(m):
        if NOT_VALUE.match(m[2]) or NOT_VALUE.match(m[3]):
            return m[0]
        if m[1]:
            raise ValueError('GageQuery needs brackets here: write (a * b) DIV c, so it is clear what is divided.')
        return 'INTDIV(%s, %s)' % (m[2], m[3])
    again = None
    while again != t:
        again = t
        t = sub(r'([*/%]\s*)?(' + OP + r')\s+DIV\s+(' + OP + ')', div, t, count=1)
    t = t.replace('/', '*1.0/')   # MySQL division keeps decimals (7 / 2 = 3.5); SQLite drops them for whole numbers
    t = sub(r'\bGROUP_CONCAT\s*(' + PAREN + ')', group_concat, t)
    t = sub(r'^(\s*INSERT)\s+IGNORE\b(\s+INTO\b)?', r'\1 OR IGNORE INTO', t)
    parts = re.split(r'\bON\s+DUPLICATE\s+KEY\s+UPDATE\b', t, maxsplit=1, flags=re.I)
    if len(parts) == 2:
        t = parts[0] + 'ON CONFLICT DO UPDATE SET' + sub(r'\bVALUES\s*\(\s*([^()\s]+)\s*\)', r'excluded.\1', parts[1])
    if re.match(r'\s*CREATE\s+(TEMPORARY\s+)?TABLE\b', t, re.I):   # INTEGER keys number themselves in SQLite
        t = sub(r'\b(?:TINY|SMALL|MEDIUM|BIG)?INT(?:EGER)?(?:\s*\(\s*\d+\s*\))?(?:\s+UNSIGNED)?(?=[^,]*\bAUTO_INCREMENT\b(?!\s*=))', 'INTEGER', t)
    t = sub(r'\bAUTO_INCREMENT\b(\s*=\s*\d+)?', '', sub(r'\bENGINE\s*=\s*\w+', '', t))
    return re.sub('\x01(\\d+)\x02', lambda m: keep[int(m[1])], t)


def rewrite(st):
    t = st.strip()
    if re.match(r'SHOW\s+TABLES$', t, re.I):
        return "SELECT name AS table_name FROM sqlite_master WHERE type IN ('table','view') AND name NOT LIKE 'sqlite_%' ORDER BY name"
    m = re.match(r'(?:DESCRIBE|DESC|SHOW\s+COLUMNS\s+FROM)\s+`?([A-Za-z_]\w*)`?$', t, re.I)
    if m:
        return ("SELECT name AS Field, type AS Type, CASE WHEN \"notnull\"=1 THEN 'NO' ELSE 'YES' END AS \"Null\", "
                "CASE WHEN pk>0 THEN 'PRI' ELSE '' END AS \"Key\" FROM pragma_table_info('%s')" % m.group(1))
    m = re.match(r'TRUNCATE\s+(?:TABLE\s+)?`?([A-Za-z_]\w*)`?$', t, re.I)
    if m:   # SQLite has no TRUNCATE; for checking results, emptying the table is the same
        return 'DELETE FROM %s' % m.group(1)
    t = re.sub(r'^START\s+TRANSACTION', 'BEGIN', t, flags=re.I)
    t = re.sub(r'^EXPLAIN\s+(SELECT|WITH)', r'EXPLAIN QUERY PLAN \1', t, flags=re.I)
    t = re.sub(r'\bAS\s+(?:SIGNED|UNSIGNED)\b', 'AS INTEGER', t, flags=re.I)
    m = re.match(r'CREATE\s+OR\s+REPLACE\s+VIEW\s+(\w+)', t, re.I)
    if m:
        t = 'DROP VIEW IF EXISTS %s; ' % m.group(1) + re.sub(r'CREATE\s+OR\s+REPLACE\s+VIEW', 'CREATE VIEW', t, count=1, flags=re.I)
    return mysql_syntax(t)


def split_sql(sql):
    out, cur, q, i = [], '', None, 0
    while i < len(sql):
        ch = sql[i]
        if q:
            cur += ch
            if ch == q: q = None
        elif ch == "'":
            q = ch; cur += ch
        elif sql.startswith('--', i):
            j = sql.find('\n', i); i = len(sql) if j < 0 else j; continue
        elif ch == ';':
            if cur.strip(): out.append(cur.strip())
            cur = ''
        else:
            cur += ch
        i += 1
    if cur.strip(): out.append(cur.strip())
    return out


def run(c, sql, quiet=False):
    cur = c.cursor()
    res = None
    for s in split_sql(sql):
        t = rewrite(s)
        try:
            if t.upper().startswith('DROP VIEW IF EXISTS') and '; ' in t:
                a, b = t.split('; ', 1); cur.execute(a); cur.execute(b)
            else:
                cur.execute(t)
        except Exception:
            if quiet: continue
            raise
        if cur.description:
            res = ([d[0] for d in cur.description], cur.fetchall())
    return res


# ---------------------------------------------------------------- concepts from the curriculum
curr = json.load(open(os.path.join(ROOT, 'content', 'concepts.json'), encoding='utf-8'))


if '--sql' in sys.argv:   # tests: run the queries on stdin (a JSON list) on ShopCorp, to compare with the browser engine
    out = []
    for q in json.load(sys.stdin):
        try:
            r = run(connect('sales'), q); out.append(r[1] if r else None)
        except Exception as err:
            out.append('ERROR ' + str(err))
    print(json.dumps(out)); sys.exit()


def split_def(text):
    text = ' '.join(text.split())
    m = re.match(r'(.+?\.)\s+(.*)', text)
    return (m[1], m[2]) if m else (text, '')


def concepts_for(mod):
    out = []
    for wk in mod['concept_weeks']:
        for c in curr[wk - 1]['concepts']:
            what, why = split_def(c['def'])
            out.append(dict(term=c['term'], what=what, whenWhy=why))
    for c in mod.get('extra_concepts', []):
        out.append(c)
    return out


# ---------------------------------------------------------------- assemble + verify
problems = []
digests = {}
whole_checked = 0


def _norm(x):
    if isinstance(x, float):
        return int(x) if x.is_integer() else float('%.9g' % x)
    return x


def digest(r, ordered):
    """A short fingerprint of a model answer's values. Unordered answers are sorted first, so SQLite versions agree."""
    rows = [json.dumps([_norm(x) for x in row], ensure_ascii=False) for row in (r[1] if r else [])]
    if not ordered:
        rows.sort()
    return hashlib.sha1(chr(10).join(rows).encode('utf-8')).hexdigest()[:16]
modules = []
def check_text(rules, sql):
    bare = re.sub(r'--[^\n]*', '', sql)
    bad = []
    for pat, msg in rules.get('forbid', []) and [rules['forbid']] or []:
        if re.search(pat, bare, re.I): bad.append('forbid hit: ' + pat)
    for pat, msg in rules.get('require', []) or []:
        if not re.search(pat, bare, re.I): bad.append('require missing: ' + pat)
    return bad


# Course order. Ids are permanent (progress, analytics and ratings use them); the number learners see is the position.
COURSE = (M0, M1, M15, M2, M3, M4, M5, M6, M7, M8, M9, M10, M11, M12, M13, M16, M14)
for number, mod in enumerate(COURSE):
    m = dict(id=mod['id'], number=number, phase=mod['phase'], title=mod['title'], minutes=mod['minutes'],
             objectives=mod['objectives'], concepts=concepts_for(mod), examples=[], exercises=[],
             capstone=bool(mod.get('capstone')), dialects=mod.get('dialects', []))
    for d in m['dialects']:
        missing = [k for k in ('topic', 'mysql', 'postgres', 'sqlserver') if not d.get(k)]
        if missing:
            problems.append('%s dialect card %r is missing %s' % (mod['id'], d.get('topic'), missing))
    for i, ex in enumerate(mod['examples'], 1):
        e = dict(id='%s-x%02d' % (mod['id'], i), title=ex['title'], level=ex['level'], explanation=ex['explanation'],
                 tryIt=ex.get('tryIt'), visual=ex.get('visual'), v=ex['v'], ref=bool(ex.get('ref')))
        pre = ex.get('pre')
        if pre: e['pre'] = pre
        for ds in DS:
            if ds not in ex['v']:
                problems.append('%s missing %s' % (e['id'], ds)); continue
            if e['ref']: continue
            try:
                c = connect(ds)
                if pre: run(c, pre[ds] if isinstance(pre, dict) else pre, quiet=True)
                sqlx = ex['v'][ds]
                if 'fails on purpose' in (ex.get('tryIt') or ''):
                    stmts = split_sql(sqlx); run(c, ';\n'.join(stmts[:-1]) + ';')
                    try:
                        run(c, stmts[-1]); problems.append('%s %s: expected the last statement to fail' % (e['id'], ds))
                    except Exception:
                        pass
                    continue
                r = run(c, sqlx)
                if r is not None and not r[1] and 'NOT IN' not in sqlx:
                    problems.append('%s %s: example returned no rows' % (e['id'], ds))
            except Exception as err:
                problems.append('%s %s: ERROR %s' % (e['id'], ds, err))
        m['examples'].append(e)
    for i, ex in enumerate(mod['exercises'], 1):
        e = dict(id='%s-e%02d' % (mod['id'], i), level=ex['level'], concepts=ex['concepts'], orderMatters=ex['order'],
                 hint2=ex['hint2'], explain=ex['explain'], v={})
        for ds in DS:
            if ds not in ex['v']:
                problems.append('%s missing %s' % (e['id'], ds)); continue
            raw = ex['v'][ds]
            if isinstance(raw, tuple):
                story, task, cols, sql = raw; raw = dict(story=story, task=task, cols=cols, sql=sql)
            v = {k: raw[k] for k in raw if raw[k] is not None}
            try:
                c = connect(ds)
                if v.get('pre'): run(c, v['pre'], quiet=True)
                r = run(c, v['sql'])
                if v.get('verify'): r = run(c, v['verify'])
                n = len(r[1]) if r else 0
                lim = 500 if v.get('verify') else 50
                if not (1 <= n <= lim):
                    problems.append('%s %s: %d rows' % (e['id'], ds, n))
                if r:
                    if not v.get('cols'): v['cols'] = r[0]
                    if [x.lower() for x in r[0]] != [x.lower() for x in v['cols']]:
                        problems.append('%s %s: columns %s != %s' % (e['id'], ds, r[0], v['cols']))
                v['rows'] = n
                if re.search(r'\b(?:100|1|2)\.0\b', v['sql']):
                    whole_checked += 1
                    c4 = connect(ds)
                    if v.get('pre'): run(c4, v['pre'], quiet=True)
                    ra = run(c4, re.sub(r'\b(100|1|2)\.0\b', r'\1', v['sql']))
                    if v.get('verify'): ra = run(c4, v['verify'])
                    same = ex['order'] and not v.get('verify')
                    if digest(ra, same) != digest(r, same):
                        problems.append('%s %s: with whole numbers (100 instead of 100.0) the answer gives different values' % (e['id'], ds))
                digests['%s@%s' % (e['id'], ds)] = digest(r, ex['order'] and not v.get('verify'))
                if ex['order'] and not v.get('verify'):
                    c2 = connect(ds); c2.execute('PRAGMA reverse_unordered_selects = ON')
                    if v.get('pre'): run(c2, v['pre'], quiet=True)
                    r2 = run(c2, v['sql'])
                    if r2 and r2[1] != r[1]:
                        problems.append('%s %s: ORDER BY is not deterministic' % (e['id'], ds))
                bad = check_text(v, v['sql'])
                if bad: problems.append('%s %s: %s' % (e['id'], ds, bad))
                if v.get('verify'):
                    c3 = connect(ds)
                    if v.get('pre'): run(c3, v['pre'], quiet=True)
                    try:
                        r0 = run(c3, v['verify'])
                    except Exception:
                        r0 = None
                    if r0 and r0[1] == r[1] and 'ROLLBACK' not in v['sql']:
                        problems.append('%s %s: verify gives the same result before the solution runs' % (e['id'], ds))
            except Exception as err:
                problems.append('%s %s: ERROR %s' % (e['id'], ds, err))
            e['v'][ds] = v
        m['exercises'].append(e)
    modules.append(m)

datasets = {}
for ds in DS:
    c = connect(ds)
    tables = [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY rowid")]
    meta = dict(META[ds])
    meta['id'] = ds
    meta['rowCounts'] = {t: c.execute('SELECT COUNT(*) FROM ' + t).fetchone()[0] for t in tables}
    meta['sql'] = open(os.path.join(DATA, ds + '.sql'), encoding='utf-8').read()
    datasets[ds] = meta

os.makedirs(OUT, exist_ok=True)
json.dump(dict(modules=modules, datasets=datasets, order=DS), open(os.path.join(OUT, 'content.json'), 'w', encoding='utf-8'), ensure_ascii=False)
n_ex = sum(len(m['examples']) for m in modules); n_ez = sum(len(m['exercises']) for m in modules)
report = dict(modules=len(modules), examples=n_ex, exercises=n_ez, datasets=len(DS),
              queries_checked=(n_ex + n_ez) * len(DS), whole_number_variants=whole_checked, sqlite=sqlite3.sqlite_version, problems=problems)
json.dump(report, open(os.path.join(OUT, 'verify_report.json'), 'w', encoding='utf-8'), indent=1)
# Values of every model answer; tests/test_content.py compares them with tests/expected_results.json.
json.dump(digests, open(os.path.join(OUT, 'results_digest.json'), 'w', encoding='utf-8'), indent=0, sort_keys=True)
print('modules', len(modules), 'examples', n_ex, 'exercises', n_ez, 'queries checked', report['queries_checked'])
print('problems', len(problems))
for p in problems:
    print('  ', p)
if problems:
    sys.exit(1)
