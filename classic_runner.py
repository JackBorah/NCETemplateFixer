"""Compatibility entry point for the shared CSV runner in classic mode."""
from brightspace_runner import main


def run(start_module=1, end_module=15, slow_ms=350, *, csv_path=None,
        base_url=None, confirm_each=False, limit=None):
    args = ['--classic', '--start-module', str(start_module),
            '--end-module', str(end_module), '--slow-ms', str(slow_ms)]
    if csv_path is not None:
        args += ['--csv', str(csv_path)]
    if base_url is not None:
        args += ['--base-url', base_url]
    if confirm_each:
        args.append('--confirm-each')
    if limit is not None:
        args += ['--limit', str(limit)]
    return main(args)


if __name__ == '__main__':
    import sys
    raise SystemExit(main(['--classic', *sys.argv[1:]]))
