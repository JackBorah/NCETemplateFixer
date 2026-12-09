"""Classic Content workflow scoped to the course selected by the CSV runner."""
from urllib.parse import urlparse, parse_qs
from dataclasses import dataclass
import base64
import hashlib
import json
import re
import time
from datetime import datetime
from pathlib import Path

from playwright.sync_api import expect, Error
import course_steps as common
from module_plan import read_toc, build_module_plan, MissingOverviewError, NoModulesFound, contains_topic

BASE_URL = 'https://mylearning.suny.edu'
COURSE_ID = '2889135'
COURSE_URL = f'{BASE_URL}/d2l/home/{COURSE_ID}'


@dataclass(frozen=True)
class CourseScope:
    base_url: str
    course_id: str

    def __post_init__(self):
        parsed = urlparse(self.base_url)
        if (parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password
                or parsed.path or parsed.query or parsed.fragment):
            raise ValueError('Classic scope requires an HTTPS site origin.')
        if not self.course_id.isascii() or not self.course_id.isdecimal():
            raise ValueError('Classic scope requires the selected numeric course ID.')

    @property
    def course_url(self):
        return f'{self.base_url}/d2l/home/{self.course_id}'


# Retained only for the existing single-course debug/repair helpers. The batch
# runner always supplies a fresh scope derived from its selected course link.
LEGACY_SCOPE = CourseScope(BASE_URL, COURSE_ID)



def assert_authorized_url(url, *, scope=LEGACY_SCOPE):
    parsed = urlparse(url)
    allowed = (f'/d2l/home/{scope.course_id}', f'/d2l/le/content/{scope.course_id}')
    if (f'{parsed.scheme}://{parsed.netloc}' != scope.base_url
            or not any(parsed.path == prefix or parsed.path.startswith(prefix + '/') for prefix in allowed)):
        raise ValueError(f'Classic workflow is restricted to {scope.course_url}; refusing {url}')


def assert_authorized_page(page, *, scope=LEGACY_SCOPE):
    assert_authorized_url(page.url, scope=scope)


def navigate(page, url, *, scope=LEGACY_SCOPE):
    assert_authorized_url(url, scope=scope)
    try:
        page.goto(url, wait_until='commit', timeout=30_000)
    except Error as exc:
        if 'interrupted by another navigation' not in str(exc):
            raise
    page.wait_for_url(url, wait_until='domcontentloaded', timeout=60_000)
    assert_authorized_page(page, scope=scope)


def module_url(plan, *, scope=LEGACY_SCOPE):
    return f'{scope.base_url}/d2l/le/content/{scope.course_id}/Home?itemIdentifier=D2L.LE.Content.ContentObject.ModuleCO-{plan.module_id}'


def topic_url(plan, *, scope=LEGACY_SCOPE):
    return f'{scope.base_url}/d2l/le/content/{scope.course_id}/viewContent/{plan.topic_id}/View'


def open_description(page, plan, *, scope=LEGACY_SCOPE):
    navigate(page, module_url(plan, scope=scope), scope=scope)
    page.get_by_role('button', name=f'Edit description for {plan.title}', exact=True).click()
    editor = page.get_by_title(f'Edit description for {plan.title}', exact=True).content_frame.locator('body[contenteditable="true"]')
    expect(editor).to_be_editable()
    return editor


SNAPSHOT = "async (root, title) => { const result = (" + common.SNAPSHOT + r""")(root,title);
    const copy = root.cloneNode(true);
    copy.querySelectorAll('p,div,h1,h2,h3,h4,h5,h6,li,ul,ol,table,tr,td,br,hr').forEach(el => {
        el.before(' '); el.after(' ');
    });
    result.text = copy.textContent.replace(/\s+/g,' ').trim();
    result.heading_colors = [...root.querySelectorAll('h1,h2,h3,h4,h5,h6')].map(el => el.style.color);
    const images = [...root.querySelectorAll('img')];
    const icons = [...root.querySelectorAll('img.overview-template-icon')];
    for (let i=0; i<icons.length; i++) {
        const icon = icons[i];
        const response = await fetch(icon.src, {signal: AbortSignal.timeout(15000)});
        if (!response.ok) throw new Error('Could not verify saved icon image');
        const data = await response.blob();
        const url = await new Promise((resolve,reject) => {
            const reader = new FileReader(); reader.onload = () => resolve(reader.result);
            reader.onerror = reject; reader.readAsDataURL(data);
        });
        // TinyMCE converts data URLs to blobs, then uploads them on Update.
        // Compare the actual image bytes rather than trusting renamed URLs.
        const canonical = 'data:image/png;base64,' + url.split(',')[1];
        const index = images.indexOf(icon);
        result.images[index] = canonical;
        result.image_details[index].src = canonical;
        result.icons[i] = canonical;
    }
    return result;
}"""


def verify_copy(expected, actual):
    common.verify_copy(expected, actual)
    if expected['heading_colors'] != actual['heading_colors']:
        raise ValueError('Heading colors changed; overview retained.')


def save_description(page, editor, *, scope=LEGACY_SCOPE):
    """Do not navigate away while the classic Content save is in flight."""
    assert_authorized_page(page, scope=scope)
    pending = set()
    failures = []

    def started(request):
        url = urlparse(request.url)
        if (request.method not in ('GET', 'HEAD', 'OPTIONS')
                and f'{url.scheme}://{url.netloc}' == scope.base_url
                and url.path.startswith(f'/d2l/le/content/{scope.course_id}/')):
            pending.add(request)

    def finished(request):
        if request in pending:
            response = request.response()
            if response is not None and not response.ok:
                failures.append(f'HTTP {response.status}')
            pending.discard(request)

    def failed(request):
        if request in pending:
            failures.append(request.failure or 'Save request failed')
            pending.discard(request)

    page.on('request', started)
    page.on('requestfinished', finished)
    page.on('requestfailed', failed)
    try:
        page.get_by_role('button', name='Update', exact=True).click()
        expect(editor).not_to_be_visible()
        deadline = time.monotonic() + 30
        # Allow an asynchronously queued save to start after the editor collapses.
        page.wait_for_timeout(500)
        while pending:
            if time.monotonic() >= deadline:
                raise ValueError('Description save is still pending; overview retained.')
            page.wait_for_timeout(150)
        if failures:
            raise ValueError(f'Description save failed: {failures}; overview retained.')
    finally:
        page.remove_listener('request', started)
        page.remove_listener('requestfinished', finished)
        page.remove_listener('requestfailed', failed)


def verify_saved_description(page, plan, expected, record, *, scope=LEGACY_SCOPE):
    """Retry reads of a loading/stale editor, never relax content verification."""
    record['verification_attempts'] = []
    for attempt in range(1, 4):
        saved = open_description(page, plan, scope=scope)
        mismatch = None
        try:
            # The TinyMCE body may be editable before its saved HTML is populated.
            for poll in range(6):
                record['saved_description_html'] = saved.inner_html()
                record['saved_snapshot'] = saved.evaluate(SNAPSHOT, plan.overview_title)
                try:
                    verify_copy(expected, record['saved_snapshot'])
                    return
                except ValueError as exc:
                    mismatch = exc
                    if poll < 5:
                        page.wait_for_timeout(1000)
            record['verification_attempts'].append({'attempt': attempt, 'error': str(mismatch),
                'text_length': len(record['saved_snapshot']['text']),
                'icon_count': len(record['saved_snapshot'].get('icons', []))})
        finally:
            page.get_by_role('button', name='Cancel', exact=True).click()
            expect(saved).not_to_be_visible()
        if attempt < 3:
            print(f'  Saved description not ready; reopening to verify (attempt {attempt + 1}/3)...', flush=True)
            page.wait_for_timeout(1000)
    raise ValueError(f'Saved description still does not match after 3 reads: {mismatch}')


def source_code_replace(page, html, *, scope=LEGACY_SCOPE):
    assert_authorized_page(page, scope=scope)
    # Keyboard activation avoids the classic toolbar/iframe overlap.
    page.get_by_role('button', name='Source Code', exact=True).press('Enter')
    expect(page.get_by_role('dialog', name='Source Code', exact=True)).to_be_visible()
    # CodeMirror is slotted outside the dialog's shadow root, so scope globally
    # and require a single visible textbox while the modal is open.
    source = page.get_by_role('textbox').and_(page.locator(':visible'))
    expect(source).to_have_count(1)
    source.fill(html)
    page.get_by_role('button', name='Save', exact=True).click()
    expect(page.get_by_role('dialog', name='Source Code', exact=True)).not_to_be_visible()


def upload_icons(page, editor, html, *, scope=LEGACY_SCOPE):
    """Upload captured icons through Brightspace's course-file picker."""
    site_key = hashlib.sha256(scope.base_url.encode('utf-8')).hexdigest()[:12]
    cache_path = Path(__file__).resolve().parent / 'results' / f'classic-icons-{site_key}-{scope.course_id}.json'
    cache = json.loads(cache_path.read_text(encoding='utf-8')) if cache_path.exists() else {}
    icons = page.evaluate("html => {const root=document.createElement('div');root.innerHTML=html;return [...root.querySelectorAll('img.overview-template-icon')].map(e=>({src:e.getAttribute('src'),alt:e.alt}));}", html)
    replacements = {}
    for icon in icons:
        png = base64.b64decode(icon['src'].split(',')[1])
        digest = hashlib.sha256(png).hexdigest()
        url = cache.get(digest)
        if url:
            if not url.startswith(f'/content/enforced/{scope.course_id}-'):
                raise ValueError('Icon cache points outside the authorized course.')
            response = page.context.request.get(scope.base_url + url)
            try:
                if not response.ok or response.body() != png:
                    url = None
            finally:
                response.dispose()
        if not url:
            assert_authorized_page(page, scope=scope)
            name = f'overview-icon-{digest[:16]}.png'
            page.get_by_role('button', name='Insert Image', exact=True).press('Enter')
            dialog = page.get_by_title('Add a File', exact=True).content_frame
            dialog.get_by_role('link', name='My Computer', exact=True).press('Enter')
            expect(dialog.locator('body')).to_contain_text(f'/content/enforced/{scope.course_id}-')
            with page.expect_file_chooser() as chosen:
                dialog.get_by_role('button', name='Upload', exact=True).click()
            chosen.value.set_files({'name': name, 'mimeType': 'image/png', 'buffer': png})
            expect(dialog.get_by_role('link', name=name, exact=True)).to_be_visible()
            dialog.get_by_role('button', name='Add', exact=True).click()
            page.get_by_role('textbox', name='Alternative Text:', exact=True).fill(icon['alt'])
            page.get_by_role('button', name='OK', exact=True).click()
            inserted = editor.locator(f'img[src*="{name}"]')
            expect(inserted).to_have_count(1)
            url = inserted.get_attribute('src')
            if not url.startswith(f'/content/enforced/{scope.course_id}-'):
                raise ValueError('Uploaded icon is not in the authorized course.')
            response = page.context.request.get(scope.base_url + url)
            try:
                if not response.ok or response.body() != png:
                    raise ValueError('Uploaded icon bytes did not match the captured icon.')
            finally:
                response.dispose()
            cache[digest] = url
            cache_path.write_text(json.dumps(cache, indent=2), encoding='utf-8')
        replacements[icon['src']] = url
    return page.evaluate("({html,replacements}) => {const root=document.createElement('div');root.innerHTML=html;for(const img of root.querySelectorAll('img.overview-template-icon')) img.setAttribute('src',replacements[img.getAttribute('src')]);return root.innerHTML;}",
                         {'html': html, 'replacements': replacements})


def read_overview(page, plan, *, scope=LEGACY_SCOPE):
    navigate(page, topic_url(plan, scope=scope), scope=scope)
    # Select the actual course-file iframe, not accessibility/tool iframes.
    frame_element = page.locator(f'iframe[src*="/content/enforced/{scope.course_id}-"]')
    expect(frame_element).to_have_count(1)
    frame = frame_element.element_handle().content_frame()
    frame.wait_for_url(re.compile(re.escape(scope.base_url) + rf'/content/enforced/{scope.course_id}-'), timeout=30_000)
    frame.wait_for_load_state('load', timeout=30_000)
    body = frame.locator('body')
    expect(body).to_be_visible()
    return capture_overview(page, body, plan)


def capture_overview(page, body, plan):
    body.evaluate('async el => { await Promise.race([el.ownerDocument.fonts.ready, new Promise((_,reject)=>setTimeout(()=>reject(new Error("Overview fonts did not finish loading")),15000))]); }')
    html = body.inner_html()
    styled = body.evaluate(common.CAPTURE_FORMATTED_HTML)
    sources = {}
    # Capture rendered glyphs with their actual color. Embedded PNGs are independent
    # of the destination's stylesheet and font availability.
    for icon in body.locator('.fas,.far,.fab,.fa').all():
        classes = icon.get_attribute('class').split()
        names = [c for c in classes if c.startswith('fa-') and c not in
                 {'fa-lg', 'fa-fw', 'fa-xs', 'fa-sm', 'fa-spin', 'fa-pulse'}
                 and not re.fullmatch(r'fa-\d+x', c)]
        if len(names) != 1:
            raise ValueError(f'Ambiguous icon classes: {classes}')
        key = names[0]
        if key not in sources:
            glyph = icon.evaluate('el => getComputedStyle(el,"::before").content')
            if glyph in ('none', 'normal', '""'):
                raise ValueError(f'Icon font did not render {key}; overview retained.')
            old_style = icon.get_attribute('style')
            try:
                # Font Awesome's short line box can clip the glyph in screenshots.
                icon.evaluate('el => {el.style.lineHeight="1.25";el.style.display="inline-block";}')
                sources[key] = 'data:image/png;base64,' + base64.b64encode(icon.screenshot()).decode('ascii')
            finally:
                icon.evaluate('(el,style)=>style===null?el.removeAttribute("style"):el.setAttribute("style",style)', old_style)
    formatted = page.evaluate(common.FORMAT_OVERVIEW,
                              {'html': styled, 'title': plan.overview_title, 'iconSources': sources})
    formatted = page.evaluate("html => {const root=document.createElement('div');root.innerHTML=html;const walker=document.createTreeWalker(root,NodeFilter.SHOW_COMMENT);const comments=[];while(walker.nextNode())comments.push(walker.currentNode);comments.forEach(n=>n.remove());return root.innerHTML;}", formatted)
    formatted = page.evaluate("html => {const root=document.createElement('div');root.innerHTML=html;root.querySelectorAll('button,.rs_skip,[id^=readspeaker]').forEach(e=>e.remove());if(!root.textContent.trim())throw new Error('Overview is empty or has not loaded; no changes allowed');return root.innerHTML;}", formatted)
    return html, styled, formatted


def apply_steps(page, course=None, base_url=BASE_URL, *, start_module=1, end_module=15, remove_overviews=True):
    course = course if course is not None else {'course_id': COURSE_ID, 'course_name': COURSE_ID}
    scope = CourseScope(base_url.rstrip('/'), str(course['course_id']))
    assert_authorized_page(page, scope=scope)
    print('  Opening classic Content...', flush=True)
    page.get_by_role('link', name='Content', exact=True).click()
    page.wait_for_url(re.compile(re.escape(scope.base_url) + rf'/d2l/le/content/{scope.course_id}(?:[/?#]|$)'),
                      wait_until='domcontentloaded')
    assert_authorized_page(page, scope=scope)
    try:
        plans, skips = discover_plans(page, scope, course['course_name'], start_module, end_module)
    except NoModulesFound:
        raise
    except ValueError as exc:
        raise common.PreflightError(f'Selected modules {start_module}-{end_module}: {exc}. No course changes were made.') from exc
    return process_plans(page, scope, course, plans, skips, remove_overviews)


def discover_plans(page, scope, course_name, start_module, end_module):
    toc = read_toc(page, scope.base_url, scope.course_id)
    skipped = set()
    skips = []
    while True:
        try:
            plans = build_module_plan(toc, start_module, end_module, skipped_ids=skipped)
            break
        except MissingOverviewError as missing:
            skipped.add(missing.module_id)
            url = module_url(missing, scope=scope)
            skips.append({'number': missing.number, 'title': missing.title, 'course_name': course_name,
                          'module_id': missing.module_id, 'module_url': url, 'reason': 'No overview topic'})
            print(f'  Skipped {missing.title}: no overview topic. {url}', flush=True)
    return plans, skips


def process_plans(page, scope, course, plans, skips, remove_overviews):
    course['_progress'] = {'completed': 0, 'skipped': len(skips), 'write_attempted': False}
    course.get('_flush_report', lambda: None)()
    run_dir = Path(__file__).resolve().parent / 'results' / f'classic-{scope.course_id}-{datetime.now():%Y%m%d-%H%M%S-%f}'
    run_dir.mkdir(parents=True)
    (run_dir / 'skipped.json').write_text(json.dumps(skips, indent=2), encoding='utf-8')
    print(f'Classic course {scope.course_id}: {len(plans)} overview(s), {len(skips)} skipped. Reports: {run_dir}', flush=True)
    for plan in plans:
        print(f'  {plan.title}: copying {plan.overview_title}', flush=True)
        record = {'course_id': scope.course_id, 'course_name': course['course_name'], 'course_url': scope.course_url, 'module': plan.__dict__, 'status': 'started'}
        report = run_dir / f'module-{plan.number:02}.json'

        def checkpoint(status):
            record['status'] = status
            report.write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding='utf-8')
            if status in ('backed_up_before_icon_upload', 'backed_up_before_replacement'):
                course['_progress']['write_attempted'] = True
            if status == 'completed':
                course['_progress']['completed'] += 1
            course.get('_flush_report', lambda: None)()

        checkpoint('started')
        try:
            raw, styled, formatted = read_overview(page, plan, scope=scope)
            if not raw.strip() or not formatted.strip():
                raise ValueError('Overview is empty or has not loaded; no changes allowed.')
            record.update(overview_html=raw, styled_overview_html=styled, formatted_text_html=formatted)
            editor = open_description(page, plan, scope=scope)
            original = editor.inner_html()
            record['original_description_html'] = original
            checkpoint('backed_up_before_icon_upload')
            formatted = upload_icons(page, editor, formatted, scope=scope)
            replacement, expected = common.prepare_description(page, original, formatted, plan.overview_title)
            expected = page.evaluate("async ({html,title}) => {const root=document.createElement('div'); root.innerHTML=html; return await (" + SNAPSHOT + ")(root,title);}",
                                     {'html': replacement, 'title': plan.overview_title})
            record.update(original_description_html=original, replacement_html=replacement, expected_snapshot=expected)
            checkpoint('backed_up_before_replacement')
            assert_authorized_page(page, scope=scope)
            source_code_replace(page, replacement, scope=scope)
            record['inserted_snapshot'] = editor.evaluate(SNAPSHOT, plan.overview_title)
            verify_copy(expected, record['inserted_snapshot'])
            save_description(page, editor, scope=scope)
            checkpoint('description_saved')
            verify_saved_description(page, plan, expected, record, scope=scope)
            checkpoint('description_verified')
            if remove_overviews:
                delete_overview(page, plan, scope=scope)
                if contains_topic(read_toc(page, scope.base_url, scope.course_id), plan.topic_id):
                    raise ValueError('Overview still exists after removal.')
            checkpoint('completed' if remove_overviews else 'description_verified')
            print(f'  {plan.title}: completed', flush=True)
        except Exception as exc:
            record['failed_after'] = record['status']
            record['error'] = str(exc)
            checkpoint('failed')
            raise RuntimeError(f'{plan.title}: {exc}. Report: {report}') from exc
    return run_dir


def delete_overview(page, plan, *, scope=LEGACY_SCOPE):
    navigate(page, topic_url(plan, scope=scope), scope=scope)
    page.get_by_role('button', name=f"Actions for '{plan.overview_title}'", exact=True).click()
    page.get_by_role('menuitem', name='Delete Topic', exact=True).click()
    confirm_delete(page, plan, scope=scope)


def validate_delete_action(action, topic_id, *, scope=LEGACY_SCOPE):
    url = urlparse(action)
    if (f'{url.scheme}://{url.netloc}' != scope.base_url
            or url.path != f'/d2l/le/content/{scope.course_id}/delete/CreateDialog'
            or parse_qs(url.query).get('objectId') != [str(topic_id)]
            or parse_qs(url.query).get('deletableObjectType') != ['0']):
        raise ValueError('Delete dialog does not identify the authorized course and overview.')


def confirm_delete(page, plan, *, scope=LEGACY_SCOPE):
    assert_authorized_page(page, scope=scope)
    if urlparse(page.url).path != urlparse(topic_url(plan, scope=scope)).path:
        raise ValueError('Wrong overview page for deletion.')
    iframe = page.get_by_title('Delete Topic', exact=True)
    dialog = iframe.content_frame
    expect(dialog.get_by_role('heading', name='Delete Topic', exact=True)).to_be_visible()
    validate_delete_action(dialog.locator('form').evaluate('el => el.action'), plan.topic_id, scope=scope)
    keep_file = dialog.get_by_role('radio', name='Remove the topic from Content but keep the associated file or activity in the course.', exact=True)
    keep_file.check()
    expect(keep_file).to_be_checked()
    dialog.get_by_role('button', name='Delete', exact=True).click()
    expect(iframe).not_to_be_visible()
