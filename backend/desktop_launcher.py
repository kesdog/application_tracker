"""Entry point for native desktop executables and isolated recovery."""
import os
from pathlib import Path
import traceback
import sys

if __name__ == "__main__":
    try:
        import argparse
        parser = argparse.ArgumentParser(description='Application Tracker desktop and recovery')
        parser.add_argument('--data-dir', type=Path)
        parser.add_argument('--restore-backup', type=Path)
        parser.add_argument('--backup-directory', type=Path)
        parser.add_argument('--headless', action='store_true', help='Use the foreground browser/CLI host')
        args = parser.parse_args()
        if args.data_dir:
            os.environ['APP_DATA_DIR'] = str(args.data_dir.resolve())
        if args.headless:
            os.environ['APP_DESKTOP_HEADLESS'] = '1'
        if args.restore_backup and args.backup_directory:
            raise ValueError('Choose backup or restore')
        if args.backup_directory:
            if not args.data_dir:
                raise ValueError('Backup requires an explicit --data-dir')
            from app.backup import backup_workspace, restore_workspace
            from app.desktop import workspace_lock
            import tempfile
            with workspace_lock(args.data_dir):
                backup_workspace(args.data_dir, args.backup_directory)
                import json
                from app import __version__
                (args.backup_directory / 'update-origin.json').write_text(json.dumps({'application_version': __version__}) + '\n', encoding='utf-8')
                # Exercise a positive restore before allowing the installer to replace this build.
                with tempfile.TemporaryDirectory(prefix='tracker-update-restore-') as checked:
                    restore_workspace(args.backup_directory, Path(checked))
        elif args.restore_backup:
            if not args.data_dir:
                raise ValueError('Recovery requires --data-dir pointing to a new empty directory')
            from app.backup import restore_bundle
            restore_bundle(args.restore_backup, args.data_dir)
            (args.data_dir / 'recovery-success.txt').write_text('Recovery complete. Launch ApplicationTracker.exe --data-dir "' + str(args.data_dir.resolve()) + '"\n', encoding='utf-8')
        else:
            from app.desktop import run
            run()
    except Exception as exc:
        from app.config import desktop_data_dir
        error_dir = Path(os.environ.get('APP_DATA_DIR', desktop_data_dir()))
        error_dir.mkdir(parents=True, exist_ok=True)
        (error_dir / "startup-error.log").write_text(traceback.format_exc(), encoding="utf-8")
        if sys.platform == 'win32' and os.environ.get("APP_DESKTOP_NO_BROWSER") != "1":
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, str(exc), "Application Tracker", 0x10)
        if os.environ.get('APP_DESKTOP_SMOKE') == '1':
            raise SystemExit(1) from None
        raise
