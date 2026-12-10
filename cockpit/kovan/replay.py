"""Replay a crew gate on a prepared change, for experiments.

kovan builds the task a gate role gets in a crew — its charter, the milestone, the staged diff (staged, held back and
masked as in a crew), optionally the security scans' output, the block rules and the reply contract — and runs ONE
reviewer turn in a fresh, read-only Claude Code session in a throwaway worktree. It records the decision, the
findings and the tokens. The repository and its working tree are never touched.

    python3 -m kovan.replay CASES.jsonl --out RESULTS.jsonl [--model M] [--effort E] [--scan CMD] [--lang en|tr]
                            [--role security] [--repeat N] [--dry]

Each line of CASES.jsonl is one case:
    {"id": "...", "repo": "/path/to/repo", "base": "<sha>", "head": "<sha>"}   the change is base..head
    {"id": "...", "repo": "...", "base": "<sha>", "patch": "/path/to.patch"}    or a patch applied onto base
  optional: "title", "goal", "dev_summary" (what the Developer says), "lang", and anything else (copied to results).

--dry builds every task (written next to RESULTS as <id>.prompt.txt) without calling Claude: for checking the tasks
and estimating their size before an experiment spends usage.

Differences from a crew (state them in a study): the gate session here has only Read, Grep and Glob (a crew's gate
role runs with the crew's permission policy and may use other tools); it is always a fresh session.
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

from . import crew, server


def git(cwd, *args, timeout=120):
    r = subprocess.run(['git', *args], cwd=cwd, capture_output=True, text=True, timeout=timeout)
    return r.returncode, r.stdout, r.stderr


def prepare(case, root, note=True):
    """A worktree at the case's change, staged as a crew stages it before a gate: (worktree, tree, diff)."""
    wt = os.path.join(root, 'wt')
    if git(case['repo'], 'worktree', 'add', '-q', '--detach', wt, case.get('head') or case['base'], timeout=1800)[0]:
        raise server.KovanError('could not make a worktree at %s' % (case.get('head') or case['base']))
    if case.get('head'):
        git(wt, 'reset', '-q', '--mixed', case['base'])
    elif case.get('patch'):
        code, _, err = git(wt, 'apply', '--whitespace=nowarn', os.path.abspath(case['patch']))
        if code:
            raise server.KovanError('the patch does not apply: %s' % err.strip()[:300])
    crew.stage(wt)
    tree = git(wt, 'write-tree')[1].strip()
    diff, cut_note = crew.cut_diff(wt, git(wt, 'diff', '--cached')[1])
    return wt, tree, diff, cut_note if note else ''


def scan(command, wt, timeout=1800, cache=None, tree=None):
    """The scan command in the worktree, as a crew runs it; with a cache directory, once per (command, tree)."""
    path = None
    if cache and tree:
        path = os.path.join(cache, hashlib.sha256(('%s\0%s' % (command, tree)).encode()).hexdigest() + '.json')
        try:
            with open(path, encoding='utf-8') as f:
                return dict(json.load(f), cached=True)
        except (OSError, ValueError):
            pass
    started = time.time()
    try:
        r = subprocess.run(command, shell=True, cwd=wt, capture_output=True, text=True, timeout=timeout,  # noqa: S602
                           env=crew.check_env())
        code, output = r.returncode, (r.stdout or '') + (r.stderr or '')
    except subprocess.TimeoutExpired:
        code, output = 124, 'timed out after %ds' % timeout
    except OSError as e:
        code, output = 127, 'could not run: %s' % e
    output, _ = server.mask_secrets(server.head_tail(output.strip() or '(no output)', crew.SCAN_OUTPUT - 2000, 2000))
    result = {'code': code, 'output': output, 'seconds': round(time.time() - started)}
    if path and code != 124:
        os.makedirs(cache, exist_ok=True)
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(result, f)
    return result


def fake_crew(args, case):
    preset = crew.ROLE_PRESETS[args.role]
    lang = case.get('lang') or args.lang
    role = {'key': args.role, 'preset': args.role, 'title': crew.pick(preset['title'], lang), 'job': preset['job'],
            'stage': preset['stage'], 'block_on': list(preset.get('block_on') or [])}
    options = dict(crew.DEFAULT_OPTIONS, lang=lang, scan_command=args.scan or '', scout=False)
    return {'id': 'replay', 'name': 'replay', 'dir': '', 'team': [role], 'options': options, 'template': 'feature'}, role


def task(args, case, diff, scan_result, note=''):
    c, role = fake_crew(args, case)
    m = {'title': case.get('title') or 'Change %s' % case['id'], 'goal': case.get('goal') or '',
         'dev_summary': case.get('dev_summary') or ''}
    text = crew.Crews.gate_task(None, c, m, role, diff or '(empty diff)', scan_result, note)
    text += crew.LANGUAGE_NOTE.get(c['options']['lang'], '') + crew.CONTRACT
    return crew.charter(c, args.role) + '\n\n---\n\n' + text, c, role


def review(args, prompt, wt, c):
    binary = server.find_claude()
    if not binary:
        return {'error': 'could not find the claude executable'}
    cmd = [binary, '-p', '--output-format=json', '--tools=Read,Grep,Glob', '--permission-mode=default',
           '--disallowedTools=' + ','.join(crew.SECRET_RULES), '--settings=' + crew.role_settings(c)]
    if args.model:
        cmd.append('--model=' + args.model)
    if args.effort:
        cmd.append('--effort=' + args.effort)
    started = time.time()
    try:
        r = subprocess.run(cmd, input=prompt, cwd=wt, capture_output=True, text=True, timeout=args.timeout,
                           env=server.session_env())
    except (OSError, subprocess.TimeoutExpired) as e:
        return {'error': 'no answer (%s)' % type(e).__name__, 'ms': int((time.time() - started) * 1000)}
    try:
        data = json.loads(r.stdout or '{}')
    except ValueError:
        return {'error': server.clip((r.stderr or r.stdout or 'no output').strip(), 300)}
    return {'result': str(data.get('result') or ''), 'session': data.get('session_id'), 'usage': data.get('usage'),
            'model_usage': data.get('modelUsage'), 'ms': data.get('duration_ms'), 'turns': data.get('num_turns'),
            'error': server.clip(str(data.get('result') or 'error'), 300) if data.get('is_error') else None}


def run_case(args, case, out_dir):
    root = tempfile.mkdtemp(prefix='kovan-replay-')
    try:
        wt, tree, diff, note = prepare(case, root, not args.no_cut_note)
        scanned = scan(args.scan, wt, args.scan_timeout, args.scan_cache, tree) if args.scan else None
        prompt, c, role = task(args, case, diff, scanned, note)
        record = {k: v for k, v in case.items() if k not in ('repo',)}
        record.update(case=case['id'], tree=tree, diff_chars=len(diff), prompt_chars=len(prompt), diff_cut=bool(note),
                      prompt_sha=crew.prompt_sha(prompt), prompts=crew.PROMPT_VERSION,
                      config={'model': args.model, 'effort': args.effort, 'scan': bool(args.scan), 'role': args.role,
                              'lang': c['options']['lang'], 'cut_note': not args.no_cut_note},
                      scan_code=scanned['code'] if scanned else None, scan_seconds=scanned['seconds'] if scanned else None)
        if args.dry:
            with open(os.path.join(out_dir, '%s.prompt.txt' % case['id']), 'w', encoding='utf-8') as f:
                f.write(prompt)
            return [dict(record, dry=True)]
        out = []
        for i in range(args.repeat):
            answer = review(args, prompt, wt, c)
            data = crew.extract_json(answer.get('result') or '') or {}
            findings = crew.clean_findings(data.get('findings') or data.get('issues'))
            verdict = str(data.get('verdict') or '').lower() or None
            blocked = bool([f for f in findings if f['severity'] in role['block_on']]) or (
                verdict not in (None, 'approve') and not findings)
            out.append(dict(record, repeat=i, verdict=verdict, blocked=blocked if verdict else None, findings=findings,
                            summary=data.get('summary'), usage=answer.get('usage'), model_usage=answer.get('model_usage'),
                            ms=answer.get('ms'), turns=answer.get('turns'), session=answer.get('session'),
                            error=answer.get('error') or (None if data else 'no JSON in the answer'),
                            answer=server.clip(answer.get('result') or '', 20000)))
        return out
    finally:
        git(case['repo'], 'worktree', 'remove', '--force', os.path.join(root, 'wt'))
        git(case['repo'], 'worktree', 'prune')
        shutil.rmtree(root, ignore_errors=True)


def main(argv=None):
    p = argparse.ArgumentParser(prog='python3 -m kovan.replay', description=__doc__.split('\n\n')[0])
    p.add_argument('cases')
    p.add_argument('--out', required=True)
    p.add_argument('--model')
    p.add_argument('--effort')
    p.add_argument('--scan', help='the scan command, run in the worktree as a crew runs it')
    p.add_argument('--scan-timeout', type=int, default=1800)
    p.add_argument('--scan-cache', help='a directory that keeps each (command, tree) scan, so other runs reuse it')
    p.add_argument('--lang', default='en', choices=('en', 'tr'))
    p.add_argument('--role', default='security', choices=sorted(crew.ROLE_PRESETS))
    p.add_argument('--repeat', type=int, default=1)
    p.add_argument('--timeout', type=int, default=1800)
    p.add_argument('--dry', action='store_true')
    p.add_argument('--no-cut-note', action='store_true',
                   help='a cut diff without the list of files it leaves out (kovan before 0.10.1), for comparison')
    args = p.parse_args(argv)
    if crew.ROLE_PRESETS[args.role].get('stage') != 'gate':
        p.error('%s is not a gate role' % args.role)
    out_dir = os.path.dirname(os.path.abspath(args.out))
    os.makedirs(out_dir, exist_ok=True)
    with open(args.cases, encoding='utf-8') as f:
        cases = [json.loads(line) for line in f if line.strip()]
    done = 0
    with open(args.out, 'a', encoding='utf-8') as out:
        for case in cases:
            try:
                rows = run_case(args, case, out_dir)
            except (server.KovanError, OSError, subprocess.SubprocessError) as e:
                rows = [{'case': case.get('id'), 'error': str(e)}]
            for row in rows:
                out.write(json.dumps(row, ensure_ascii=False) + '\n')
                out.flush()
            done += 1
            print('%d/%d %s %s' % (done, len(cases), case.get('id'),
                                   ' '.join(str(r.get('verdict') or r.get('error') or ('dry' if r.get('dry') else '?'))
                                            for r in rows)), file=sys.stderr)
    return 0


if __name__ == '__main__':
    sys.exit(main())
