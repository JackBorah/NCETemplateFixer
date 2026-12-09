"""Restore original module images from an explicitly chosen pre-copy backup.

Call repair_images(page, course, base_url, backup_path) from debug_session.py.
Only completed modules whose current description still matches their report
are eligible. Current text is retained; no content topics are created or deleted.
"""
from datetime import datetime
import json
from pathlib import Path

from playwright.sync_api import expect
import course_steps as steps


def repair_images(page, course, base_url, backup_path):
    original = json.loads(Path(backup_path).read_text(encoding='utf-8'))
    if str(original['course_id']) != course['course_id']:
        raise ValueError('Image backup belongs to a different course.')
    module = original['module']
    completed = steps._completed_record(course['course_id'], module['module_id'])
    if completed is None:
        raise ValueError('No completed report for this module.')
    url = f"{base_url}/d2l/le/lessons/{course['course_id']}/units/{module['module_id']}"
    title = f"{module['title']} - {course['course_name']}"
    editor = steps._edit(page, url, title, 'Description')
    current_html = editor.inner_html()
    try:
        steps.verify_copy(completed.get('expected_snapshot', completed['source_snapshot']),
                          editor.evaluate(steps.SNAPSHOT, module['overview_title']))
    except Exception:
        steps._cancel(page, editor)
        raise
    text = page.evaluate(steps.FORMAT_OVERVIEW, {'html': current_html, 'title': module['overview_title']})
    replacement, expected = steps.prepare_description(page, original['original_description_html'], text, module['overview_title'])
    record = dict(completed, status='image_repair_started',
                  before_image_repair_html=current_html, image_backup_path=str(Path(backup_path).resolve()),
                  original_description_html=original['original_description_html'],
                  expected_snapshot=expected, replacement_html=replacement,
                  copy_policy='text_preserve_images_v1')
    directory = Path(__file__).resolve().parent / 'results' / f"modules-{course['course_id']}-{datetime.now():%Y%m%d-%H%M%S-%f}"
    directory.mkdir(parents=True)
    report = directory / f"module-{module['number']:02}.json"

    def checkpoint(status):
        record['status'] = status
        report.write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding='utf-8')

    checkpoint('image_repair_started')
    try:
        steps._replace_editor_html(editor, replacement)
        steps.verify_copy(expected, editor.evaluate(steps.SNAPSHOT, module['overview_title']))
        page.get_by_role('button', name='Save and Close', exact=True).click()
        expect(editor).not_to_be_visible()
        checkpoint('image_repair_saved')
        saved = steps._edit(page, url, title, 'Description')
        try:
            steps.verify_copy(expected, saved.evaluate(steps.SNAPSHOT, module['overview_title']))
            record['saved_description_html'] = saved.inner_html()
        finally:
            steps._cancel(page, saved)
        checkpoint('completed')
        print(f"Restored and verified original images for {module['title']}. Report: {report}")
        return str(report)
    except Exception as exc:
        record['error'] = str(exc)
        checkpoint('failed')
        raise
