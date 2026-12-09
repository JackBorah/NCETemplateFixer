"""Move overview text while preserving module images; verify before topic removal."""
from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
import re
from typing import TYPE_CHECKING
from urllib.parse import parse_qs, urlparse, quote

from module_plan import discover_modules, contains_topic, read_toc, MissingOverviewError, NoModulesFound

if TYPE_CHECKING:
    from playwright.sync_api import Page

CONFIGURED = True

class PreflightError(ValueError):
    """Discovery failed before this course's editing loop began."""

# Work on a detached copy; never alter the original overview before verification.
CAPTURE_FORMATTED_HTML = r"""root => {
    const copy = root.cloneNode(true);
    const originals = [...root.querySelectorAll('*')];
    const copies = [...copy.querySelectorAll('*')];
    const properties = ['color','background-color','font-family','font-size','font-weight',
        'font-style','text-decoration','line-height','text-align','padding-top','padding-right',
        'padding-bottom','padding-left','margin-top','margin-bottom','border-radius',
        'border-top','border-right','border-bottom','border-left','list-style-type'];
    originals.forEach((el, i) => {
        const style = getComputedStyle(el);
        for (const prop of properties) {
            // Preserve relative inline sizes when present, otherwise capture class CSS.
            if (!copies[i].style.getPropertyValue(prop))
                copies[i].style.setProperty(prop, style.getPropertyValue(prop));
        }
    });
    return copy.innerHTML;
}"""

FORMAT_OVERVIEW = r"""({html, title, iconSources = {}}) => {
    const root = document.createElement('div');
    const parsed = new DOMParser().parseFromString(html, 'text/html');
    root.innerHTML = parsed.body.innerHTML;
    // Inline embedded template CSS before removing document-level styles.
    for (const sheet of parsed.querySelectorAll('style')) {
        const css = new CSSStyleSheet(); css.replaceSync(sheet.textContent);
        for (const rule of css.cssRules) {
            if (!rule.selectorText || !rule.style) continue;
            for (const el of root.querySelectorAll(rule.selectorText)) {
                for (const prop of rule.style) {
                    if (!el.style.getPropertyValue(prop))
                        el.style.setProperty(prop, rule.style.getPropertyValue(prop));
                }
            }
        }
    }
    // FAR editor bodies can omit the document head. Retain the supplied template
    // appearance when its stylesheet is unavailable in the rich-text editor.
    for (const el of root.querySelectorAll('.main-container')) {
        if (!el.style.borderTopStyle || el.style.borderTopStyle === 'none')
            el.style.border = '1px solid #3d8682';
    }
    for (const el of root.querySelectorAll('.bg-light')) {
        if (!el.style.backgroundColor || el.style.backgroundColor === 'rgba(0, 0, 0, 0)')
            el.style.backgroundColor = '#f8f9fa';
    }
    for (const el of root.querySelectorAll('.rounded')) {
        if (!el.style.borderRadius || el.style.borderRadius === '0px') el.style.borderRadius = '0.25rem';
    }
    // Transfer textual content, never the overview's banner/media or executable assets.
    root.querySelectorAll('img,picture,svg,video,audio,iframe,object,embed,canvas,script,style,link,source').forEach(el => el.remove());
    const textStyles = new Set(['text-align','font-size','font-family','font-weight','font-style',
        'color','text-decoration','line-height','margin','margin-top','margin-bottom',
        'margin-left','margin-right','padding','padding-left','padding-right','padding-top','padding-bottom',
        'background-color','border','border-radius','border-top','border-right','border-bottom','border-left',
        'border-top-width','border-top-style','border-top-color','border-right-width','border-right-style','border-right-color',
        'border-bottom-width','border-bottom-style','border-bottom-color','border-left-width','border-left-style','border-left-color',
        'text-indent','list-style-type']);
    for (const el of root.querySelectorAll('*')) {
        for (const prop of [...el.style]) {
            const borderStyle = /^border(?:-(?:top|right|bottom|left))?-(?:width|style|color)$/.test(prop) ||
                /^border-(?:top|bottom)-(?:left|right)-radius$/.test(prop);
            if (!textStyles.has(prop) && !borderStyle) el.style.removeProperty(prop);
        }
        for (const attr of [...el.attributes]) {
            if (!['class','style','href','target','rel','title','colspan','rowspan','start','type','lang','dir'].includes(attr.name)) el.removeAttribute(attr.name);
        }
    }
    // Remove empty image links and wrappers left behind by media removal.
    for (const el of [...root.querySelectorAll('a,p,div,span')].reverse()) {
        if (!el.textContent.trim() && !el.matches('.fas,.far,.fab,.fa') &&
            !el.querySelector('br,i[class],.fas,.far,.fab,.fa')) el.remove();
    }
    const norm = s => s.replace(/\s+/g, ' ').trim();
    const headings = new Set(root.querySelectorAll('h1,h2,h3,h4,h5,h6'));
    for (const el of root.querySelectorAll('p,div')) {
        if ([norm(title).toLowerCase(), 'learning outcomes'].includes(norm(el.textContent).toLowerCase()) &&
            !el.querySelector('h1,h2,h3,h4,h5,h6,p,div')) headings.add(el);
    }
    for (const el of headings) el.style.setProperty('text-align', 'center');
    // Blank-line spacing without inserting empty bullet points.
    for (const li of root.querySelectorAll('li')) li.style.setProperty('margin-bottom', '1em');
    // TinyMCE may serialize this cached attribute instead of the updated style.
    // Drop source-editor caches so the destination editor records the new styles.
    for (const el of root.querySelectorAll('[data-mce-style]')) el.removeAttribute('data-mce-style');
    // Font Awesome uses ::before glyphs; copying classes cannot carry the font.
    // Use the matching, verified shared SVG asset as an ordinary image instead.
    for (const icon of root.querySelectorAll('.fas,.far,.fab,.fa')) {
        const key = [...icon.classList].find(name => iconSources[name]);
        if (!key) throw new Error('No verified image asset for icon: ' + icon.className);
        const img = document.createElement('img');
        img.src = iconSources[key];
        img.className = 'overview-template-icon';
        img.alt = key.slice(3).replaceAll('-', ' ');
        img.style.height = '1em';
        img.style.width = 'auto';
        img.style.verticalAlign = '-0.125em';
        if (icon.classList.contains('fa-lg')) img.style.fontSize = '1.333333em';
        icon.replaceWith(img);
    }
    return root.innerHTML;
}"""


def resolve_icon_sources(page, html, base_url):
    """Resolve Font Awesome 5 icons from the course's existing shared assets."""
    icons = page.evaluate(r"""html => {
        const doc = new DOMParser().parseFromString(html, 'text/html');
        return [...doc.querySelectorAll('.fas,.far,.fab,.fa')].map(el => ({
            classes: [...el.classList],
            family: el.classList.contains('fab') ? 'brands' : el.classList.contains('far') ? 'regular' : 'solid'
        }));
    }""", html)
    sources = {}
    # This is the Font Awesome directory linked by the user's FAR template.
    assets = '/shared/Course File Templates/FAR/_assets/thirdpartylib/fontawesome-free-5.9.0-web/svgs'
    modifiers = {'fa-lg', 'fa-xs', 'fa-sm', 'fa-fw', 'fa-spin', 'fa-pulse', 'fa-border',
                 'fa-pull-left', 'fa-pull-right', 'fa-inverse', 'fa-stack', 'fa-stack-1x', 'fa-stack-2x'}
    for icon in icons:
        candidates = [c for c in icon['classes'] if c.startswith('fa-') and c not in modifiers
                      and not re.fullmatch(r'fa-(?:\d+x|rotate-\d+|flip-\w+)', c)]
        if len(candidates) != 1 or not re.fullmatch(r'fa-[a-z0-9-]+', candidates[0]):
            raise ValueError(f'Cannot identify overview icon: {icon["classes"]}. Overview retained.')
        key = candidates[0]
        url = quote(f'{assets}/{icon["family"]}/{key[3:]}.svg', safe='/')
        if key in sources:
            if sources[key] != url:
                raise ValueError(f'Multiple font families for {key}; overview retained.')
            continue
        response = page.context.request.get(base_url + url)
        try:
            if not response.ok or '<svg' not in response.text()[:2000]:
                raise ValueError(f'Cannot load overview icon asset {url}; overview retained.')
        finally:
            response.dispose()
        sources[key] = url
    return sources

SNAPSHOT = r"""(root, title) => {
    const norm = s => s.replace(/\s+/g, ' ').trim();
    const headings = [...root.querySelectorAll('h1,h2,h3,h4,h5,h6,p,div')].filter(el =>
        /^H[1-6]$/.test(el.tagName) ||
        ([norm(title).toLowerCase(), 'learning outcomes'].includes(norm(el.textContent).toLowerCase()) &&
         !el.querySelector('h1,h2,h3,h4,h5,h6,p,div')));
    const lists = [...root.querySelectorAll('li')];
    return {
        text: norm(root.textContent),
        links: [...root.querySelectorAll('a')].map(el => el.getAttribute('href')),
        images: [...root.querySelectorAll('img')].map(el => el.getAttribute('src')),
        image_details: [...root.querySelectorAll('img')].map(el => ({
            src: el.getAttribute('src') || '', srcset: el.getAttribute('srcset') || '',
            alt: el.getAttribute('alt') || '', title: el.getAttribute('title') || '',
            width: el.getAttribute('width') || '', height: el.getAttribute('height') || '',
            style: el.style.cssText
        })),
        bullets: lists.length,
        icons: [...root.querySelectorAll('img.overview-template-icon')].map(el => el.getAttribute('src')),
        template_boxes: [...root.querySelectorAll('.main-container')].map(el =>
            ['border-top-width','border-top-style','border-top-color','border-right-width',
             'border-right-style','border-right-color','border-bottom-width','border-bottom-style',
             'border-bottom-color','border-left-width','border-left-style','border-left-color',
             'background-color','border-radius','padding-top','padding-right','padding-bottom','padding-left']
                .map(prop => el.style.getPropertyValue(prop))),
        headings: headings.map(el => norm(el.textContent)),
        centered: headings.every(el => getComputedStyle(el).textAlign === 'center'),
        spaced: lists.every(el => parseFloat(getComputedStyle(el).marginBottom) > 0)
    };
}"""

MERGE_DESCRIPTION = r"""({original, textHtml}) => {
    const root = document.createElement('div');
    root.innerHTML = original;
    // Retain the destination's image markup and its layout wrappers, in order.
    // Existing text is replaced by the overview text, not appended repeatedly.
    const images = 'img,picture,svg,[style*="background-image"]';
    const keepImages = node => {
        if (node.nodeType !== Node.ELEMENT_NODE) return null;
        if (node.matches('.overview-template-icon')) return null;
        if (node.matches('script,style,link')) return null;
        if (node.matches(images)) {
            if (node.matches('img,picture,svg')) return node.cloneNode(true);
            const clone = node.cloneNode(false);
            for (const child of node.childNodes) {
                const kept = keepImages(child); if (kept) clone.appendChild(kept);
            }
            return clone;
        }
        const clone = node.cloneNode(false);
        for (const child of node.childNodes) {
            const kept = keepImages(child); if (kept) clone.appendChild(kept);
        }
        return clone.childNodes.length ? clone : null;
    };
    const merged = document.createElement('div');
    for (const child of root.childNodes) {
        const kept = keepImages(child); if (kept) merged.appendChild(kept);
    }
    merged.insertAdjacentHTML('beforeend', textHtml);
    merged.querySelectorAll('[data-mce-style]').forEach(el => el.removeAttribute('data-mce-style'));
    return merged.innerHTML;
}"""

SNAPSHOT_HTML = "({html,title}) => { const root = document.createElement('div'); root.innerHTML = html; return (" + SNAPSHOT + ")(root,title); }"


def prepare_description(page, original_html, formatted_text, title):
    original = page.evaluate(SNAPSHOT_HTML, {'html': original_html, 'title': title})
    text = page.evaluate(SNAPSHOT_HTML, {'html': formatted_text, 'title': title})
    # The only images transferred from an overview are verified icon assets.
    if text['images'] != text.get('icons', []):
        raise ValueError('Overview contains unexpected images; no save allowed.')
    html = page.evaluate(MERGE_DESCRIPTION, {'original': original_html, 'textHtml': formatted_text})
    expected = page.evaluate(SNAPSHOT_HTML, {'html': html, 'title': title})
    for key in ('images', 'image_details'):
        # Ignore icons from an earlier attempt when merging again.
        old_icons = set(original.get('icons', []))
        retained = [item for item in original[key]
                    if (item if key == 'images' else item['src']) not in old_icons]
        if expected[key] != retained + text[key]:
            raise ValueError('Preparing the description changed an existing module image; no save allowed.')
    return html, expected


def _image_url(value):
    # Editors may percent-encode spaces/Unicode on save. Preserve URL structure,
    # hosts, queries and encoded reserved characters: do not unquote whole URLs.
    if value is None:
        return None
    encoded = quote(value, safe="/:?#[]@!$&'()*+,;=%~")
    return re.sub(r'%[0-9a-fA-F]{2}', lambda match: match.group().upper(), encoded)


def _image_details(details):
    if details is None:
        return None
    return [dict(item, src=_image_url(item['src'])) for item in details]


def verify_copy(source: dict, saved: dict) -> None:
    if 'icons' in source and list(map(_image_url, source['icons'])) != list(map(_image_url, saved.get('icons', []))):
        raise ValueError('Overview icons changed or disappeared; overview will NOT be deleted.')
    if 'template_boxes' in source and source['template_boxes'] != saved.get('template_boxes'):
        raise ValueError('Overview border or box formatting changed; overview will NOT be deleted.')
    for key in ('text', 'links', 'bullets', 'headings'):
        if source[key] != saved[key]:
            raise ValueError(f'Saved description differs from overview ({key}); overview will NOT be deleted.')
    if list(map(_image_url, source['images'])) != list(map(_image_url, saved['images'])):
        raise ValueError('Saved description differs from overview (images); overview will NOT be deleted.')
    if 'image_details' in source and _image_details(source['image_details']) != _image_details(saved.get('image_details')):
        raise ValueError('Existing module image attributes changed; overview will NOT be deleted.')
    if not saved['centered'] or not saved['spaced']:
        raise ValueError('Saved formatting did not persist; overview will NOT be deleted.')


def _content_frame(page, title):
    return page.locator('iframe').and_(page.get_by_title(title, exact=True)).content_frame


def _edit(page, url, title, editor_title):
    from playwright.sync_api import expect
    page.goto(url, wait_until='domcontentloaded')
    content = _content_frame(page, title)
    content.get_by_role('button', name='Options', exact=True).click()
    content.get_by_text('Edit', exact=True).click()
    editor = _content_frame(page, editor_title).locator('[contenteditable="true"]')
    expect(editor).to_have_count(1)
    expect(editor).to_be_visible()
    expect(editor).to_be_editable()
    return editor


def _cancel(page, editor):
    from playwright.sync_api import expect
    page.get_by_role('button', name='Cancel', exact=True).click()
    expect(editor).not_to_be_visible()


def _replace_editor_html(editor, html):
    editor.click()
    editor.press('ControlOrMeta+a')
    inserted = editor.evaluate("""(el, html) => {
        el.focus();
        const ok = el.ownerDocument.execCommand('insertHTML', false, html);
        el.dispatchEvent(new Event('input', {bubbles:true}));
        el.dispatchEvent(new Event('change', {bubbles:true}));
        return ok;
    }""", html)
    if not inserted:
        raise ValueError('Rich-text insertion failed; overview has not been deleted.')


def _delete_overview(page, url, title, overview_title):
    from playwright.sync_api import expect
    page.goto(url, wait_until='domcontentloaded')
    content = _content_frame(page, title)
    content.get_by_role('button', name='Options', exact=True).click()
    content.get_by_text('Delete', exact=True).click()
    dialog_iframe = page.locator('iframe').and_(page.get_by_title('Delete Topic', exact=True))
    dialog = dialog_iframe.content_frame
    expect(dialog.get_by_role('heading', name='Delete Topic', exact=True)).to_be_visible(timeout=30_000)
    # Brightspace's dialog omits the topic title; its URL identifies the target.
    confirmation_url = urlparse(dialog.locator('body').evaluate('el => el.ownerDocument.location.href'))
    original_url = urlparse(url)
    course_id = original_url.path.split('/lessons/')[1].split('/')[0]
    topic_id = original_url.path.rstrip('/').split('/')[-1]
    if (confirmation_url.netloc != original_url.netloc
            or confirmation_url.path != f'/d2l/le/content/{course_id}/delete/CreateSCDialog'
            or parse_qs(confirmation_url.query).get('objectId') != [topic_id]
            or parse_qs(confirmation_url.query).get('deletableObjectType') != ['0']):
        raise ValueError('Delete confirmation does not identify the expected overview topic.')
    keep_file = dialog.get_by_role('radio', name='Remove the topic from Content but keep the associated file or activity in the course.', exact=True)
    keep_file.check()
    expect(keep_file).to_be_checked()
    dialog.get_by_role('button', name='Delete', exact=True).click()
    expect(dialog_iframe).not_to_be_visible(timeout=30_000)


def _completed_record(course_id, module_id):
    results = Path(__file__).resolve().parent / 'results'
    for path in sorted(results.glob(f'modules-{course_id}-*/module-*.json'), reverse=True):
        try:
            record = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        if (record.get('status') == 'completed'
                and str(record.get('course_id')) == str(course_id)
                and str(record.get('module', {}).get('module_id')) == module_id
                and isinstance(record.get('source_snapshot'), dict)):
            return record
    return None


def _discover_resumable(page, course, base_url, start_module, end_module, *, skip_log=None):
    skipped = set()
    while True:
        try:
            options = {'skipped_ids': skipped} if skipped else {}
            return discover_modules(page, base_url, course['course_id'],
                                    start=start_module, end=end_module, **options)
        except MissingOverviewError as missing:
            if missing.module_id in skipped:
                raise ValueError(f'Discovery repeatedly reported skipped module {missing.title}.') from missing
            url = f"{base_url}/d2l/le/lessons/{course['course_id']}/units/{missing.module_id}"
            skipped.add(missing.module_id)
            entry = {'course_id': course['course_id'], 'course_name': course['course_name'],
                     'module': {'number': missing.number, 'title': missing.title,
                                'module_id': missing.module_id},
                     'module_url': url, 'status': 'skipped',
                     'reason': 'No matching overview topic found; no module changes made.'}
            if skip_log is not None:
                skip_log.append(entry)
            print(f'  Skipped {missing.title}: {entry["reason"]}')
            print(f'    Module link: {url}')


def apply_steps(page: Page, course: dict[str, str], base_url: str, *,
                start_module: int | None = None, end_module: int | None = None) -> None:
    from playwright.sync_api import expect
    course_id = course['course_id']
    course_name = course['course_name']
    # Explicit command-line arguments take priority over legacy debug-session fields.
    start_module = int(course.get('_start_module', '1')) if start_module is None else start_module
    end_module = int(course.get('_end_module', '15')) if end_module is None else end_module
    print('  Opening Content...')
    page.get_by_role('link', name='Content', exact=True).click()
    page.wait_for_url(
        re.compile(re.escape(base_url) + rf'/d2l/le/(?:lessons|content)/{re.escape(course_id)}(?:[/?#]|$)'),
        wait_until='domcontentloaded',
    )
    print(f'  Content opened. Checking overviews for modules {start_module}-{end_module}...')
    skip_log = []
    try:
        plans = _discover_resumable(page, course, base_url, start_module, end_module, skip_log=skip_log)
    except NoModulesFound:
        raise
    except ValueError as exc:
        raise PreflightError(f'Selected modules {start_module}-{end_module}: {exc}. '
                             'No course changes were made in this run.') from exc
    run_dir = Path(__file__).resolve().parent / 'results' / f'modules-{course_id}-{datetime.now():%Y%m%d-%H%M%S-%f}'
    run_dir.mkdir(parents=True)
    for entry in skip_log:
        (run_dir / f"module-{entry['module']['number']:02}.json").write_text(
            json.dumps(entry, indent=2, ensure_ascii=False), encoding='utf-8')
    course['_progress'] = {'completed': 0, 'skipped': len(skip_log), 'write_attempted': False}
    course.get('_flush_report', lambda: None)()
    print(f'  Validated all 15 modules; processing {len(plans)} overview(s). Backups and progress: {run_dir}')
    for plan in plans:
        print(f'  [{plan.number}/15] {plan.title}')
        record = {'course_id': course_id, 'course_name': course_name,
                  'module': plan.__dict__, 'status': 'started'}
        backup_file = run_dir / f'module-{plan.number:02}.json'

        def checkpoint(status):
            record['status'] = status
            backup_file.write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding='utf-8')
            if status == 'backed_up_before_replacement':
                course['_progress']['write_attempted'] = True
            if status == 'completed':
                course['_progress']['completed'] += 1
            course.get('_flush_report', lambda: None)()

        checkpoint('started')
        topic_url = f'{base_url}/d2l/le/lessons/{course_id}/topics/{plan.topic_id}'
        module_url = f'{base_url}/d2l/le/lessons/{course_id}/units/{plan.module_id}'
        topic_title = f'{plan.overview_title} - {course_name}'
        module_title = f'{plan.title} - {course_name}'
        try:
            source = _edit(page, topic_url, topic_title, 'Page Content')
            source_html = source.inner_html()
            source_snapshot = source.evaluate(SNAPSHOT, plan.overview_title)
            if not source_snapshot['text']:
                raise ValueError('Overview is empty; no changes made to this module.')
            record['overview_html'] = source_html
            record['source_snapshot'] = source_snapshot
            styled_html = source.evaluate(CAPTURE_FORMATTED_HTML)
            record['styled_overview_html'] = styled_html
            icon_sources = resolve_icon_sources(page, styled_html, base_url)
            record['icon_sources'] = icon_sources
            formatted_html = page.evaluate(FORMAT_OVERVIEW, {'html': styled_html, 'title': plan.overview_title,
                                                          'iconSources': icon_sources})
            record['formatted_text_html'] = formatted_html
            checkpoint('overview_read')
            _cancel(page, source)

            destination = _edit(page, module_url, module_title, 'Description')
            record['original_description_html'] = destination.inner_html()
            formatted_html, expected_snapshot = prepare_description(
                page, record['original_description_html'], formatted_html, plan.overview_title)
            record['replacement_html'] = formatted_html
            record['expected_snapshot'] = expected_snapshot
            record['copy_policy'] = 'text_preserve_images_v1'
            checkpoint('backed_up_before_replacement')
            _replace_editor_html(destination, formatted_html)
            record['inserted_snapshot'] = destination.evaluate(SNAPSHOT, plan.overview_title)
            verify_copy(expected_snapshot, record['inserted_snapshot'])
            page.get_by_role('button', name='Save and Close', exact=True).click()
            expect(destination).not_to_be_visible()
            checkpoint('description_saved')

            # Reopen from the server and verify before the destructive final step.
            saved = _edit(page, module_url, module_title, 'Description')
            record['saved_description_html'] = saved.inner_html()
            record['saved_snapshot'] = saved.evaluate(SNAPSHOT, plan.overview_title)
            verify_copy(expected_snapshot, record['saved_snapshot'])
            _cancel(page, saved)
            checkpoint('description_verified')

            _delete_overview(page, topic_url, topic_title, plan.overview_title)
            if contains_topic(read_toc(page, base_url, course_id), plan.topic_id):
                raise ValueError('Overview still appears in course structure after Delete.')
            checkpoint('completed')
        except Exception as exc:
            record['failed_after'] = record['status']
            record['error'] = str(exc)
            checkpoint('failed')
            raise RuntimeError(f'{plan.title}: {exc}. See {backup_file}') from exc
