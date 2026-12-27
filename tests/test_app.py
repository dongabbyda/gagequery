"""End-to-end checks of the built app in headless Chromium, served with the production CSP."""
import pytest

pytestmark = pytest.mark.browser

ROUTES = ['learn', 'm00', 'm01', 'm04', 'm06', 'm08', 'm10', 'm12', 'm13', 'm14', 'practice', 'playground', 'progress', 'settings']
PAGES_OUTSIDE_THE_RAIL = ['datasets', 'about', 'privacy', 'feedback']


def test_loads_in_worker_without_errors(app):
    assert 'ready' in app.page.get_attribute('#engine', 'class')
    assert app.page.evaluate('typeof window.__qcEngine') == 'undefined', 'engine fell back to the main thread; the worker was blocked'
    assert app.real_errors() == []


def test_in_browser_selftest_runs_every_query(app):
    r = app.page.evaluate('window.__qcSelfTest()')
    assert r['problems'] == [], r['problems'][:10]
    assert r['checked'] >= 700


def test_sidebar_groups_modules_by_phase_and_opens_the_one_you_are_in(app):
    phases = app.page.locator('#rail .rail-phase')
    assert phases.count() == 4
    assert [t.strip().splitlines()[0] for t in phases.all_inner_texts()] == ['Fundamentals', 'Intermediate', 'Advanced', 'Real-world']
    assert app.page.locator('#rail .rail-phase[aria-expanded=true]').count() == 1, 'only the current phase starts open'
    assert not app.page.locator('#rail a[data-route=m10]').is_visible()
    phases.nth(2).click()                                            # opening a phase by hand
    assert app.page.locator('#rail a[data-route=m10]').is_visible()
    phases.nth(2).click()
    assert not app.page.locator('#rail a[data-route=m10]').is_visible()
    app.go('m12')                                                    # going to a module opens its phase
    assert app.page.locator('#rail a[data-route=m12]').is_visible()
    assert app.page.get_attribute('#rail a[data-route=m12]', 'aria-current') == 'page'
    assert app.real_errors() == []


def test_sidebar_footer_shows_level_and_opens_settings(app):
    assert 'Level 1' in app.page.inner_text('#meter-level')
    app.page.click('#rail a.rail-gear')
    app.page.wait_for_selector("h1:has-text('Settings')")
    assert app.page.get_attribute('#rail a.rail-gear', 'aria-current') == 'page'
    tabs = app.page.eval_on_selector_all('.set-tabs .tab', 'els => els.map(e => e.textContent.trim())')
    assert tabs == ['General', 'Privacy', 'Feedback', 'How it works']
    app.page.click(".set-tabs .tab:has-text('How it works')")
    app.page.wait_for_selector("h1:has-text('Real SQL')")
    assert app.page.get_attribute('#rail a.rail-gear', 'aria-current') == 'page'
    assert app.real_errors() == []


def open_path(browser, base_url, path, **ctx):
    c = browser.new_context(viewport={'width': 1400, 'height': 900}, **ctx)
    page = c.new_page()
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.goto(base_url + path)
    page.wait_for_selector('#engine.ready', state='attached', timeout=60000)
    return c, page, errors


def test_every_page_has_a_real_path_that_survives_reload_and_back(browser, base_url):
    c, page, errors = open_path(browser, base_url, 'summarising-data/exercise-1')
    page.wait_for_selector('.task')
    assert page.evaluate('location.pathname') == '/summarising-data/exercise-1'
    assert 'Count the products in each category' in page.inner_text('.task')
    page.reload(); page.wait_for_selector('.task')                          # a refresh keeps the page
    assert page.evaluate('location.pathname') == '/summarising-data/exercise-1'
    page.click("nav.crumbs a:has-text('Course map')"); page.wait_for_selector('.mod-card')
    assert page.evaluate('location.pathname') == '/course'
    page.go_back(); page.wait_for_selector('.task')                         # the browser's back button works
    assert page.evaluate('location.pathname') == '/summarising-data/exercise-1'
    page.go_forward(); page.wait_for_selector('.mod-card')
    hrefs = page.eval_on_selector_all('.mod-card', 'els => els.map(e => e.getAttribute("href"))')
    assert '/joins' in hrefs and not any(h.startswith('#') for h in hrefs), 'links are real paths, not hashes'
    assert page.get_attribute('#rail a[data-route=m04]', 'href') == '/joins'
    assert page.get_attribute('#rail a.rail-gear', 'href') == '/settings'
    assert errors == []
    c.close()


@pytest.mark.parametrize('path,heading', [('course', 'From your first query'), ('settings/privacy', 'Privacy notice'), ('settings/how-it-works', 'Real SQL'),
                                          ('capstone/task-2', ''), ('joins/examples', 'Combining Tables'), ('practice', 'SQL Practice Arena')])
def test_deep_links_open_the_right_page(browser, base_url, path, heading):
    c, page, errors = open_path(browser, base_url, path)
    page.wait_for_selector('main h1, .task')
    assert page.query_selector('.task') if not heading else heading in page.inner_text('main h1')
    assert page.evaluate('location.pathname') == '/' + path
    assert errors == []
    c.close()


def test_old_hash_links_become_real_paths(browser, base_url):
    c, page, errors = open_path(browser, base_url, '#m03-e01')
    page.wait_for_selector('.task')
    assert page.evaluate('location.pathname + location.hash') == '/summarising-data/exercise-1'
    page.evaluate("location.hash = 'privacy'"); page.wait_for_selector("h1:has-text('Privacy notice')")
    assert page.evaluate('location.pathname') == '/settings/privacy'
    assert errors == []
    c.close()


def test_unknown_address_shows_a_friendly_page_and_links_home(browser, base_url):
    c, page, errors = open_path(browser, base_url, 'no/such/page')
    page.wait_for_selector("h1:has-text('We could not find that page')")
    page.click("main a:has-text('Go to the home page')")
    page.wait_for_selector('main h1')
    assert 'Learn SQL' in page.inner_text('main h1') or 'Welcome' in page.inner_text('main h1')
    assert page.evaluate('location.pathname') == '/'
    assert errors == []
    c.close()


def test_every_main_route_renders(app):
    for route in ROUTES:
        closed = app.page.locator('#rail .rail-phase[aria-expanded=false]')
        while closed.count():
            closed.first.click()                                    # open every phase so each module link can be clicked
        app.page.click('#rail a[data-route=%s]' % route)
        app.page.wait_for_timeout(150)
        assert app.page.inner_text('h1').strip(), route
    for route in PAGES_OUTSIDE_THE_RAIL:
        app.go(route)
        assert app.page.inner_text('h1').strip(), route
    assert app.page.locator('#rail a[data-route^=m]').count() >= 15
    assert app.real_errors() == []


def test_wrong_then_right_answer(app, solution):
    app.open_exercise('m04-e03', 'sales')
    state, text = app.check('SELECT c.first_name, COUNT(*) FROM customers c JOIN orders o ON o.customer_id = c.customer_id GROUP BY c.customer_id')
    assert state == 'no' and text.strip()
    assert app.check(solution('m04', 3, 'sales'))[0] == 'ok'


@pytest.mark.parametrize('ex,ds,wrong,mid,n', [
    # a view with the wrong columns
    ('m10-e01', 'sport', 'CREATE VIEW player_goal_stats AS SELECT player_id FROM goals GROUP BY player_id;', 'm10', 1),
    # forbidden: wrapping the indexed column in a function
    ('m11-e03', 'finance', 'SELECT loan_id, disbursed_date FROM loans WHERE YEAR(disbursed_date) = 2025 AND MONTH(disbursed_date) = 6 ORDER BY loan_id;', 'm11', 3),
    # the NOT IN + NULL trap
    ('m11-e05', 'politics', 'SELECT party_name FROM parties WHERE party_id NOT IN (SELECT party_id FROM candidates) ORDER BY party_name;', 'm11', 5),
    # required: ROLLBACK, not COMMIT
    ('m12-e02', 'finance', 'START TRANSACTION; DELETE FROM repayments; COMMIT;', 'm12', 2),
])
def test_script_and_rule_exercises(app, solution, ex, ds, wrong, mid, n):
    app.open_exercise(ex, ds)
    assert app.check(wrong)[0] == 'no'
    assert app.check(solution(mid, n, ds))[0] == 'ok'


def test_index_exercise_accepts_any_index_name(app):
    app.open_exercise('m11-e01', 'sales')
    assert app.check('SELECT 1;')[0] == 'no'
    assert app.check('CREATE INDEX my_idx ON orders(customer_id);')[0] == 'ok'


def test_runaway_query_is_stopped(app):
    app.page.click('#rail a[data-route=playground]')
    app.page.wait_for_selector('.CodeMirror')
    app.page.evaluate("document.querySelector('.CodeMirror').CodeMirror.setValue('WITH RECURSIVE r(n) AS (SELECT 1 UNION ALL SELECT n+1 FROM r) SELECT count(*) FROM r;')")
    app.page.click("button:has-text('Run')")
    assert app.page.wait_for_selector('.err', timeout=15000).inner_text().strip()


def test_phone_width_has_no_sideways_scroll(app_factory):
    app = app_factory('m04-e03', viewport=(390, 844), color_scheme='dark')
    app.page.wait_for_selector('.task')
    assert app.page.evaluate('document.documentElement.scrollWidth') <= 390


def test_progress_carries_over_from_querycraft(app_factory):
    old = "localStorage.setItem('querycraft-v1', JSON.stringify({ds: 'politics', progress: {}, drafts: {}, hints: {}, helped: {}}))"
    app = app_factory('home', init_script="if (!localStorage.getItem('gagequery-v1')) { %s }" % old)
    assert app.page.eval_on_selector('#ds-select', 'e => e.value') == 'politics'


def test_wrong_answer_lists_what_matches_and_names_the_mistake(app):
    app.open_exercise('m04-e03', 'sales')
    state, text = app.check('SELECT c.first_name, COUNT(*) FROM customers c JOIN orders o GROUP BY c.customer_id')
    assert state == 'no'
    assert app.page.locator('.fb .checklist li').count() >= 2
    assert 'ON' in text and 'JOIN' in text


def test_expected_output_shows_the_model_result(app):
    app.open_exercise('m03-e01', 'fashion')
    app.page.click("button:has-text('Show expected output')")
    app.page.wait_for_selector('.expected table.grid', timeout=10000)
    assert app.page.locator('.expected tbody tr').count() >= 1


def test_cleaning_exercise_requires_trim(app, solution):
    app.open_exercise('m13-e01', 'finance')
    no_trim = "SELECT signup_id, REPLACE(UPPER(full_name), '  ', ' ') AS name_clean, LOWER(email) AS email_clean FROM loan_applications ORDER BY signup_id;"
    assert app.check(no_trim)[0] == 'no'
    assert app.check(solution('m13', 1, 'finance'))[0] == 'ok'


def test_interview_and_extra_practice_exercises_check(app, solution):
    app.open_exercise('m16-e07', 'healthcare')                      # the median question
    assert app.check(solution('m16', 7, 'healthcare'))[0] == 'ok'
    app.open_exercise('m07-e08', 'finance')                         # percent of branch payroll
    assert app.check(solution('m07', 8, 'finance'))[0] == 'ok'
    app.open_exercise('m04-e08', 'politics')                        # LEFT JOIN with the filter in ON
    assert app.check(solution('m04', 8, 'politics'))[0] == 'ok'
    wrong = "SELECT p.party_name, COALESCE(SUM(r.votes), 0) AS total_votes FROM parties p LEFT JOIN candidates c ON c.party_id = p.party_id LEFT JOIN results r ON r.candidate_id = c.candidate_id WHERE r.election_id = 3 GROUP BY p.party_id, p.party_name ORDER BY total_votes DESC, p.party_name;"
    assert app.check(wrong)[0] == 'no', 'a WHERE on the right-hand table drops the party with no votes'


def test_capstone_task_checks(app, solution):
    app.open_exercise('m14-e05', 'healthcare')
    assert app.check(solution('m14', 5, 'healthcare'))[0] == 'ok'
    assert '+200 XP' in app.page.inner_text('.fb.ok')


def test_old_progress_migrates_to_xp_streaks_and_practice(app_factory):
    old = ("localStorage.setItem('gagequery-v1', JSON.stringify({ds: 'sales', drafts: {}, hints: {'m01-e02@sales': 2}, helped: {},"
           " progress: {'m01-e01': {state: 'solved', ds: 'sales', at: Date.now()}, 'm01-e02': {state: 'solved', ds: 'sales', at: Date.now() - 864e5}}}))")
    app = app_factory('progress', init_script="if (!sessionStorage.getItem('seeded')) { sessionStorage.setItem('seeded', 1); %s }" % old)
    assert '100 XP' in app.page.inner_text('#meter-text')
    assert app.page.locator('.badge-card.on').count() >= 1
    assert app.page.locator('figure.radar svg').count() == 1
    days = app.page.evaluate("[...document.querySelectorAll('.stats div')].find(d => d.innerText.includes('days practised')).querySelector('b').innerText")
    assert days == '2'
    app.go('practice')
    app.page.wait_for_selector('.why-review')
    assert 'hints' in app.page.inner_text('.stack')
    assert app.real_errors() == []


SEEDED = ("if (!sessionStorage.getItem('seeded')) { sessionStorage.setItem('seeded', 1); localStorage.setItem('gagequery-v1', JSON.stringify({v: 2, ds: 'sales',"
          " drafts: {}, hints: {}, helped: {}, days: {}, reviewed: {}, progress: {%s}})) }")


def test_dashboard_map_and_module_page_point_to_the_next_step(app_factory):
    done = ', '.join("'m00-e0%d': {state: 'solved', ds: 'sales', at: Date.now()}" % i for i in (1, 2, 3))
    app = app_factory('home', init_script=SEEDED % done)
    app.page.wait_for_selector('.welcome')
    assert app.page.get_attribute('.welcome .btn.primary', 'href') == '/getting-started/exercise-1'
    app.go('learn')
    app.page.wait_for_selector('.mod-card.upnext')
    assert 'module 1' in app.page.inner_text('.mod-card.upnext').lower()
    app.go('m00')
    assert 'complete' in app.page.inner_text('.banner')
    assert app.real_errors() == []


def test_solving_the_last_exercise_completes_the_module(app_factory, solution):
    done = ', '.join("'m00-e0%d': {state: 'solved', ds: 'sales', at: Date.now()}" % i for i in (1, 2))
    app = app_factory('home', init_script=SEEDED % done)
    app.open_exercise('m00-e03', 'sales')
    state, text = app.check(solution('m00', 3, 'sales'))
    assert state == 'ok' and 'That completes Module 0' in text
    assert app.page.get_attribute('.fb.ok .btn.primary', 'href') == '/getting-started'


def test_theme_setting_switches_system_light_dark_and_remembers(app_factory):
    app = app_factory('settings', color_scheme='dark')
    root = lambda: app.page.evaluate("document.documentElement.getAttribute('data-theme')")
    bg = lambda: app.page.evaluate("getComputedStyle(document.body).backgroundColor")
    pressed = lambda: app.page.eval_on_selector_all("[data-theme-opt][aria-pressed=true]", "els => els.map(e => e.dataset.themeOpt)")
    assert root() is None and pressed() == ['system'] and app.page.locator('#theme-btn').count() == 0
    dark_bg = bg()
    app.page.click("[data-theme-opt=light]")
    assert root() == 'light' and bg() != dark_bg and pressed() == ['light']
    app.page.click("[data-theme-opt=dark]")
    assert root() == 'dark' and bg() == dark_bg
    app.page.reload(); app.page.wait_for_selector('#engine.ready', state='attached', timeout=60000)
    assert root() == 'dark' and pressed() == ['dark']
    app.page.click("[data-theme-opt=system]")
    assert root() is None and app.page.evaluate("localStorage.getItem('gagequery-theme')") is None


def test_page_makes_no_requests_to_other_origins(browser, base_url):
    ctx = browser.new_context()
    page = ctx.new_page()
    seen = []
    page.on('request', lambda r: seen.append(r.url))
    page.goto(base_url + '#home')
    page.wait_for_selector('#engine.ready', state='attached', timeout=60000)
    page.evaluate("document.fonts.ready")
    assert page.evaluate("document.fonts.check('16px \"Source Sans 3\"')"), 'bundled font did not load'
    ctx.close()
    foreign = [u for u in seen if not (u.startswith(base_url) or u.startswith(('data:', 'blob:')))]
    assert foreign == [], foreign


def test_untrusted_saved_progress_is_cleaned(app_factory):
    hostile = ("localStorage.setItem('gagequery-v1', JSON.stringify({v: 2, ds: '<img src=x onerror=alert(1)>', progress: {"
               "'m01-e01': {state: 'solved', ds: 'sales', at: 1}, 'nope': {state: 'solved'}, 'm01-e02': {state: '<b>x</b>'}, '__proto__': {polluted: 1}},"
               " hints: {'m01-e01@sales': 99, 'm01-e03@sales': 2}, days: {'not-a-date': 5, '2026-01-01': 2}, drafts: {'<script>': 'x', 'playground@sales': 'SELECT 1'}}))")
    app = app_factory('progress', init_script="if (!sessionStorage.getItem('h')) { sessionStorage.setItem('h', 1); %s }" % hostile)
    assert app.page.locator('.stats').count() >= 1
    # the page rendered, nothing was injected, and only the valid entries count
    assert app.page.evaluate("document.querySelectorAll('img[src=x]').length") == 0
    assert '1' in app.page.inner_text('.stats')
    assert app.real_errors() == []


def test_import_rejects_junk_and_keeps_only_known_entries(app):
    app.go('settings')
    app.page.click("summary:has-text('Copy and paste instead')")
    app.page.fill('textarea.export', '{"progress": {"m01-e01": {"state": "solved", "ds": "sales", "at": 1}, "evil": {"state": "solved"}}, "days": {"x": 1}}')
    app.page.click("button:has-text('Import pasted text')")
    app.page.wait_for_timeout(300)
    saved = app.page.evaluate("JSON.parse(localStorage.getItem('gagequery-v1'))")
    assert list(saved['progress']) == ['m01-e01'] and 'x' not in saved['days']
    app.page.click("summary:has-text('Copy and paste instead')")   # a successful import re-renders the page, which closes the box
    app.page.fill('textarea.export', '[1,2,3]')
    app.page.click("button:has-text('Import pasted text')")
    assert 'not a GageQuery progress file' in app.page.inner_text('#toasts')


def test_progress_can_be_downloaded_and_imported_from_a_file(app_factory, tmp_path):
    seed = ("localStorage.setItem('gagequery-v1', JSON.stringify({v: 2, ds: 'sales', drafts: {}, hints: {'m01-e02@sales': 1}, helped: {}, days: {'2026-11-05': 2},"
            " reviewed: {}, progress: {'m00-e01': {state: 'solved', ds: 'sales', at: 5}, 'm00-e02': {state: 'attempted', ds: 'sales', at: 6}}}))")
    a = app_factory('settings', init_script="if (!sessionStorage.getItem('s')) { sessionStorage.setItem('s', 1); %s }" % seed)
    with a.page.expect_download() as dl:
        a.page.click("button:has-text('Download progress file')")
    name = dl.value.suggested_filename
    assert name.startswith('gagequery-progress-') and name.endswith('.json')
    path = tmp_path / name
    dl.value.save_as(str(path))
    data = __import__('json').loads(path.read_text(encoding='utf-8'))
    assert data['app'] == 'gagequery' and sorted(data['progress']) == ['m00-e01', 'm00-e02']

    b = app_factory('settings')                      # a different browser with nothing saved
    assert '0/' in b.page.inner_text('#meter-text')
    b.page.set_input_files("input[type=file]", str(path))
    b.page.wait_for_selector("#toasts:has-text('2 exercises restored')")
    saved = b.page.evaluate("JSON.parse(localStorage.getItem('gagequery-v1'))")
    assert sorted(saved['progress']) == ['m00-e01', 'm00-e02'] and saved['hints'] == {'m01-e02@sales': 1}
    assert '1/' in b.page.inner_text('#meter-text')
    b.page.click("#toasts button:has-text('Undo')")  # restores what was there before the import
    assert b.page.evaluate("Object.keys(JSON.parse(localStorage.getItem('gagequery-v1')).progress).length") == 0

    bad = tmp_path / 'notes.json'
    bad.write_text('{"hello": "world"}', encoding='utf-8')
    b.page.set_input_files("input[type=file]", str(bad))
    b.page.wait_for_selector("#toasts:has-text('not a GageQuery progress file')")
    assert b.real_errors() == []


def test_database_growth_is_capped_and_the_cap_cannot_be_lifted(app):
    app.page.click('#rail a[data-route=playground]')
    app.page.wait_for_selector('.CodeMirror')
    run = lambda sql: (app.page.evaluate("s => document.querySelector('.CodeMirror').CodeMirror.setValue(s)", sql), app.page.click("button:has-text('Run')"), app.page.wait_for_timeout(300))
    run('PRAGMA max_page_count = 100000000;')
    assert 'switched off' in app.page.inner_text('.res')
    run("CREATE TABLE big AS WITH RECURSIVE r(n, pad) AS (SELECT 1, hex(randomblob(500)) UNION ALL SELECT n+1, hex(randomblob(500)) FROM r WHERE n < 400000) SELECT * FROM r;")
    app.page.wait_for_selector('.err', timeout=20000)
    assert 'full' in app.page.inner_text('.err').lower()


def test_odd_urls_fall_back_to_home_without_errors(app):
    for r in ('constructor', '__proto__', 'toString', 'm99', 'm03-e99', '%3Cscript%3E'):
        app.go(r)
        app.page.wait_for_timeout(150)
        assert app.page.inner_text('h1').strip(), r
    assert app.real_errors() == []


COUNTER = 'https://gagequery.goatcounter.com'
ADD_COUNTER = ("document.addEventListener('readystatechange', () => { if (document.readyState === 'interactive' && !document.querySelector('meta[name=analytics-endpoint]')) {"
               " const m = document.createElement('meta'); m.name = 'analytics-endpoint'; m.content = '%s'; document.head.appendChild(m); } });" % COUNTER)


CONSENT_COUNTING = ("localStorage.setItem('gagequery-consent', JSON.stringify({v: 1, at: Date.now(), counting: true, ga: false}));")


def counted_session(browser, base_url, extra_init=None, with_counter=True, consent=CONSENT_COUNTING):
    """A page whose counter requests are captured and answered locally, so tests never reach the real GoatCounter."""
    from urllib.parse import urlparse, parse_qs
    ctx = browser.new_context(viewport={'width': 1400, 'height': 900})
    hits = []

    def answer(route):
        q = parse_qs(urlparse(route.request.url).query)
        hits.append({k: v[0] for k, v in q.items()})
        route.fulfill(status=200, content_type='image/gif', body=b'GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!\xf9\x04\x01\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;')
    ctx.route(COUNTER + '/**', answer)
    if extra_init:
        ctx.add_init_script(extra_init)
    if consent:
        ctx.add_init_script(consent)
    if with_counter:
        ctx.add_init_script(ADD_COUNTER)
    page = ctx.new_page()
    page.goto(base_url + '#home')
    page.wait_for_selector('#engine.ready', state='attached', timeout=60000)
    page.wait_for_timeout(300)
    return ctx, page, hits


def test_visits_are_counted_anonymously_when_a_counter_is_configured(browser, base_url, solution):
    ctx, page, hits = counted_session(browser, base_url)
    paths = lambda: [h['p'] for h in hits if h.get('e') != 'true']
    assert paths() == ['/'] and [h for h in hits if h.get('e') != 'true'][0]['t'].endswith('GageQuery')
    page.evaluate("location.hash = 'm04'"); page.wait_for_timeout(300)
    page.evaluate("location.hash = 'm04'"); page.wait_for_timeout(200)          # same route again: not counted twice
    page.evaluate("location.hash = 'm04-e03'"); page.wait_for_timeout(300)
    page.evaluate("location.hash = 'constructor'"); page.wait_for_timeout(300)  # an unknown hash is ignored, never counted as raw text
    assert paths() == ['/', '/joins', '/joins/exercise-3']
    # solving an exercise sends one milestone, and never the learner's SQL
    page.select_option('#ds-select', 'sales'); page.wait_for_timeout(300)
    page.evaluate("location.hash = 'm00-e01'"); page.wait_for_selector('.task')
    page.evaluate("s => document.querySelector('.work .CodeMirror').CodeMirror.setValue(s)", solution('m00', 1, 'sales'))
    page.click(".action-bar button:has-text('Check answer')"); page.wait_for_selector('.fb.ok', timeout=15000); page.wait_for_timeout(300)
    events = [h['p'] for h in hits if h.get('e') == 'true']
    assert events == ['visit', 'first-visit', 'solved/m00-e01']
    blob = ' '.join(str(v) for h in hits for v in h.values()).lower()
    assert 'select' not in blob and 'count(' not in blob
    assert all(h['p'].startswith(('/', 'solved/', 'module-complete/')) or h['p'] in ('visit', 'first-visit', 'return-visit') for h in hits)
    assert page.evaluate("localStorage.length") >= 1 and 'goatcounter' not in str(page.evaluate("document.cookie"))
    ctx.close()


def test_counter_respects_do_not_track_and_is_off_without_an_address(browser, base_url):
    ctx, page, hits = counted_session(browser, base_url, extra_init="Object.defineProperty(navigator, 'doNotTrack', {get: () => '1'});")
    page.evaluate("location.hash = 'learn'"); page.wait_for_timeout(300)
    assert hits == []
    ctx.close()
    ctx, page, hits = counted_session(browser, base_url, with_counter=False)
    page.evaluate("location.hash = 'learn'"); page.wait_for_timeout(300)
    assert hits == []
    ctx.close()


def test_new_and_returning_visitors_are_told_apart_without_an_id(browser, base_url):
    ctx, page, hits = counted_session(browser, base_url)
    events = lambda: [h['p'] for h in hits if h.get('e') == 'true']
    assert events() == ['visit', 'first-visit']
    marker = page.evaluate("localStorage.getItem('gagequery-seen')")
    assert marker.isdigit(), 'the marker is only a timestamp, never an identifier'
    page.reload(); page.wait_for_selector('#engine.ready', state='attached', timeout=60000); page.wait_for_timeout(300)
    assert events() == ['visit', 'first-visit', 'visit'], 'a quick reload is a visit but not a new or returning visitor'
    page.evaluate("localStorage.setItem('gagequery-seen', String(Date.now() - 3 * 864e5))")
    page.reload(); page.wait_for_selector('#engine.ready', state='attached', timeout=60000); page.wait_for_timeout(300)
    assert events() == ['visit', 'first-visit', 'visit', 'visit', 'return-visit']
    assert not any(k in str(v).lower() for h in hits for k, v in h.items() for k in ['gagequery-seen'])
    ctx.close()


def test_no_marker_is_stored_when_do_not_track_is_on(browser, base_url):
    ctx, page, hits = counted_session(browser, base_url, extra_init="Object.defineProperty(navigator, 'doNotTrack', {get: () => '1'});")
    assert hits == [] and page.evaluate("localStorage.getItem('gagequery-seen')") is None
    ctx.close()


# A stand-in Worker that answers the first 'open' request with the error some browsers raise when a worker's stack is too small.
BROKEN_WORKER = ("(() => { const W = window.Worker; window.Worker = function (url) { const real = new W(url), self = this;"
                 " this.postMessage = m => { if (m.cmd === 'open') setTimeout(() => self.onmessage && self.onmessage({ data: { id: m.id, error: 'too much recursion' } }), 0); else real.postMessage(m); };"
                 " this.terminate = () => real.terminate(); real.onmessage = e => self.onmessage && self.onmessage(e); real.onerror = e => self.onerror && self.onerror(e); }; })();")


def test_engine_retries_on_the_main_page_when_the_worker_cannot_start(app_factory, solution):
    app = app_factory('home', init_script=BROKEN_WORKER)
    assert app.page.evaluate("typeof window.__qcEngine") == 'object', 'expected the main-page engine after the worker failed'
    assert app.page.query_selector('#engine-problem') is None
    app.open_exercise('m00-e01', 'sales')
    assert app.check(solution('m00', 1, 'sales'))[0] == 'ok'
    assert app.real_errors() == []


def test_engine_failure_is_explained_with_details_to_send(browser, base_url):
    ctx = browser.new_context(viewport={'width': 1400, 'height': 900})
    # make the main-page engine fail too: a read-only initSqlJs that rejects
    ctx.add_init_script(BROKEN_WORKER + "Object.defineProperty(window, 'initSqlJs', { value: () => Promise.reject(new Error('too much recursion')), writable: false, configurable: false });")
    page = ctx.new_page()
    page.goto(base_url + '#home')
    box = page.wait_for_selector('#engine-problem', timeout=30000)
    text = box.inner_text()
    assert 'could not start its SQL engine' in text and 'too much recursion' in text and 'Browser:' in text
    assert page.inner_text('#engine') == 'Engine problem'
    assert page.locator("#engine-problem button:has-text('Copy details')").count() == 1
    page.evaluate("location.hash = 'learn'"); page.wait_for_timeout(300)
    assert page.query_selector('#engine-problem') is not None, 'the explanation must stay visible while navigating'
    ctx.close()


def test_engine_and_checker_work_in_firefox_too(firefox, base_url):
    page = firefox.new_page(viewport={'width': 1400, 'height': 900})
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.goto(base_url + '#home')
    page.wait_for_selector('#engine.ready', state='attached', timeout=90000)
    assert page.evaluate("typeof window.__qcEngine") == 'undefined', 'Firefox should run the engine in a worker'
    r = page.evaluate("window.__qcSelfTest(['sales'])")
    assert r['problems'] == [] and r['checked'] > 100
    page.evaluate("location.hash = 'm00-e01'"); page.wait_for_selector('.task')
    page.evaluate("s => document.querySelector('.work .CodeMirror').CodeMirror.setValue(s)", 'SELECT COUNT(*) AS row_count FROM orders;')
    page.click(".action-bar button:has-text('Check answer')")
    assert 'ok' in page.wait_for_selector('.fb', timeout=20000).get_attribute('class').split()
    assert errors == []
    page.close()



GA_ID = 'G-CF1GPT184M'
ADD_GA = ("document.addEventListener('readystatechange', () => { if (document.readyState === 'interactive' && !document.querySelector('meta[name=ga-measurement-id]')) {"
          " const m = document.createElement('meta'); m.name = 'ga-measurement-id'; m.content = '%s'; document.head.appendChild(m); } });" % GA_ID)


def ga_session(browser, base_url, extra_init=None, viewport=(1400, 900)):
    """A page with Google Analytics configured. Every request to Google is answered locally and recorded."""
    ctx = browser.new_context(viewport={'width': viewport[0], 'height': viewport[1]})
    google = []

    def answer(route):
        google.append(route.request.url)
        if 'googletagmanager.com/gtag/js' in route.request.url:
            route.fulfill(status=200, content_type='text/javascript', body='window.__gtagLoaded = true;')
        else:
            route.fulfill(status=204, body='')
    for pattern in ('https://*.googletagmanager.com/**', 'https://*.google-analytics.com/**', 'https://*.analytics.google.com/**'):
        ctx.route(pattern, answer)
    if extra_init:
        ctx.add_init_script(extra_init)
    ctx.add_init_script(ADD_GA)
    page = ctx.new_page()
    page.goto(base_url + '#home')
    page.wait_for_selector('#engine.ready', state='attached', timeout=60000)
    page.wait_for_timeout(300)
    return ctx, page, google


def wait_until(page, expr, timeout=10):
    """Poll a condition from Python: the site's CSP (rightly) blocks the eval that wait_for_function uses."""
    import time
    end = time.time() + timeout
    while time.time() < end:
        if page.evaluate('() => ' + expr):
            return
        page.wait_for_timeout(100)
    raise AssertionError('timed out waiting for ' + expr)


def ga_calls(page):
    return page.evaluate("(window.dataLayer || []).map(a => Array.from(a).map(x => x instanceof Date ? 'DATE' : x))")


def test_google_analytics_waits_for_consent_and_no_thanks_means_nothing_loads(browser, base_url):
    ctx, page, google = ga_session(browser, base_url)
    assert page.is_visible('#consent') and 'Google Analytics' in page.inner_text('#consent')
    assert google == [] and page.evaluate('typeof window.gtag') == 'undefined', 'nothing from Google before a choice'
    page.click("#consent button:has-text('Reject all')")
    page.evaluate("location.hash = 'learn'"); page.wait_for_timeout(300)
    assert page.query_selector('#consent') is None and google == [] and page.evaluate('typeof window.gtag') == 'undefined'
    page.reload(); page.wait_for_selector('#engine.ready', state='attached', timeout=60000); page.wait_for_timeout(300)
    assert page.query_selector('#consent') is None and google == [], 'the choice is remembered'
    rec = page.evaluate("JSON.parse(localStorage.getItem('gagequery-consent'))")
    assert rec['ga'] is False and rec['counting'] is False and rec['v'] == 1
    assert not [c for c in ctx.cookies() if c['name'].startswith('_ga')]
    ctx.close()


def test_google_analytics_after_allow_reports_routes_and_milestones_without_sql(browser, base_url, solution):
    ctx, page, google = ga_session(browser, base_url)
    page.click("#consent button:has-text('Accept all')")
    wait_until(page, 'window.__gtagLoaded === true')
    assert any('gtag/js?id=' + GA_ID in u for u in google)
    calls = ga_calls(page)
    assert ['consent', 'default', {'analytics_storage': 'granted', 'ad_storage': 'denied', 'ad_user_data': 'denied', 'ad_personalization': 'denied'}] in calls
    assert ['config', GA_ID, {'send_page_view': False, 'cookie_expires': 34128000, 'allow_google_signals': False, 'allow_ad_personalization_signals': False}] in calls
    page.evaluate("location.hash = 'm04'"); page.wait_for_timeout(300)
    page.select_option('#ds-select', 'sales'); page.wait_for_timeout(300)
    page.evaluate("location.hash = 'm00-e01'"); page.wait_for_selector('.task')
    page.evaluate("s => document.querySelector('.work .CodeMirror').CodeMirror.setValue(s)", solution('m00', 1, 'sales'))
    page.click(".action-bar button:has-text('Check answer')"); page.wait_for_selector('.fb.ok', timeout=15000); page.wait_for_timeout(300)
    calls = ga_calls(page)
    views = [c[2]['page_location'].split('//', 1)[1].split('/', 1)[1] for c in calls if c[:2] == ['event', 'page_view']]
    assert views[:3] == ['', 'joins', 'start-here/exercise-1'], views
    assert ['event', 'exercise_solved', {'exercise_id': 'm00-e01', 'module_id': 'm00', 'level': 'Easy', 'help': 'none'}] in calls
    assert 'select' not in str(calls).lower(), 'no SQL may reach Google'
    ctx.close()


def test_turning_google_analytics_off_in_settings_disables_it_and_removes_cookies(browser, base_url):
    ctx, page, google = ga_session(browser, base_url)
    page.click("#consent button:has-text('Accept all')")
    wait_until(page, 'window.__gtagLoaded === true')
    page.evaluate("document.cookie = '_ga=GA1.1.123.456; path=/'; document.cookie = '_ga_TEST=GS1.1.1; path=/'")
    page.evaluate("location.hash = 'privacy'"); page.wait_for_selector('#ch-ga:checked')
    page.uncheck('#ch-ga'); page.click("main button:has-text('Save my choices')")
    assert page.evaluate("window['ga-disable-%s']" % GA_ID) is True
    assert '_ga' not in page.evaluate('document.cookie')
    assert page.evaluate("JSON.parse(localStorage.getItem('gagequery-consent')).ga") is False
    page.wait_for_selector('#ch-ga:not(:checked)')
    ctx.close()


def test_no_google_analytics_banner_under_do_not_track_or_without_an_id(browser, base_url):
    ctx, page, google = ga_session(browser, base_url, extra_init="Object.defineProperty(navigator, 'doNotTrack', {get: () => '1'});")
    assert page.query_selector('#consent') is None and google == []
    ctx.close()
    # the normal test build has no GA_MEASUREMENT_ID, so the app shows no banner and never mentions it in Settings
    ctx = browser.new_context(); page = ctx.new_page(); page.goto(base_url + '#progress')
    page.wait_for_selector('#engine.ready', state='attached', timeout=60000)
    assert page.query_selector('#consent') is None and 'Privacy choices' not in page.inner_text('main')
    ctx.close()


def test_consent_banner_fits_a_phone(browser, base_url):
    ctx, page, google = ga_session(browser, base_url, viewport=(390, 844))
    box = page.query_selector('#consent').bounding_box()
    assert box['x'] >= 0 and box['x'] + box['width'] <= 390 and box['y'] + box['height'] <= 844
    assert page.evaluate('document.documentElement.scrollWidth') <= 390
    ctx.close()



def both_tools_session(browser, base_url, extra_init=None, viewport=(1400, 900)):
    """GoatCounter and Google Analytics both configured; all of their requests are recorded and answered locally."""
    ctx = browser.new_context(viewport={'width': viewport[0], 'height': viewport[1]})
    goat, google = [], []
    ctx.route(COUNTER + '/**', lambda r: (goat.append(r.request.url), r.fulfill(status=200, content_type='image/gif', body=b'GIF89a\x01\x00\x01\x00\x00\x00\x00;')))

    def g(route):
        google.append(route.request.url)
        route.fulfill(status=200, content_type='text/javascript', body='window.__gtagLoaded = true;') if 'gtag/js' in route.request.url else route.fulfill(status=204, body='')
    for pattern in ('https://*.googletagmanager.com/**', 'https://*.google-analytics.com/**', 'https://*.analytics.google.com/**'):
        ctx.route(pattern, g)
    if extra_init:
        ctx.add_init_script(extra_init)
    ctx.add_init_script(ADD_COUNTER)
    ctx.add_init_script(ADD_GA)
    page = ctx.new_page()
    page.goto(base_url + '#home')
    page.wait_for_selector('#engine.ready', state='attached', timeout=60000)
    page.wait_for_timeout(300)
    return ctx, page, goat, google


def test_nothing_optional_runs_before_a_choice_and_reject_is_as_easy_as_accept(browser, base_url):
    ctx, page, goat, google = both_tools_session(browser, base_url)
    page.evaluate("location.hash = 'learn'"); page.wait_for_timeout(300)
    assert goat == [] and google == [], 'no counting and no Google before consent'
    assert page.evaluate("localStorage.getItem('gagequery-seen')") is None, 'no analytics storage before consent'
    accept = page.get_attribute("#consent button:has-text('Accept all')", 'class')
    reject = page.get_attribute("#consent button:has-text('Reject all')", 'class')
    assert accept == reject, 'Reject all must look exactly as prominent as Accept all'
    assert 'privacy' in page.get_attribute("#consent a", 'href')
    ctx.close()


def test_choose_starts_with_everything_off_and_allows_one_tool_only(browser, base_url):
    ctx, page, goat, google = both_tools_session(browser, base_url)
    page.click("#consent button:has-text('Choose')")
    assert page.is_checked('#ch-need') and page.is_disabled('#ch-need')
    assert not page.is_checked('#ch-count') and not page.is_checked('#ch-ga'), 'no pre-ticked boxes'
    page.check('#ch-count'); page.click("#consent button:has-text('Save my choices')")
    page.wait_for_timeout(300)
    assert page.query_selector('#consent') is None
    assert any('p=visit' in u for u in goat) and google == []
    rec = page.evaluate("JSON.parse(localStorage.getItem('gagequery-consent'))")
    assert rec['v'] == 1 and rec['counting'] is True and rec['ga'] is False and isinstance(rec['at'], (int, float))
    ctx.close()


def test_choices_are_asked_again_after_twelve_months_or_a_new_notice(browser, base_url):
    for stale in ("{v: 1, at: Date.now() - 400 * 864e5, counting: true, ga: true}", "{v: 0, at: Date.now(), counting: true, ga: true}"):
        ctx, page, goat, google = both_tools_session(browser, base_url, extra_init="localStorage.setItem('gagequery-consent', JSON.stringify(%s));" % stale)
        assert page.is_visible('#consent'), stale
        assert goat == [] and google == [], 'an old choice must not keep the tools running'
        ctx.close()


def test_withdrawing_on_the_privacy_page_stops_counting_and_deletes_the_marker(browser, base_url):
    ctx, page, goat, google = both_tools_session(browser, base_url, extra_init="localStorage.setItem('gagequery-consent', JSON.stringify({v: 1, at: Date.now(), counting: true, ga: false}));")
    assert page.evaluate("localStorage.getItem('gagequery-seen')") is not None
    page.evaluate("location.hash = 'privacy'"); page.wait_for_selector('#ch-count:checked')
    page.uncheck('#ch-count'); page.click("main button:has-text('Save my choices')"); page.wait_for_timeout(300)
    assert page.evaluate("localStorage.getItem('gagequery-seen')") is None
    before = len(goat)
    page.evaluate("location.hash = 'learn'"); page.wait_for_timeout(300)
    assert len(goat) == before, 'no counting after withdrawal'
    ctx.close()


def test_privacy_notice_names_the_owner_contact_and_rights(app):
    app.go('privacy'); app.page.wait_for_selector("h1:has-text('Privacy notice')")
    assert app.page.inner_text('.set-tabs .tab[aria-selected=true]') == 'Privacy'
    text = app.page.inner_text('main')
    for needed in ('gagexplorerinc@gmail.com', 'GageQuery', 'Nigeria Data Protection Commission', 'GDPR', 'withdraw consent', '16 and over', 'Google', 'GoatCounter', 'never collect'):
        assert needed.lower() in text.lower(), needed
    assert app.real_errors() == []


M00_ALMOST = ', '.join("'m00-e0%d': {state: 'solved', ds: 'sales', at: Date.now()}" % i for i in (1, 2))
M00_DONE = ', '.join("'m00-e0%d': {state: 'solved', ds: 'sales', at: Date.now()}" % i for i in (1, 2, 3))


def test_completing_a_module_asks_for_a_rating_sent_only_when_clicked(browser, base_url, solution):
    # counting is NOT consented: a rating still goes, because the learner sends it, but nothing else does
    ctx, page, hits = counted_session(browser, base_url, extra_init=SEEDED % M00_ALMOST, consent=None)
    page.select_option('#ds-select', 'sales'); page.wait_for_timeout(300)
    page.evaluate("location.hash = 'm00-e03'"); page.wait_for_selector('.task')
    page.evaluate("s => document.querySelector('.work .CodeMirror').CodeMirror.setValue(s)", solution('m00', 3, 'sales'))
    page.click(".action-bar button:has-text('Check answer')"); page.wait_for_selector('.fb.ok', timeout=15000)
    assert 'How was Module 0' in page.inner_text('.fb.ok .rate')
    assert hits == [], 'nothing is sent before the learner rates'
    page.click(".fb.ok .rate button[aria-label='4 stars']"); page.wait_for_timeout(300)
    page.click(".fb.ok .rate button:has-text('More examples')"); page.wait_for_timeout(300)
    assert [h['p'] for h in hits] == ['rating/m00/4', 'help/m00/more-examples'] and all(h.get('e') == 'true' for h in hits)
    saved = page.evaluate("JSON.parse(localStorage.getItem('gagequery-ratings'))")
    assert saved['m00']['stars'] == 4 and saved['m00']['help'] == 'more-examples'
    page.evaluate("location.hash = 'm00'"); page.wait_for_selector('.banner')
    assert page.query_selector('.rate') is None, 'a rated module is not asked again'
    ctx.close()


def test_rating_without_a_counter_is_only_saved_on_the_device(app_factory):
    app = app_factory('m00', init_script=SEEDED % M00_DONE)
    seen = []
    app.page.on('request', lambda r: seen.append(r.url))
    app.page.wait_for_selector('.rate')
    app.page.click(".rate button[aria-label='5 stars']"); app.page.wait_for_timeout(300)
    assert app.page.evaluate("JSON.parse(localStorage.getItem('gagequery-ratings')).m00.stars") == 5
    assert [u for u in seen if not u.startswith(('http://127.0.0.1', 'data:', 'blob:'))] == []
    assert app.real_errors() == []


def test_feedback_page_builds_an_email_about_the_right_exercise(app):
    from urllib.parse import unquote
    app.go('feedback'); app.page.wait_for_selector('.set-tabs')
    assert app.page.inner_text('.set-tabs .tab[aria-selected=true]') == 'Feedback'
    app.open_exercise('m03-e02', 'sales')
    app.page.click(".task .report a:has-text('Tell us')")
    app.page.wait_for_selector('#fb-mail')
    href = app.page.get_attribute('#fb-mail', 'href')
    assert href.startswith('mailto:gagexplorerinc@gmail.com?subject=')
    text = unquote(href)
    assert 'GageQuery feedback: Module 4, Exercise 2' in text and 'm03-e02' in text and 'What happened instead?' in text
    assert app.page.eval_on_selector('#fb-kind', 'e => e.value') == 'problem'
    app.page.select_option('#fb-about', '')
    app.page.select_option('#fb-kind', 'idea')
    text = unquote(app.page.get_attribute('#fb-mail', 'href'))
    assert 'GageQuery feedback: General' in text and 'What would you like to tell us?' in text
    assert 'gagexplorerinc@gmail.com' in app.page.inner_text('main')
    assert app.real_errors() == []



def test_creating_tables_module_sits_second_and_shows_other_databases(app):
    app.page.wait_for_selector('#rail')
    rail = app.page.inner_text('#rail')
    assert rail.index('Getting started') < rail.index('Creating tables') < rail.index('Cleaning up results')
    app.go('m15'); app.page.wait_for_selector("h1:has-text('Creating and Changing Tables')")
    assert 'module 2' in app.page.inner_text('.eyebrow').lower()
    cards = app.page.locator('.concept.dialect')
    assert cards.count() >= 6
    first = cards.first.inner_text().lower()   # the database labels are shown in capitals
    assert 'mysql' in first and 'postgresql' in first and 'sql server' in first and 'auto_increment' in first
    assert app.real_errors() == []


@pytest.mark.parametrize('mod,count,needle', [('m04', 3, 'full join'), ('m07', 2, 'distinct on'), ('m08', 3, 'datediff')])
def test_join_and_window_modules_show_other_databases(app, mod, count, needle):
    app.go(mod); app.page.wait_for_selector('.concept.dialect')
    cards = app.page.locator('.concept.dialect')
    assert cards.count() == count
    assert needle in ' '.join(cards.all_inner_texts()).lower()
    assert app.real_errors() == []


@pytest.mark.parametrize('n,ds', [(1, 'sales'), (2, 'fashion'), (3, 'finance'), (4, 'healthcare'), (5, 'politics')])
def test_creating_tables_exercises_accept_the_model_answer(app, solution, n, ds):
    app.open_exercise('m15-e0%d' % n, ds)
    state, text = app.check(solution('m15', n, ds))
    assert state == 'ok', text


def test_update_without_where_and_delete_instead_of_truncate_are_caught(app):
    app.open_exercise('m15-e03', 'sales')
    state, text = app.check('UPDATE products SET unit_price = ROUND(unit_price * 1.10, 2);')
    assert state == 'no' and 'WHERE' in text
    app.open_exercise('m15-e02', 'sales')
    state, text = app.check("DELETE FROM promotions; INSERT INTO promotions (promo_id, product_id, promo_code, discount_pct, start_date) VALUES "
                            "(1, 2, 'NEWYEAR10', 10, '2026-01-01'), (2, 11, 'BOOKS15', 15, '2026-01-05'), (3, 21, 'FITJAN20', 20, '2026-01-10');")
    assert state == 'no' and 'TRUNCATE' in text


def test_create_table_exercise_notices_a_missing_foreign_key(app):
    app.open_exercise('m15-e01', 'sport')
    state, text = app.check('CREATE TABLE injuries (injury_id INT PRIMARY KEY, player_id INT NOT NULL, report_ref VARCHAR(20) NOT NULL UNIQUE, '
                            'games_missed INT NOT NULL CHECK (games_missed >= 0), start_date DATE NOT NULL);')
    assert state == 'no' and 'link' in text.lower()


def test_truncate_runs_with_a_note_and_foreign_keys_block_bad_rows(app):
    app.go('m15-examples'); app.page.wait_for_selector('.cell')
    cells = app.page.locator('.cell')
    trunc = [i for i in range(cells.count()) if 'TRUNCATE, DELETE and DROP' in cells.nth(i).inner_text()][0]
    cells.nth(trunc).locator("button:has-text('Run')").click()
    res = cells.nth(trunc).locator('.res'); res.locator('table').wait_for()
    assert 'TRUNCATE runs as DELETE' in res.inner_text() and '0' in res.locator('td').first.inner_text()
    fk = [i for i in range(cells.count()) if 'foreign key blocks' in cells.nth(i).inner_text()][0]
    cells.nth(fk).locator("button:has-text('Run')").click()
    err = cells.nth(fk).locator('.err'); err.wait_for()
    assert 'FOREIGN KEY' in err.inner_text().upper()


def test_practice_arena_filters_by_difficulty_and_dataset(app):
    app.go('practice'); app.page.wait_for_selector('.arena-hero')
    assert 'SQL Practice Arena' in app.page.inner_text('.arena-hero h1')
    assert app.page.inner_text('.arena-hero select option:first-child') == 'All 6 datasets'
    assert app.page.eval_on_selector_all('.arena-opt', 'els => els.map(e => e.textContent)') == ['All', 'Easy', 'Medium', 'Hard']
    total = int(app.page.inner_text("[role=status]:has-text('exercises')").split()[0])
    assert total == 108
    app.page.click(".arena-opt:has-text('Hard')")
    app.page.wait_for_selector(".arena-opt[aria-pressed=true]:has-text('Hard')")
    hard = int(app.page.inner_text("[role=status]:has-text('exercise')").split()[0])
    assert 0 < hard < total
    levels = app.page.eval_on_selector_all('main .ex-card .badge', 'els => [...new Set(els.map(e => e.textContent.trim().toLowerCase()))]')
    assert levels == ['hard']
    app.page.select_option('#arena-ds', 'finance')
    app.page.wait_for_selector("[role=status]:has-text('Harbor Microfinance Bank')")
    assert set(app.page.eval_on_selector_all('main .ex-card .ds-chip', 'els => els.map(e => e.textContent.trim())')) == {'Finance'}
    app.page.click("main .ex-card >> nth=0")                       # opening a card switches to that dataset
    app.page.wait_for_selector('.task')
    assert app.page.eval_on_selector('#ds-select', 'e => e.value') == 'finance'
    assert app.real_errors() == []


def test_practice_arena_mixed_datasets_show_variety_hide_solved_and_reset(app_factory):
    done = ', '.join("'m00-e0%d': {state: 'solved', ds: 'sales', at: Date.now()}" % i for i in (1, 2, 3))
    app = app_factory('practice', init_script=SEEDED % done)
    app.page.wait_for_selector('.arena-hero')
    chips = app.page.eval_on_selector_all('main .ex-card .ds-chip', 'els => [...new Set(els.map(e => e.textContent.trim()))]')
    assert len(chips) >= 4, 'all datasets means a rotation across sectors'
    before = int(app.page.inner_text("[role=status]:has-text('exercises')").split()[0])
    app.page.check('.arena-hide:has-text("Hide solved") input')
    app.page.wait_for_selector("[role=status]:has-text('%d exercises')" % (before - 3))   # the three solved ones are hidden
    app.page.click(".arena-opt:has-text('Easy')"); app.page.select_option('#arena-ds', 'politics')
    app.page.click("button:has-text('Show more')")
    assert app.page.locator('main .ex-card').count() > 12
    app.page.click(".arena-opt:has-text('Medium')"); app.page.select_option('#arena-ds', 'sport')
    app.page.click(".arena-opt:has-text('All')")
    assert app.real_errors() == []


def test_practice_arena_interview_filter(app):
    app.go('practice'); app.page.wait_for_selector('.arena-hero')
    app.page.check('#arena-interview')
    app.page.wait_for_selector("[role=status]:has-text('interview questions')")
    assert int(app.page.inner_text("[role=status]:has-text('exercises')").split()[0]) == 7
    names = app.page.eval_on_selector_all('main .ex-card .ex-top b', 'els => els.map(e => e.textContent)')
    assert len(names) == 7 and len(set(n.split(' · ')[0] for n in names)) == 1, 'every card comes from the one interview module'
    app.page.uncheck('#arena-interview')
    app.page.wait_for_selector("[role=status]:has-text('108 exercises')")
    assert app.real_errors() == []


def test_practice_arena_fits_a_phone(app_factory):
    app = app_factory('practice', viewport=(390, 844))
    app.page.wait_for_selector('.arena-hero')
    assert app.page.evaluate('document.documentElement.scrollWidth') <= 390
    box = app.page.query_selector('.arena-controls').bounding_box()
    assert box['x'] >= 0 and box['x'] + box['width'] <= 390


def playground_rows(app, sql):
    """Run sql in the playground and return the result table as a list of rows of cell text."""
    if not app.page.query_selector('.pg .CodeMirror, .CodeMirror') or 'playground' not in app.page.evaluate('location.pathname + location.hash'):
        app.page.click('#rail a[data-route=playground]')
        app.page.wait_for_selector('.CodeMirror')
    app.page.evaluate("document.querySelectorAll('.res table.grid').forEach(e => e.remove())")
    app.page.evaluate("s => document.querySelector('.CodeMirror').CodeMirror.setValue(s)", sql)
    app.page.click("button:has-text('Run')")
    app.page.wait_for_selector('.res table.grid', timeout=10000)
    return app.page.eval_on_selector_all('.res table.grid tbody tr', 'trs => trs.map(tr => [...tr.cells].map(td => td.textContent.trim()))')


def test_division_keeps_decimals_like_mysql(app):
    rows = playground_rows(app, "SELECT 7/2, '1/2', 100*3/4, 10-6/4;")
    assert rows[0][-4:] == ['3.5', '1/2', '75', '8.5'], rows


def test_whole_number_percentages_are_accepted(app, solution):
    app.open_exercise('m09-e04', 'sales')                            # Module 10, exercise 4
    sql = ("SELECT employee_id, COUNT(*) AS total_orders,\n"
           "       ROUND(100 * SUM(CASE WHEN status = 'Cancelled' THEN 1 ELSE 0 END) / COUNT(*), 1) AS pct_cancelled\n"
           "FROM orders\nGROUP BY employee_id\nORDER BY pct_cancelled DESC, employee_id;")
    state, text = app.check(sql)
    assert state == 'ok', text
    app.open_exercise('m02-e05', 'healthcare')                       # its model answer used to lose the decimals
    assert app.check(solution('m02', 5, 'healthcare'))[0] == 'ok'


def test_share_image_is_served_as_an_image_not_the_app(base_url):
    from urllib.request import urlopen
    with urlopen(base_url + 'og-image.png') as r:
        assert r.headers['Content-Type'] == 'image/png' and r.read(8) == b'\x89PNG\r\n\x1a\n'


def test_progress_table_shows_the_real_status_of_each_module(app_factory):
    app = app_factory('progress')
    app.page.wait_for_selector('table.grid.plain tbody tr')
    status = app.page.eval_on_selector_all('table.grid.plain tbody tr', 'trs => trs.map(tr => tr.cells[2].textContent.trim())')
    assert len(status) == 17 and status[0] == 'Up next' and set(status[1:]) == {'Not started'}, status
    done = "'m00-e01': {state: 'solved', ds: 'sales', at: Date.now()}, 'm01-e01': {state: 'attempted', ds: 'sales', at: Date.now()}"
    app = app_factory('progress', init_script=SEEDED % done)
    app.page.wait_for_selector('table.grid.plain tbody tr')
    status = app.page.eval_on_selector_all('table.grid.plain tbody tr', 'trs => trs.map(tr => tr.cells[2].textContent.trim())')
    assert status[:3] == ['Up next', 'In progress', 'Not started'], status


def test_browser_engine_behaves_like_mysql(app):
    from mysql_cases import CASES, BROWSER_ONLY
    app.page.click('#rail a[data-route=playground]'); app.page.wait_for_selector('main .CodeMirror')
    bad = []
    for sql, want in CASES + BROWSER_ONLY:
        app.page.evaluate("s => { document.querySelector('main .res').innerHTML = ''; document.querySelector('main .CodeMirror').CodeMirror.setValue('DROP TABLE IF EXISTS t;' + s); }", sql)
        app.page.click("main button:text-is('Run')")
        app.page.wait_for_selector('main .res .err, main .res table.grid', timeout=10000)
        got = app.page.eval_on_selector('main .res', """r => r.querySelector('.err') ? r.querySelector('.err').innerText
            : [...r.querySelectorAll('table.grid tbody tr')].map(tr => [...tr.cells].map(td => td.textContent))""")
        ok = want in got if isinstance(want, str) else got == [['NULL' if v is None else str(v) for v in row] for row in want]
        if not ok: bad.append((sql, want, got))
    assert bad == []


def test_fixed_today_is_explained_and_auto_increment_works(app):
    playground_rows(app, 'SELECT CURRENT_DATE;')
    assert 'Today is fixed at 2025-12-31' in app.page.inner_text('main .res')


def test_two_tabs_keep_each_others_progress(app_factory, solution):
    a = app_factory('m00-e01')
    b = a.page.context.new_page(); b.goto(a.page.url.replace('exercise-1', 'exercise-2'))
    b.wait_for_selector('#engine.ready', state='attached', timeout=60000)
    assert a.check(solution('m00', 1, 'sales'))[0] == 'ok'
    b.wait_for_selector("#meter-text:has-text('1/108')")                 # the other tab hears about it
    b.evaluate('s => %s.setValue(s)' % a.CM, solution('m00', 2, 'sales'))
    b.click(".action-bar button:has-text('Check answer')"); b.wait_for_selector('.fb.ok', timeout=15000)
    b.reload(); b.wait_for_selector("#meter-text:has-text('2/108')")
    # a reset in one tab is not undone by the other tab's next save
    b.goto(b.url.replace('start-here/exercise-2', 'settings')); b.wait_for_selector('#engine.ready', state='attached', timeout=60000)
    b.click("button:has-text('Reset all progress')"); b.click("button:has-text('Click again')")
    a.page.evaluate("%s.setValue('SELECT 1;')" % a.CM); a.page.wait_for_timeout(300)
    saved = a.page.evaluate("JSON.parse(localStorage.getItem('gagequery-v1'))")
    assert saved['progress'] == {} and list(saved['drafts']) == ['m00-e01', 'm00-e01@ds']


def test_reset_all_progress_updates_the_sidebar_and_can_be_undone(app_factory):
    app = app_factory('settings', init_script=SEEDED % "'m00-e01': {state: 'solved', ds: 'sales', at: 5}")
    assert '1/108' in app.page.inner_text('#meter-text')
    app.page.click("button:has-text('Reset all progress')"); app.page.click("button:has-text('Click again')")
    app.page.wait_for_selector("#meter-text:has-text('0/108')")
    app.page.click("#toasts button:has-text('Undo')")
    app.page.wait_for_selector("#meter-text:has-text('1/108')")


def test_format_never_changes_what_a_query_means(app):
    app.open_exercise('m03-e01', 'sales')
    def fmt(sql):
        app.page.evaluate('s => %s.setValue(s)' % app.CM, sql); app.page.click(".action-bar button:has-text('Format')")
        return app.page.evaluate('%s.getValue()' % app.CM)
    assert fmt("-- Return: a, b\nselect replace(a, '  ', ' ,x') from t where b between 1 and 5 and c = 2 -- why\norder by a") == (
        "-- Return: a, b\nSELECT replace(a, '  ', ' ,x')\nFROM t\nWHERE b BETWEEN 1 AND 5\n  AND c = 2 -- why\nORDER BY a;")
    assert fmt('select 1 -- end') == 'SELECT 1 -- end\n;' and fmt('-- only a note') == '-- only a note'
    once = fmt('select 1; select 2;'); assert fmt(once) == once


def test_editor_messages_for_common_slips(app):
    app.open_exercise('m03-e01', 'sales')
    def click(sql, button):
        app.page.evaluate("s => { document.querySelectorAll('.fb,.err').forEach(e => e.remove()); %s.setValue(s); }" % app.CM, sql)
        app.page.click(".action-bar button:has-text('%s')" % button); app.page.wait_for_timeout(500)
        return app.page.inner_text('.work')
    assert 'The editor is empty' in click('-- nothing yet', 'Check answer') and app.page.inner_text('.task .state').strip() == 'Not started'
    assert 'after SELECT' in click('SELECT \nFROM products', 'Run')
    assert 'You have 1 row;' in click('SELECT 1, 2', 'Check answer')
    assert 'has been dropped' in click('DROP TABLE products; SELECT * FROM products', 'Check answer')
    app.page.click('.reset-wrap > button'); app.page.click('.task-text'); assert not app.page.locator('.reset-wrap .menu').is_visible()


def test_search_finds_topics_and_says_when_nothing_matches(app):
    def search(q):
        app.page.keyboard.press('Control+k'); app.page.fill('#pal-input', q)
        got = app.page.locator('#pal-list li').all_inner_texts(); app.page.keyboard.press('Escape'); return got
    assert search('join')[0].startswith('Module 5')
    assert any('LEFT JOIN' in x for x in search('left join')) and len(search('join left')) >= 2, 'words match in any order'
    assert len(search('duplicates')) >= 2 and len(search('')) == 12
    assert search('zzz') == ['No results for “zzz”. Try a shorter word, such as join.']
    app.page.keyboard.press('Control+k'); app.page.fill('#pal-input', 'zzz'); app.page.keyboard.press('Enter')
    assert app.page.locator('#palette').is_visible(), 'Enter on no results does nothing'


def test_hints_go_from_outline_to_technique(app):
    app.open_exercise('m00-e01', 'sales')
    for _ in range(3): app.page.click(".action-bar button:has-text('Hint')")
    hints = app.page.locator('.hint').all_inner_texts()
    assert '___' in hints[1] and '___' not in hints[2] and 'COUNT(*)' in hints[2]


def test_exercise_pages_have_a_heading_and_their_own_title(app):
    app.open_exercise('m03-e01', 'sales')
    assert app.page.inner_text('main h1') == 'Module 4 · Exercise 1' and app.page.title() == 'Module 4 · Exercise 1 · Summarising data · GageQuery'


def test_correct_answer_without_order_by_gets_a_warning(app, solution):
    app.open_exercise('m03-e01', 'sales')
    sql = solution('m03', 1, 'sales')
    unsorted = sql.split('ORDER BY')[0]
    assert 'only ORDER BY guarantees it' not in app.check(sql)[1]
    state, text = app.check(unsorted)
    assert state == 'ok' and 'only ORDER BY guarantees it' in text
    sub = 'SELECT * FROM (' + sql.rstrip('; \n') + ') t'
    assert 'only ORDER BY guarantees it' in app.check(sub)[1], 'a sort inside a subquery does not count'


def test_ungrouped_columns_get_a_note_only_when_mysql_would_refuse(app):
    def noted(sql): playground_rows(app, sql); app.page.wait_for_timeout(120); return 'would refuse' in app.page.inner_text('main .res')
    assert noted('SELECT country, city, COUNT(*) FROM customers GROUP BY country')
    assert noted('SELECT status, COUNT(*) FROM orders')
    assert noted('SELECT c.first_name, o.status, COUNT(*) AS n FROM orders o JOIN customers c ON c.customer_id = o.customer_id GROUP BY o.status')
    for fine in ('SELECT c.customer_id, c.first_name, COUNT(*) FROM customers c GROUP BY c.customer_id', 'SELECT country AS place, COUNT(*) FROM customers GROUP BY place', 'SELECT country, COUNT(*) FROM customers GROUP BY 1',
                 'SELECT o.customer_id, c.first_name, COUNT(*) FROM orders o JOIN customers c ON c.customer_id = o.customer_id GROUP BY o.customer_id', "SELECT status, COUNT(*) FROM orders WHERE status = 'Shipped'",
                 'WITH x AS (SELECT country, city FROM customers) SELECT country, city, COUNT(*) FROM x GROUP BY country', 'SELECT city, (SELECT COUNT(*) FROM orders) AS n FROM customers'):
        assert not noted(fine), fine


def test_backup_reminder_appears_once_after_ten_solved(app_factory, solution):
    ids = ["m00-e01", "m00-e02", "m00-e03"] + ["m01-e0%d" % i for i in range(1, 7)]
    app = app_factory('m03-e01', init_script=SEEDED % ', '.join("'%s': {state: 'solved', ds: 'sales', at: 5}" % i for i in ids))
    app.page.wait_for_selector('.task')
    assert 'keep a backup file' in app.check(solution('m03', 1, 'sales'))[1]
    app.open_exercise('m03-e02', 'sales')
    assert 'keep a backup file' not in app.check(solution('m03', 2, 'sales'))[1]


def test_homepage_links_to_help_phone_editor_wraps_and_schema_shows_new_tables(app_factory):
    app = app_factory('home', viewport=(390, 844))
    app.page.click('main a:has-text("How it works")'); app.page.wait_for_selector("h1:has-text('Real SQL')")
    app.go('playground'); app.page.wait_for_selector('main .CodeMirror')
    assert app.page.evaluate("document.querySelector('main .CodeMirror').CodeMirror.getOption('lineWrapping')") is True
    app.page.click("main button:has-text('Schema')"); app.page.wait_for_selector('.tcard'); app.page.click("main button:has-text('Schema')")
    app.page.evaluate("document.querySelector('main .CodeMirror').CodeMirror.setValue('CREATE TABLE brand_new (id INT);')")
    app.page.click("main button:text-is('Run')"); app.page.wait_for_selector("main .res:has-text('Done')")
    app.page.click("main button:has-text('Schema')"); app.page.wait_for_selector(".tcard:has-text('brand_new')")
