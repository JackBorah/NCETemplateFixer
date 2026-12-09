"""Guarded repair from an explicitly identified retained overview source file."""
import json
from pathlib import Path
from urllib.parse import urlparse
from datetime import datetime
from module_plan import ModulePlan
import classic_steps as classic


def repair(page, report_path, source_path):
    classic.assert_authorized_page(page)
    prior = json.loads(Path(report_path).read_text(encoding='utf-8'))
    if prior['course_id'] != classic.COURSE_ID or not source_path.startswith(f'/content/enforced/{classic.COURSE_ID}-'):
        raise ValueError('Repair is outside the authorized course.')
    plan = ModulePlan(**prior['module'])
    probe = page.context.new_page()
    try:
        probe.goto(classic.BASE_URL + source_path, wait_until='load')
        if urlparse(probe.url).path != source_path:
            raise ValueError('Retained source file redirected unexpectedly.')
        raw, styled, formatted = classic.capture_overview(page, probe.locator('body'), plan)
    finally:
        probe.close()
    editor = classic.open_description(page, plan)
    # Repair only if no one has changed the saved result since the previous run.
    classic.verify_copy(prior['expected_snapshot'], editor.evaluate(classic.SNAPSHOT, plan.overview_title))
    original = editor.inner_html()
    output = Path(report_path).parent / f'repair-module-{plan.number:02}-{datetime.now():%H%M%S}.json'
    record = {'course_id': classic.COURSE_ID, 'module': plan.__dict__, 'source_path': source_path,
              'original_description_html': original, 'overview_html': raw, 'styled_overview_html': styled,
              'status': 'backed_up_before_repair'}
    def save(status):
        record['status'] = status
        output.write_text(json.dumps(record, indent=2), encoding='utf-8')
    save('backed_up_before_repair')
    formatted = classic.upload_icons(page, editor, formatted)
    replacement, _ = classic.common.prepare_description(page, original, formatted, plan.overview_title)
    expected = page.evaluate("async ({html,title})=>{const root=document.createElement('div');root.innerHTML=html;return await (" + classic.SNAPSHOT + ")(root,title);}", {'html': replacement, 'title': plan.overview_title})
    record.update(replacement_html=replacement, expected_snapshot=expected)
    save('prepared_repair')
    classic.source_code_replace(page, replacement)
    classic.verify_copy(expected, editor.evaluate(classic.SNAPSHOT, plan.overview_title))
    classic.save_description(page, editor)
    save('description_saved')
    classic.verify_saved_description(page, plan, expected, record)
    save('completed')
    return output
