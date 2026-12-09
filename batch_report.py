"""Persist every selected course, including those left unattempted on a stop."""
import csv


class BatchReport:
    fields = ['course_name', 'course_url', 'start_module', 'end_module', 'status',
              'completed_modules', 'skipped_modules', 'detail']

    def __init__(self, path, courses, start, end):
        self.path = path
        self.attention_path = path.with_name(path.stem + '-attention.csv')
        self.courses = {c['course_name']: c for c in courses}
        self.rows = {name: dict(course_name=name, start_module=start, end_module=end,
                                status='not_started', completed_modules=0, skipped_modules=0,
                                detail='Not attempted in this run.') for name in self.courses}

    def __enter__(self):
        self.flush()
        print(f'Unmodified / partial / unattempted courses: {self.attention_path}')
        return self

    def __exit__(self, *args):
        self.flush()

    def writeheader(self):
        pass

    def writerow(self, row):
        self.rows[row['course_name']].update(row)
        self.flush()

    def flush(self):
        rows = []
        for name, stored in self.rows.items():
            row = dict(stored)
            progress = self.courses[name].get('_progress', {})
            done = progress.get('completed', 0)
            skipped = progress.get('skipped', 0)
            row.update(completed_modules=done, skipped_modules=skipped)
            if row['status'] == 'passed':
                row['status'] = ('unmodified' if not done else
                                 'partially_modified' if skipped else 'completed')
                if skipped:
                    row['detail'] += f'; {skipped} module(s) had no matching overview (possibly processed previously).'
            elif row['status'] in ('failed', 'in_progress'):
                row['status'] = ('partially_modified' if done else
                                 'possibly_modified' if progress.get('write_attempted') else 'unmodified')
            elif row['status'] == 'skipped':
                row['status'] = 'unmodified'
            rows.append(row)
        for path, selected in ((self.path, rows),
                               (self.attention_path, [r for r in rows if r['status'] != 'completed'])):
            with path.open('w', newline='', encoding='utf-8-sig') as stream:
                writer = csv.DictWriter(stream, fieldnames=self.fields, restval='')
                writer.writeheader()
                writer.writerows(selected)
