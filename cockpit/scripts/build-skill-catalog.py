#!/usr/bin/env python3
"""Build kovan/skill_catalog.json: the skill market's index of published skill collections.

For each source repository below it fetches the default branch (shallow, text files only), finds every SKILL.md, reads
its name and description, works out the licence, scans the folder (kovan/skillscan.py) and guesses which department
the skill serves. The catalogue keeps only that index and the commit it was read at; a skill is installed from its
source, at that commit, when you choose it (kovan --skill-add <id>, or the market in the app).

Left out: skills without a licence that lets you use them, invalid names, folders the scan marks high, collections
that only link to other repositories, and copies of a skill another source already publishes.

    python3 scripts/build-skill-catalog.py                 # needs git and gh (logged in, for star counts)
    python3 scripts/build-skill-catalog.py --reclassify    # departments again, nothing fetched
    KOVAN_CATALOG_WORK=/tmp/kc python3 scripts/build-skill-catalog.py   # keep the clones, rescan without fetching
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from kovan import skills, skillscan  # noqa: E402

OUT = os.path.join(os.path.dirname(HERE), 'kovan', 'skill_catalog.json')

# (repository, collection title). The order is the tie-break when two sources publish the same skill name. OFFICIAL:
# the company behind the technology (or a security firm for its own audits) publishes it; the market ranks those first.
SOURCES = [
    ('anthropics/skills', 'Anthropic'),
    ('obra/superpowers', 'Superpowers'),
    ('addyosmani/agent-skills', 'Addy Osmani'),
    ('garrytan/gstack', 'gstack'),
    ('cloudflare/security-audit-skill', 'Cloudflare security audit'),
    ('trailofbits/skills', 'Trail of Bits'),
    ('getsentry/skills', 'Sentry'),
    ('openai/skills', 'OpenAI'),
    ('vercel-labs/agent-skills', 'Vercel'),
    ('google/skills', 'Google'),
    ('microsoft/skills', 'Microsoft'),
    ('cloudflare/skills', 'Cloudflare'),
    ('hashicorp/agent-skills', 'HashiCorp'),
    ('supabase/agent-skills', 'Supabase'),
    ('stripe/ai', 'Stripe'),
    ('mongodb/agent-skills', 'MongoDB'),
    ('redis/agent-skills', 'Redis'),
    ('datadog-labs/agent-skills', 'Datadog'),
    ('huggingface/skills', 'Hugging Face'),
    ('expo/skills', 'Expo'),
    ('Leonxlnx/taste-skill', 'Taste'),
    ('pbakaus/impeccable', 'Impeccable'),
    ('emilkowalski/skills', 'Emil Kowalski'),
    ('cathrynlavery/diagram-design', 'Diagram design'),
    ('tt-a1i/archify', 'Archify'),
    ('blader/humanizer', 'Humanizer'),
    ('OthmanAdi/planning-with-files', 'Planning with files'),
    ('phuryn/pm-skills', 'PM skills'),
    ('wshobson/agents', 'wshobson agents'),
    ('github/awesome-copilot', 'GitHub Copilot community'),
    ('Jeffallan/claude-skills', 'Full-stack skills'),
    ('alirezarezvani/claude-skills', 'Claude skills (Rezvani)'),
]

# department -> words in a skill's name or description that point to it. A word in the name counts three times; the
# highest score wins, the order breaks ties. Words that mean something else outside software (audit, review, plan)
# count only in context.
DEPARTMENTS = [
    ('security', r'secur|vulnerab|exploit|threat.model|owasp|\bcve|pentest|penetration test|sast\b|dast\b|fuzz|'
                 r'malware|attack|injection|\bxss\b|csrf|supply.chain|semgrep|codeql|smart contract|cryptograph|'
                 r'(security|code|smart.contract) (audit|review)|secrets? (scan|leak|detect)|zero.trust|'
                 r'least.privilege|\bctf\b|reverse.engineer|forensic|incident response'),
    ('tester', r'\btests?\b|testing|\btdd\b|\bqa\b|playwright|cypress|\be2e\b|end.to.end|test coverage|'
               r'mutation test|regression|\bjest\b|pytest|vitest|junit|flaky|test cases?'),
    ('reviewer', r'code review|review(ing|s)? (the |a |your )?(code|diff|pr|pull request|change|branch)|pull requests?|'
                 r'\bprs?\b|\bdiffs?\b|refactor|\blint|code smell|maintainab|simplif|code quality|clean code'),
    ('devops', r'docker|kubernetes|\bk8s\b|\bgke\b|\beks\b|\baks\b|helm|terraform|ci/cd|\bci\b|pipelines?|deploy|'
               r'infrastructure|\binfra\b|cloud|\baws\b|\bgcp\b|google cloud|azure|observab|monitor|'
               r'\blogs?\b|logging|tracing|\bapm\b|\bsre\b|ansible|github actions|gitlab|jenkins|serverless|'
               r'\bworkers\b|release|on.call|datadog|grafana|prometheus|cost optimi|capacity'),
    ('frontend', r'front.?end|\bui\b|\bux\b|\bcss\b|tailwind|react|\bvue\b|svelte|angular|next\.?js|web design|'
                 r'typograph|animat|accessib|\ba11y\b|components?|layout|responsive|web ?apps?|browser|figma|'
                 r'design system|visual design|interface design|landing page|motion|expo|react native|mobile app'),
    ('backend', r'back.?end|\bapis?\b|\brest\b|graphql|database|\bsql\b|postgres|mongo|redis|schema|migration|'
                r'\bservers?\b|queue|grpc|microservice|\borm\b|caching|stripe|supabase|event.sourc|\bsdk\b|'
                r'data model|cosmos|key ?vault|storage|kafka'),
    ('docs', r'documentation|\bdocs?\b|readme|technical writ|changelog|diagram|tutorial|humaniz|prose|writing style|'
             r'release notes|\bwiki\b|explain(er)?|onboarding guide|style guide'),
    ('planner', r'\bplan(s|ning)?\b|product (manage|requirement|spec|strategy|discovery|roadmap)|roadmap|'
                r'\bspecs?\b|specification|requirements|brainstorm|\bprd\b|user stor|prioriti|discovery|'
                r'architecture|architect|estimat|scop(e|ing)|sprint|backlog|jira|assumption|experiment|hypothes'),
    ('business', r'marketing|\bseo\b|sales|\bceo\b|\bcfo\b|\bcmo\b|\bcto advisor|founder|startup|investor|fundrais|'
                 r'hiring|recruit|resume|career|linkedin|twitter|social media|newsletter|brand(ing)?\b|pricing|'
                 r'customer|\bcrm\b|finance|financial|accounting|legal|contract|\bhr\b|headcount|partner(ship)?s?\b|'
                 r'board (meeting|deck)|\bokrs?\b|campaign|copywrit|\bads?\b|advertis|growth|churn|e-?commerce|'
                 r'real estate|learning (a )?language|swedish|investment|trading|negotiat|pitch|competitor|market research'),
    ('developer', r'debug|\bcod(e|ing)\b|program|implement|feature|python|typescript|javascript|golang|\brust\b|'
                  r'\bjava\b|kotlin|swift|\bcli\b|scripts?|performance|\bgit\b|library|framework|llm|agent|'
                  r'training|model'),
]
DEPT_RE = [(d, re.compile(p, re.I)) for d, p in DEPARTMENTS]
TEXT_GLOBS = ['*.md', '*.txt', '*.py', '*.sh', '*.bash', '*.js', '*.mjs', '*.cjs', '*.ts', '*.json', '*.yaml', '*.yml',
              '*.toml', '*.rb', '*.ps1', 'LICENSE*', 'LICENCE*', 'COPYING*']
SKIP_DIRS = ('node_modules/', 'test/', 'tests/', '__tests__/', 'fixtures/', 'testdata/', 'bench/', 'benchmarks/')


OFFICIAL = {'anthropics/skills', 'openai/skills', 'vercel-labs/agent-skills', 'google/skills', 'microsoft/skills',
            'cloudflare/skills', 'cloudflare/security-audit-skill', 'hashicorp/agent-skills', 'supabase/agent-skills',
            'stripe/ai', 'mongodb/agent-skills', 'redis/agent-skills', 'datadog-labs/agent-skills', 'huggingface/skills',
            'expo/skills', 'getsentry/skills', 'trailofbits/skills'}


def run(cmd, cwd=None, timeout=600):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout,
                       env=dict(os.environ, GIT_TERMINAL_PROMPT='0'))
    if r.returncode:
        raise RuntimeError('%s: %s' % (' '.join(cmd[:4]), (r.stderr or r.stdout).strip()[:300]))
    return r.stdout


def repo_info(repo):
    out = run(['gh', 'api', 'repos/' + repo, '-q',
               '[.stargazers_count, (.license.spdx_id // ""), .default_branch, .description // ""] | @json'])
    stars, lic, branch, desc = json.loads(out)
    return {'stars': stars, 'license': '' if lic in ('NOASSERTION', 'NONE') else lic, 'branch': branch,
            'description': desc}


def licence_of(text):
    t = text[:4000]
    if re.search(r'proprietary|all rights reserved|source.available|may not (use|copy|distribute)', t, re.I) and \
            not re.search(r'Apache License|Permission is hereby granted', t):
        return 'proprietary'
    for pat, spdx in ((r'Apache License,?\s+Version 2\.0', 'Apache-2.0'), (r'Permission is hereby granted', 'MIT'),
                      (r'Mozilla Public License', 'MPL-2.0'), (r'Attribution-ShareAlike 4\.0', 'CC-BY-SA-4.0'),
                      (r'Attribution 4\.0', 'CC-BY-4.0'), (r'BSD', 'BSD'), (r'ISC License', 'ISC')):
        if re.search(pat, t):
            return spdx
    return ''


def department(name, description):
    words = name.replace('-', ' ')
    best, score = None, 0
    for d, pattern in DEPT_RE:
        n = len(pattern.findall(description)) + 3 * len(pattern.findall(words))
        if n > score:
            best, score = d, n
    return best or 'general'


def fetch(repo, branch, work):
    """Shallow clone of the default branch with only text files checked out; returns (path, commit, tree listing)."""
    path = os.path.join(work, repo.replace('/', '__'))
    if os.path.isdir(os.path.join(path, '.git')):         # KOVAN_CATALOG_WORK: a clone from an earlier run
        names = run(['git', 'ls-tree', '-r', '--name-only', 'HEAD'], cwd=path).splitlines()
        sha = run(['git', 'rev-parse', 'HEAD'], cwd=path).strip()
        return path, sha, [(n, os.path.getsize(os.path.join(path, n)) if os.path.isfile(os.path.join(path, n)) else 0)
                           for n in names]
    run(['git', 'clone', '--quiet', '--depth', '1', '--filter=blob:none', '--no-checkout', '--branch', branch,
         'https://github.com/%s.git' % repo, path])
    sha = run(['git', 'rev-parse', 'HEAD'], cwd=path).strip()
    # no -l: in a partial clone the size of each blob would be fetched one request at a time
    listing = run(['git', 'ls-tree', '-r', 'HEAD'], cwd=path)
    names = []
    for line in listing.splitlines():
        meta, _, name = line.partition('\t')
        parts = meta.split()
        if len(parts) >= 3 and parts[1] == 'blob':
            names.append(name)
    run(['git', 'sparse-checkout', 'set', '--no-cone'] + TEXT_GLOBS, cwd=path)
    run(['git', 'checkout', '--quiet'], cwd=path, timeout=1200)
    files = []
    for name in names:          # text files are on disk now; the rest (images, binaries) count as size 0
        full = os.path.join(path, name)
        files.append((name, os.path.getsize(full) if os.path.isfile(full) else 0))
    return path, sha, files


def reclassify():
    """Departments again from the catalogue's names and descriptions, without fetching anything."""
    with open(OUT, encoding='utf-8') as f:
        catalog = json.load(f)
    for e in catalog['skills']:
        e['department'] = department(e['name'], e['description'])
    catalog['sources'] = [x for x in catalog['sources'] if x.get('skills')]
    for x in catalog['sources']:
        x['official'] = x['repo'] in OFFICIAL
    catalog['skills'].sort(key=lambda e: (e['department'], e['name']))
    write(catalog)


def write(catalog):
    with open(OUT, 'w', encoding='utf-8') as f:
        json.dump(catalog, f, ensure_ascii=False, indent=0, sort_keys=True)
        f.write('\n')
    by = {}
    for e in catalog['skills']:
        by[e['department']] = by.get(e['department'], 0) + 1
    print('%d skills from %d sources -> %s' % (len(catalog['skills']), len(catalog['sources']), os.path.relpath(OUT)))
    print('by department:', ', '.join('%s %d' % kv for kv in sorted(by.items(), key=lambda kv: -kv[1])))


def main():
    if sys.argv[1:] == ['--reclassify']:
        return reclassify()
    keep = os.environ.get('KOVAN_CATALOG_WORK')      # keep the clones there, to rescan without fetching again
    work = keep or tempfile.mkdtemp(prefix='kovan-catalog-')
    os.makedirs(work, exist_ok=True)
    sources, entries, taken, dropped = [], [], {}, {}
    for repo, title in SOURCES:
        try:
            info = repo_info(repo)
            path, sha, files = fetch(repo, info['branch'], work)
        except Exception as e:                          # a moved or private repository: leave it out, say so
            print('skip %s: %s' % (repo, e), file=sys.stderr)
            continue
        skill_dirs = sorted({os.path.dirname(f) for f, _ in files if os.path.basename(f) == 'SKILL.md'
                             and not any(s in f + '/' for s in SKIP_DIRS)})
        count = 0
        for d in skill_dirs:
            folder = os.path.join(path, d)
            try:
                with open(os.path.join(folder, 'SKILL.md'), encoding='utf-8', errors='replace') as f:
                    meta = skills.front_matter(f.read(40000))
            except OSError:
                continue
            name = (meta.get('name') or os.path.basename(d) or '').strip().lower().replace(' ', '-').replace('_', '-')
            desc = re.sub(r'\s+', ' ', meta.get('description') or '').strip()
            why = None
            if not skills.NAME_RE.match(name) or name in ('template', 'skill-template', 'example-skill'):
                why = 'name'
            elif len(desc) < 20:
                why = 'description'
            lic = ''
            for cand in ('LICENSE.txt', 'LICENSE.md', 'LICENSE', 'LICENCE', 'COPYING'):
                p = os.path.join(folder, cand)
                if os.path.isfile(p):
                    with open(p, encoding='utf-8', errors='replace') as f:
                        lic = licence_of(f.read()) or 'see LICENSE'
                    break
            lic = lic if lic and lic != 'see LICENSE' else (info['license'] or lic)
            if not why and (not lic or lic in ('proprietary', 'see LICENSE')):
                why = 'licence'
            findings = skillscan.scan(folder) if not why else []
            in_tree = [(f, s) for f, s in files if f.startswith(d + '/')]
            bins = [f for f, _ in in_tree if not os.path.exists(os.path.join(path, f))]
            if bins:
                findings.append({'level': 'info', 'file': ', '.join(os.path.relpath(b, d) for b in bins[:4]),
                                 'line': None, 'note': '%d binary or non-text file(s), not scanned' % len(bins)})
            level = skillscan.verdict(findings)
            if not why and level == 'high':
                why = 'scan'
            if not why and name in taken:
                why = 'duplicate'
            if why:
                dropped[why] = dropped.get(why, 0) + 1
                if why in ('scan', 'licence'):          # worth a look by whoever rebuilds the catalogue
                    print('  left out (%s): %s/%s %s' % (why, repo, d, '; '.join(
                        '%s:%s %s' % (f['file'], f['line'], f['note']) for f in findings if f['level'] == 'high')[:300]
                        if why == 'scan' else lic or 'no licence'), file=sys.stderr, flush=True)
                continue
            taken[name] = repo
            files_n = len(in_tree)
            size = sum(s for _, s in in_tree)
            entries.append({
                'id': '%s/%s' % (repo, name), 'name': name, 'description': desc[:400], 'repo': repo, 'path': d,
                'license': lic, 'department': department(name, desc), 'files': files_n, 'kb': max(1, size // 1024),
                'scripts': sum(1 for f, _ in in_tree if os.path.splitext(f)[1].lower() in skillscan.SCRIPT_EXT),
                'scan': level, 'notes': [f['note'] for f in findings if f['level'] == 'medium'][:3]})
            count += 1
        print('%-34s %7d★ %-12s %4d skills' % (repo, info['stars'], info['license'] or '-', count), flush=True)
        if count:
            sources.append({'repo': repo, 'title': title, 'stars': info['stars'], 'license': info['license'],
                            'official': repo in OFFICIAL, 'commit': sha, 'description': info['description'][:200],
                            'skills': count})
    entries.sort(key=lambda e: (e['department'], e['name']))
    write({'version': 1, 'built': time.strftime('%Y-%m-%d'), 'sources': sources, 'skills': entries})
    print('left out:', ', '.join('%s %d' % kv for kv in sorted(dropped.items())))
    if not keep:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == '__main__':
    main()
