"""Content and dataset checks that need no browser (fast; run with `npm run test:fast`)."""
import filecmp, json, os, subprocess, sys
import pytest
from conftest import BUILD, ROOT, need

DATASETS = ['sales', 'sport', 'fashion', 'politics', 'finance', 'healthcare']


def test_every_query_verified():
    report = json.load(open(need(os.path.join(BUILD, 'verify_report.json')), encoding='utf-8'))
    assert report['problems'] == [], '\n'.join(report['problems'])
    assert report["modules"] == 17 and report['datasets'] == len(DATASETS)
    assert report['queries_checked'] == (report['examples'] + report['exercises']) * len(DATASETS)


def test_dataset_order(content):
    assert content['order'] == DATASETS
    for ds in DATASETS:
        meta = content['datasets'][ds]
        assert meta['today'] == '2025-12-31', 'all datasets share one fixed "today" so date answers never drift'
        assert all(n > 0 for n in meta['rowCounts'].values()), ds


def test_ids_unique_and_every_exercise_has_all_six_datasets(content):
    seen = set()
    for m in content['modules']:
        assert m['concepts'], m['id'] + ' has no concepts'
        for e in m['exercises']:
            assert e['id'] not in seen, 'duplicate exercise id ' + e['id']
            seen.add(e['id'])
            assert sorted(e['v']) == sorted(DATASETS), e['id']
            for ds, v in e['v'].items():
                assert v.get('sql', '').strip(), '%s %s has no model answer' % (e['id'], ds)


STAGING = {'sales': 'web_signups', 'sport': 'fan_signups', 'fashion': 'newsletter_signups', 'politics': 'volunteer_signups',
           'finance': 'loan_applications', 'healthcare': 'patient_intake'}


def test_every_dataset_has_its_messy_signup_table(content):
    # Module 13 depends on these raw import tables and on the planted problems in them.
    for ds, table in STAGING.items():
        assert content['datasets'][ds]['rowCounts'].get(table) == 45, ds


def test_capstone_and_start_modules(content):
    mods = {m['id']: m for m in content['modules']}
    assert mods['m00']['number'] == 0 and mods['m14']['capstone'] and not mods['m13']['capstone']
    assert len(mods['m14']['exercises']) == 6 and not mods['m14']['examples']


def test_generated_datasets_are_reproducible(tmp_path):
    subprocess.run([sys.executable, os.path.join(ROOT, 'datasets', 'generate.py'), str(tmp_path)], check=True, capture_output=True)
    for ds in DATASETS[1:]:
        assert filecmp.cmp(tmp_path / (ds + '.sql'), os.path.join(ROOT, 'datasets', ds + '.sql'), shallow=False), \
            ds + '.sql differs from the generator output. Commit the regenerated file (npm run data) or revert the generator.'


def test_built_pages():
    page = open(need(os.path.join(ROOT, 'dist', 'index.html')), encoding='utf-8').read()
    frag = open(need(os.path.join(BUILD, 'gagequery.artifact.html')), encoding='utf-8').read()
    assert page.startswith('<!doctype html>') and '<title>GageQuery</title>' in page
    assert '<html' not in frag and '<body' not in frag, 'artifact fragment must not carry its own document skeleton'
    assert 'QueryCraft' not in page, 'old product name leaked into the build'
    assert len(page.encode()) < 8 * 1024 * 1024
    for f in ('favicon.svg', 'favicon-32.png', 'apple-touch-icon.png', '_headers', 'robots.txt'):
        assert os.path.exists(os.path.join(ROOT, 'dist', f)), f


def test_page_has_no_remote_resources_and_carries_its_own_csp():
    page = open(need(os.path.join(ROOT, 'dist', 'index.html')), encoding='utf-8').read()
    assert 'googleapis' not in page and 'gstatic' not in page, 'fonts must be bundled, not loaded from a font host'
    head = page.split('</head>')[0]
    assert 'http-equiv="Content-Security-Policy"' in head, 'hosts without header support (GitHub Pages) rely on the meta policy'
    meta = head.split('http-equiv="Content-Security-Policy" content="')[1].split('"')[0]
    assert "default-src 'none'" in meta and "script-src 'self' 'unsafe-inline'" in meta and 'frame-ancestors' not in meta
    directives = {d.split()[0]: d.split()[1:] for d in meta.split('; ')}
    remote = {k: sorted(x for x in v if x.startswith('http')) for k, v in directives.items()}
    ga = ['https://*.google-analytics.com', 'https://*.analytics.google.com', 'https://*.googletagmanager.com']
    assert remote == {'default-src': [], 'script-src': ['https://*.googletagmanager.com'], 'style-src': [], 'font-src': [],
                      'img-src': sorted(['https://gagequery.goatcounter.com', ga[0], ga[2]]), 'connect-src': sorted(ga),
                      'worker-src': [], 'base-uri': [], 'form-action': []}, 'only the visit counter and consented Google Analytics may be remote'
    assert 'analytics-endpoint' not in head, 'a normal build has no counter; only a build given GOATCOUNTER_URL does'
    assert 'ga-measurement-id' not in head, 'a normal build has no Google Analytics; only a build given GA_MEASUREMENT_ID does'
    headers = open(need(os.path.join(ROOT, 'public', '_headers')), encoding='utf-8').read()
    assert 'googleapis' not in headers and "frame-ancestors 'none'" in headers



def test_modules_are_numbered_by_course_order(content):
    ids = [m['id'] for m in content['modules']]
    assert [m['number'] for m in content['modules']] == list(range(len(ids))), 'the number shown is the position in the course'
    assert ids[:4] == ['m00', 'm01', 'm15', 'm02'], 'Creating and Changing Tables comes straight after Getting Started'
    assert content['modules'][-1]['capstone'], 'the capstone stays last'


def test_postgresql_snippets_on_dialect_cards_really_run():
    import shutil
    if not shutil.which('node') or not os.path.isdir(os.path.join(ROOT, 'node_modules', '@electric-sql', 'pglite')):
        pytest.skip('needs node and the PGlite dev dependency (npm ci)')
    out = subprocess.run(['node', os.path.join(ROOT, 'tests', 'check_dialects.mjs')], capture_output=True, text=True, encoding='utf-8', timeout=300)
    assert out.returncode == 0, out.stderr[-2000:]
    result = json.loads(out.stdout.strip().splitlines()[-1])
    assert result['problems'] == [], result['problems']
    assert result['checked'] >= 6


def test_model_answer_values_match_the_saved_results():
    """Row counts are not enough: a model answer can return the right number of rows with wrong values.
    If a change is meant to alter answers, copy build/results_digest.json to tests/expected_results.json
    and say in the commit which exercises changed and why."""
    got = json.load(open(need(os.path.join(BUILD, 'results_digest.json')), encoding='utf-8'))
    want = json.load(open(os.path.join(ROOT, 'tests', 'expected_results.json'), encoding='utf-8'))
    assert sorted(got) == sorted(want), 'exercises added or removed: update tests/expected_results.json'
    changed = sorted(k for k in want if got[k] != want[k])
    assert changed == [], 'model answers whose values changed: ' + ', '.join(changed)


@pytest.mark.parametrize('ds', DATASETS)
def test_text_comparisons_ignore_case_like_mysql(ds):
    """MySQL's default collation ignores case, so every text column is declared COLLATE NOCASE."""
    import re, sqlite3
    c = sqlite3.connect(':memory:')
    c.executescript(open(os.path.join(ROOT, 'datasets', ds + '.sql'), encoding='utf-8').read())
    loose = []
    for (name, sql) in c.execute("SELECT name, sql FROM sqlite_master WHERE type = 'table'"):
        for col in c.execute('SELECT name, type FROM pragma_table_info(?)', (name,)):
            if re.match(r'(VAR)?CHAR|TEXT', col[1], re.I) and not re.search(r'\b%s\s+\w+(\s*\(\s*\d+\s*\))?\s+COLLATE\s+NOCASE' % re.escape(col[0]), sql, re.I):
                loose.append('%s.%s' % (name, col[0]))
    # digits, dates and money-as-text in the sign-up tables: case never matters there
    allowed = {'phone', 'signup_date', 'sku', 'diagnosis_code', 'first_order_value', 'membership_fee', 'pledge_amount', 'amount_requested', 'deposit_paid'}
    assert [x for x in loose if x.split('.')[1] not in allowed] == [], ds


def test_sales_matches_text_in_any_case():
    import sqlite3
    c = sqlite3.connect(':memory:')
    c.executescript(open(os.path.join(ROOT, 'datasets', 'sales.sql'), encoding='utf-8').read())
    assert c.execute("SELECT COUNT(*) FROM customers WHERE country = 'usa'").fetchone()[0] == 16


def test_shared_links_get_a_title_description_and_image():
    import struct
    page = open(need(os.path.join(ROOT, 'dist', 'index.html')), encoding='utf-8').read()
    head = page.split('</head>')[0]
    for tag in ('og:type', 'og:site_name', 'og:url', 'og:title', 'og:description', 'og:image', 'og:image:width', 'og:image:height', 'twitter:card'):
        assert '"%s"' % tag in head, tag
    assert 'content="https://gagequery.pages.dev/og-image.png"' in head
    assert 'real-world datasets' not in page, 'the datasets are invented: call them realistic'
    png = open(os.path.join(ROOT, 'dist', 'og-image.png'), 'rb').read()
    assert png[:8] == b'\x89PNG\r\n\x1a\n' and struct.unpack('>II', png[16:24]) == (1200, 627)
    assert len(png) < 5 * 1024 * 1024, 'LinkedIn rejects share images over 5 MB'


def test_verifier_behaves_like_mysql():
    from mysql_cases import CASES
    out = subprocess.run([sys.executable, '-X', 'utf8', os.path.join(ROOT, 'scripts', 'build_content.py'), '--sql'], input=json.dumps([q for q, _ in CASES]),
                         capture_output=True, text=True, encoding='utf-8', check=True).stdout
    for (sql, want), got in zip(CASES, json.loads(out)):
        assert (want in got if isinstance(want, str) else got == want), '%s\nwanted %r\ngot    %r' % (sql, want, got)
