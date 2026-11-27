"""Check the shell helpers and guarded update of the accepted Zsh files."""

import os
from pathlib import Path
import subprocess
import tempfile
import unittest

import test_link_dispatch_update as prior
import build_zsh_python_update as builder
from zsh_python_transform import VENV_HELPERS


class Helpers(unittest.TestCase):
    def test_activation_preserves_env_file_and_pycd_uses_resolved_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            activate = root/'hive/project/bin/activate'
            activate.parent.mkdir(parents=True)
            activate.write_text('export VIRTUAL_ENV="$VENV_HOME/project"\n')
            project = root/'project'
            project.mkdir()
            (root/'env').write_text('project data')
            env = {**os.environ, 'VENV_HOME':str(root/'hive'),'PROJECT':str(project)}
            script = VENV_HELPERS.decode()+'''
set -u
py "$PROJECT" || exit 10
[[ ! -L env && $(<env) == 'project data' ]] || exit 11
pycd "$PROJECT" || exit 12
[[ $PWD == "$VENV_HOME/project" ]] || exit 13
builtin cd -- "$PROJECT"
py "$PROJECT/missing" && exit 14
[[ ! -e env && ! -L env ]] || exit 15
py . || exit 16
[[ -L env && env -ef "$VIRTUAL_ENV" ]] || exit 17
'''
            p=subprocess.run(['zsh','-fc',script],cwd=root,env=env,capture_output=True,text=True,timeout=15)
            self.assertEqual(p.returncode,0,p.stdout+p.stderr)

    def test_failed_activation_leaves_project_and_prompt_alone(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            activate=root/'hive/venv/bin/activate'
            activate.parent.mkdir(parents=True)
            activate.write_text('return 7\n')
            env={**os.environ,'VENV_HOME':str(root/'hive')}
            script=VENV_HELPERS.decode()+'''
PS1=original
pycd
[[ $? == 7 && $PS1 == original && ! -L env && ! -e env ]]
'''
            p=subprocess.run(['zsh','-fc',script],cwd=root,env=env,capture_output=True,text=True,timeout=15)
            self.assertEqual(p.returncode,0,p.stderr)


@unittest.skipUnless(os.environ.get('ZSH_PYTHON_FIXTURE'), 'Accepted Zsh input fixture unavailable')
class Receiver(unittest.TestCase):
    invoke = prior.Receiver.invoke
    report = prior.Receiver.report
    inventory = prior.Receiver.inventory

    def test_apply_repeat_rollback_and_conflict(self):
        prior.Receiver.setUp(self)
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.artifact=Path(os.environ.get('ZSH_PYTHON_ARTIFACT') or Path(temp.name)/'update.py')
        if 'ZSH_PYTHON_ARTIFACT' not in os.environ:
            builder.build('HEAD',self.artifact)
        fixture=Path(os.environ['ZSH_PYTHON_FIXTURE'])
        self.env['XDG_CONFIG_HOME']=str(self.home/'.config')
        for name in builder.AFTER:
            target=self.home/name
            target.parent.mkdir(parents=True,exist_ok=True)
            target.write_bytes((fixture/target.name).read_bytes())
        original=self.inventory()
        self.assertEqual(self.invoke('--plan')[0],0,self.error)
        code,result=self.invoke()
        self.assertEqual(code,0,self.error)
        report=self.report()
        self.assertTrue(report['protected_preserved'])
        self.assertEqual(set(report['installed']),set(builder.AFTER))
        self.assertEqual(self.invoke()[1]['status'],'ALREADY_REPAIRED')
        funcs=(self.home/builder.FUNCTIONS).read_bytes()
        start=funcs.index(b'typeset -ga +U DIR_HISTORY_BACK')
        end=funcs.index(b'# up: Go up N levels',start)
        history=funcs[start:end].decode()
        for name in 'ABC':
            (self.home/name).mkdir()
        commands=history+'''
set -u
builtin cd A && builtin cd ../B && builtin cd ../A && builtin cd ../C || exit 10
bk && [[ ${PWD:t} == A ]] || exit 11
bk && [[ ${PWD:t} == B ]] || exit 12
fwd && [[ ${PWD:t} == A ]] || exit 13
fwd && [[ ${PWD:t} == C ]] || exit 14
'''
        p=subprocess.run(['zsh','-fc',commands],cwd=self.home,capture_output=True,text=True,timeout=15)
        self.assertEqual(p.returncode,0,p.stdout+p.stderr)
        journal=Path(result['transaction'])/'journal.json'
        self.assertEqual(self.invoke('--rollback',str(journal))[0],0,self.error)
        self.assertEqual(self.inventory(),original)
        with (self.home/builder.ALIAS).open('ab') as stream:
            stream.write(b'\n# local edit\n')
        edited=self.inventory()
        self.assertEqual(self.invoke()[0],1)
        self.assertEqual(self.inventory(),edited)


if __name__ == '__main__':
    unittest.main(verbosity=2)
