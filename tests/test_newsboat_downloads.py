"""Exercise the actual installed entry points in an isolated Newsboat home."""

import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'scripts/local-bin-tooling'


class Downloads(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='newsboat-download-')
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.bin = self.home / 'bin'
        self.bin.mkdir()
        backend = self.home / '.config/4ndr0tools/newsboat'
        backend.mkdir(parents=True)
        self.backend = backend / 'downloads.py'
        shutil.copyfile(SOURCE / 'newsboat-downloads.py', self.backend)
        for name in ('qndl','podentr','queueandnotify'):
            shutil.copy2(SOURCE / name, self.bin / name)
        self.queue = self.home / 'data/newsboat/queue'
        self.queue.parent.mkdir(parents=True)
        self.queue.write_bytes(b'')
        self.db = self.home / 'state/4ndr0-newsboat/queue.sqlite3'
        self.log = self.home / 'calls.jsonl'
        self.env = {**os.environ, 'HOME':str(self.home), 'XDG_DATA_HOME':str(self.home/'data'),
                    'XDG_STATE_HOME':str(self.home/'state'), 'LOG':str(self.log),
                    'PATH':f'{self.bin}:/usr/bin:/bin', 'PYTHONDONTWRITEBYTECODE':'1'}
        self.fake('tsp','record(sys.argv[1:]); print(os.environ.get("TSP_REPLY", "17")); sys.exit(int(os.environ.get("TSP_EXIT", "0")))')
        self.fake('curl','record(sys.argv[1:]); sys.stdout.write(os.environ.get("RESULT", "downloaded")); sys.exit(int(os.environ.get("CURL_EXIT", "0")))')
        self.fake('notify-send','record(sys.argv[1:])')

    def fake(self, name, code):
        path = self.bin/name
        path.write_text(f'#!{sys.executable}\nimport json, os, sys\nfrom pathlib import Path\n'
                        'def record(data):\n'
                        '    with open(os.environ["LOG"], "a") as out:\n'
                        '        print(json.dumps([Path(sys.argv[0]).name, data]), file=out)\n'
                        + code + '\n')
        path.chmod(0o755)

    def run_cli(self, *args):
        return subprocess.run(args, cwd=self.home, env=self.env, text=True, capture_output=True,timeout=10)

    def entry(self, name, *args):
        return self.run_cli(str(self.bin/name), *args)

    def drain(self):
        return self.run_cli(sys.executable,str(self.backend),'drain')

    def states(self):
        with sqlite3.connect(self.db) as db:
            return db.execute('SELECT status FROM jobs ORDER BY id').fetchall()

    def commands(self, name):
        if not self.log.exists():
            return []
        return [data for action,data in map(json.loads, self.log.read_text().splitlines()) if action==name]

    def test_queue_refusal_and_bad_job_reply_keep_exact_source_for_retry(self):
        original = b"https://example.invalid/it's.mp3 \"show \\\"alpha\\\".mp3\"\n"
        self.queue.write_bytes(original)
        self.env['TSP_EXIT'] = '1'
        self.assertEqual(self.entry('queueandnotify').returncode,1)
        self.assertEqual(self.states(),[('pending',)])
        self.env.update(TSP_EXIT='0',TSP_REPLY='ambiguous')
        self.assertEqual(self.entry('queueandnotify').returncode,1)
        self.assertEqual(self.queue.read_bytes(),original)
        self.env['TSP_REPLY'] = '23'
        self.assertEqual(self.entry('queueandnotify').returncode,0)
        self.assertEqual(self.drain().returncode,0)
        self.assertEqual(self.drain().returncode,0)
        self.assertEqual(len(self.commands('curl')),1)
        self.assertEqual(self.commands('curl')[0][-1],"https://example.invalid/it's.mp3")
        self.assertEqual((self.home/'show "alpha".mp3').read_text(),'downloaded')
        self.assertEqual(self.states(),[('done',)])
        self.assertEqual(self.queue.read_bytes(),original)
        self.assertEqual(len(self.commands('notify-send')),1)

    def test_partial_row_and_append_during_download_stay_in_producer_file(self):
        first=b'\xc2\xa0\nhttps://example.invalid/a "one file.mp3"\n'
        incomplete=b'https://example.invalid/b "two file.mp3"'
        self.queue.write_bytes(first + incomplete)
        result=self.entry('queueandnotify','--check')
        self.assertEqual(result.returncode,0)
        self.assertIn('Waiting for a newline',result.stderr)
        self.assertFalse(self.db.exists())
        self.assertEqual(self.entry('queueandnotify').returncode,0)
        self.fake('curl','record(sys.argv[1:]); sys.stdout.write("data"); '
                  'path=Path(os.environ["QUEUE"]); '
                  'path.write_bytes(path.read_bytes() + b"\\n") if not path.read_bytes().endswith(b"\\n") else None')
        self.env['QUEUE']=str(self.queue)
        self.assertEqual(self.drain().returncode,0)
        self.assertEqual(self.entry('queueandnotify').returncode,0)
        self.assertEqual(self.drain().returncode,0)
        self.assertEqual(self.queue.read_bytes(),first+incomplete+b'\n')
        self.assertEqual(self.states(),[('done',),('done',)])
        self.assertEqual(len(self.commands('curl')),2)

    def test_existing_file_and_downloader_failure_can_retry_without_clobbering(self):
        target=self.home/'existing.mp3'
        target.write_text('my file')
        self.queue.write_bytes(b'https://example.invalid/a "existing.mp3"\n'
                               b'https://example.invalid/b "retry.mp3"\n')
        self.assertEqual(self.entry('queueandnotify').returncode,0)
        self.env['CURL_EXIT']='22'
        self.assertEqual(self.drain().returncode,1)
        self.assertEqual(target.read_text(),'my file')
        self.assertFalse((self.home/'retry.mp3').exists())
        self.assertFalse(list(self.home.glob('.4ndr0-download-*')))
        self.assertFalse(self.commands('notify-send'))
        self.assertEqual(self.states(),[('failed',),('failed',)])
        self.assertIn('failed',self.entry('queueandnotify','--status').stdout)
        self.env['CURL_EXIT']='0'
        target.rename(self.home/'owned-copy.mp3')
        self.assertEqual(self.entry('queueandnotify','--retry').returncode,0)
        self.assertEqual(self.drain().returncode,0)
        self.assertEqual((self.home/'owned-copy.mp3').read_text(),'my file')
        self.assertEqual(self.states(),[('done',),('done',)])

    def test_recovery_after_link_uses_journaled_inode_without_redownloading(self):
        self.queue.write_bytes(b'https://example.invalid/show "show.mp3"\n')
        self.assertEqual(self.entry('queueandnotify').returncode,0)
        target = self.home/'show.mp3'
        staged = self.home/'.4ndr0-download-disposable'
        staged.write_text('published')
        os.link(staged,target)
        dev,ino = staged.stat().st_dev,staged.stat().st_ino
        with sqlite3.connect(self.db) as db:
            db.execute("UPDATE jobs SET status='ready',temporary=?,device=?,inode=?",
                       (os.fsencode(staged),str(dev),str(ino)))
        self.assertEqual(self.drain().returncode,0)
        self.assertFalse(staged.exists())
        self.assertEqual(target.read_text(),'published')
        self.assertEqual(self.states(),[('done',)])
        self.assertFalse(self.commands('curl'))

    def test_direct_audio_profile_passes_literal_filename_template_and_url(self):
        self.fake('yt-dlp','record(sys.argv[1:]); sys.exit(int(os.environ.get("YT_EXIT", "0")))')
        url='https://example.invalid/?a=literal;*'
        command='yt-dlp -o "%(title)s.%(ext)s" -f bestaudio --embed-metadata --restrict-filenames'
        self.assertEqual(self.entry('qndl',url,command).returncode,0)
        submitted, = self.commands('tsp')
        self.env['YT_EXIT']='9'
        result=self.run_cli(*submitted)
        self.assertEqual(result.returncode,9)
        self.assertEqual(self.commands('yt-dlp'),[['-o','%(title)s.%(ext)s','-f','bestaudio',
                                                  '--embed-metadata','--restrict-filenames','--',url]])
        self.assertEqual(len(self.commands('notify-send')),1)
        self.assertEqual(self.entry('qndl','https://example.invalid/with%20space.pdf?query=1','curl -LO').returncode,0)
        self.assertEqual(self.run_cli(*self.commands('tsp')[-1]).returncode,0)
        self.assertEqual((self.home/'with space.pdf').read_text(),'downloaded')

    def test_watch_process_sees_new_rows_without_touching_source(self):
        watcher = subprocess.Popen([str(self.bin/'podentr')], cwd=self.home,env=self.env,
                                   stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        try:
            raw=b'https://example.invalid/watched "watch.mp3"\n'
            self.queue.write_bytes(raw)
            until=time.monotonic()+5
            while not self.commands('tsp') and watcher.poll() is None and time.monotonic()<until:
                time.sleep(.05)
            self.assertEqual(len(self.commands('tsp')),1)
            self.assertEqual(self.queue.read_bytes(),raw)
            self.assertEqual(self.states(),[('pending',)])
        finally:
            watcher.terminate()
            watcher.communicate(timeout=5)

    def test_alternate_ts_must_identify_itself_as_task_spooler(self):
        (self.bin/'tsp').unlink()
        self.env['PATH'] = str(self.bin)
        python = self.bin/'python3'
        python.symlink_to(sys.executable)
        self.queue.write_bytes(b'https://example.invalid/show "show.mp3"\n')
        self.fake('ts','record(sys.argv[1:]); print("moreutils ts")')
        rc = self.entry('queueandnotify')
        self.assertEqual(rc.returncode,1,rc.stderr)
        self.assertEqual(self.commands('ts'),[['-V']])
        self.assertEqual(self.states(),[('pending',)])
        self.fake('ts','record(sys.argv[1:]); print("Task Spooler v1.0.3" if sys.argv[1:] == ["-V"] else "29")')
        rc = self.entry('queueandnotify')
        self.assertEqual(rc.returncode,0,rc.stderr)
        self.assertEqual(self.commands('ts')[-1][-1],'drain')


if __name__ == '__main__':
    unittest.main(verbosity=2)
