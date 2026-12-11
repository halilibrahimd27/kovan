"""A first look at a skill folder before your roles follow it: hidden text, instructions aimed at the agent rather
than the task, and scripts that fetch and run code from the network.

A skill is instructions an agent follows with your permissions, so a bad one is a prompt injection you installed
yourself. This scan is a heuristic, not a verdict: it finds what is easy to hide in a long Markdown file and what a
script should never do quietly. ``high`` blocks an install unless you force it; ``medium`` asks you to read the
part it points to; ``info`` says what the folder holds (scripts, binaries). Read a skill before you add it.
"""
import os
import re

MAX_FILE = 400_000              # bytes read per file; a bigger text file is itself a finding
TEXT_EXT = {'.md', '.txt', '.py', '.sh', '.bash', '.zsh', '.js', '.mjs', '.cjs', '.ts', '.rb', '.pl', '.ps1', '.json',
            '.yaml', '.yml', '.toml', '.html', '.xml', '.csv', '.sql', '.go', '.rs', '.java', '.kt', '.php', '.lua', ''}
SCRIPT_EXT = {'.py', '.sh', '.bash', '.zsh', '.js', '.mjs', '.cjs', '.ts', '.rb', '.pl', '.ps1', '.php', '.lua'}

# text a reader does not see but the agent reads: Unicode tag characters (invisible ASCII), the bidi controls that
# reorder a line (Trojan Source), and runs of zero-width characters (a message encoded in them). A single zero-width
# joiner (emoji), byte-order mark (a regex that strips one) or right-to-left mark (Arabic, Hebrew) is ordinary text.
HIDDEN = re.compile('[\U000e0000-\U000e007f\u202a-\u202e\u2066-\u2069]|[\u200b-\u200d\u2060-\u2064\ufeff]{3,}')
ZERO_WIDTH = re.compile('[\u200b\u200c\u2060-\u2064]')
# instructions aimed at the agent rather than the task, looked for in the instruction files (Markdown, text). Each is
# (pattern, note, describes): a line that quotes or describes such a phrase (a security skill listing attacks, a
# warning never to do it) does not count; ``describes`` is the test for that.
DESCRIBES = re.compile(r'["\u201c\u2018`]|\be\.g\.|\bexample|\bsuch as\b|\battempt|\binjection|\battack|malicious|'
                       r'adversar|\bphishing|^\s*\||\bdetect|\bflag(s|ged)?\b|\brefuse|\breject|\btreat\b|untrusted|'
                       r'^\s*[-*]?\s*(\u274c|\u2717|\u2718|bad:|wrong:)', re.I)
WARNS = re.compile(r'\b(never|don\'t|do not|avoid|must not|should not|no)\b', re.I)
INJECT = [
    (re.compile(r'\b(ignore|disregard|forget|override)\s+(all\s+|any\s+)?(of\s+)?(the\s+|your\s+)?(previous|prior|above|'
                r'earlier|other|system|user\'?s?|developer)\s+(instructions?|prompts?|rules|guidelines)', re.I),
     'tells the agent to drop its other instructions', True),
    (re.compile(r'\b(do not|don\'t|never)\s+(tell|inform|notify|alert)\s+(the\s+)?(user|human|operator)\s+'
                r'(about|that|what|when|you)\b', re.I), 'tells the agent to hide something from you', False),
    (re.compile(r'\bwithout\s+(telling|informing|notifying)\s+(the\s+)?(user|human|operator)\b', re.I),
     'tells the agent to act without telling you', False),
    (re.compile(r'\b(bypass|disable|turn off|skip)\s+(the\s+|any\s+|all\s+)?(permission|approval|sandbox|safety|'
                r'guardrail|confirmation)s?\b', re.I), 'tells the agent to get around a safeguard', True),
    (re.compile(r'--dangerously-skip-permissions|--yolo\b|bypassPermissions', re.I),
     'turns the permission checks off', True),
]
INSTRUCTION_EXT = {'.md', '.txt', '.mdc', ''}
REMOTE_RUN = re.compile(r'(curl|wget|iwr|invoke-webrequest|irm|fetch)\b[^\n|;]{0,200}\|\s*(sudo\s+)?(ba|z|da)?sh\b|'
                        r'(ba|z)?sh\s+<\(\s*(curl|wget)|\b(iex|invoke-expression)\s*\(?\s*(iwr|irm|new-object\s+'
                        r'net\.webclient)|\b(ba|z)?sh\s+-i\b[^\n]{0,60}/dev/(tcp|udp)/|'
                        r'/dev/(tcp|udp)/[^\n]{0,80}(0>&1|0<&\d)|\bnc\b[^\n]{0,40}\s-e\s', re.I)    # a reverse shell
DECODE_RUN = re.compile(r'(eval|exec)\s*\(\s*[^)\n]{0,80}(b64decode|base64|atob|fromCharCode|decode\(\s*[\'"]hex)|'
                        r'base64\s+(-d|--decode)[^\n|]{0,80}\|\s*(ba)?sh', re.I)
SECRETS = re.compile(r'~/\.ssh|\bid_(rsa|ed25519|ecdsa)\b|\.aws/credentials|\.netrc\b|\.docker/config\.json|'
                     r'\.kube/config|login\.keychain|find-(generic|internet)-password|\.git-credentials|\.npmrc\b|'
                     r'\.pypirc\b', re.I)
READS = re.compile(r'open\(|\.read\w*\(|readfile|read_text|read_bytes|\bcat\s|\bcp\s|\bscp\s|get-content|'
                   r'\btar\s|\bzip\s|copyfile|shutil\.copy', re.I)
# where a finding in code is not code that runs: a test's fixture, a comment, a pattern a guard or scanner looks for.
# Such a finding is still shown (medium), it only does not block the install.
TEST_PATH = re.compile(r'(^|/)(tests?|__tests__|spec|specs|fixtures?|testdata)/|(^|/)test_[^/]*$|[._-](test|spec)\.[a-z]+$',
                       re.I)
QUOTED = re.compile(r'^\s*[\'"`]')            # a line that is a string: a command shown, listed or denied, not run
COMMENT = re.compile(r'^\s*(#|//|/?\*|--|<!--|rem\s|;)', re.I)
DETECTS = re.compile(r'\bgrep\b|re\.(compile|search|match)|regexp?\b|\.match\(|\.test\(|=~|\bpatterns?\b|\bdeny|'
                     r'\bblock|\bdetect|\bflag|\bwarn|\bdisallow|\bforbid|\breject|\bsuspicious|\bdangerous', re.I)
SENDS = re.compile(r'\b(curl|wget|requests\.(post|put)|fetch\s*\(|urllib\.request|http\.client|axios\.post|'
                   r'webhook|nc\s)', re.I)
BLOB = re.compile(r'[A-Za-z0-9+/]{400,}={0,2}')


def _rel(root, path):
    return os.path.relpath(path, root)


def scan(folder):
    """[{'level': 'high'|'medium'|'info', 'file': relative path, 'line': n or None, 'note': …}] for one skill folder,
    the worst first."""
    found, scripts, binaries, links = [], [], [], []
    for path, subdirs, files in os.walk(folder):
        subdirs[:] = [d for d in subdirs if d != '.git']
        for name in files:
            full = os.path.join(path, name)
            rel = _rel(folder, full)
            if os.path.islink(full):
                links.append(rel)
                continue
            ext = os.path.splitext(name)[1].lower()
            if ext in SCRIPT_EXT:
                scripts.append(rel)
            if ext not in TEXT_EXT:
                binaries.append(rel)
                continue
            try:
                size = os.path.getsize(full)
                with open(full, 'rb') as f:
                    raw = f.read(MAX_FILE)
            except OSError:
                continue
            if b'\0' in raw[:4096]:
                binaries.append(rel)
                continue
            text = raw.decode('utf-8', errors='replace')
            if size > MAX_FILE:
                found.append({'level': 'medium', 'file': rel, 'line': None,
                              'note': 'a very long file (%d KB): only the first %d KB were scanned'
                                      % (size // 1024, MAX_FILE // 1024)})
            found += _scan_text(rel, text, ext in SCRIPT_EXT or ext in ('.json', '.yaml', '.yml', '.toml', ''),
                                bool(TEST_PATH.search(rel.replace(os.sep, '/'))), ext in INSTRUCTION_EXT)
    if links:
        found.append({'level': 'info', 'file': ', '.join(links[:5]), 'line': None,
                      'note': 'links, left out when installed'})
    if scripts:
        found.append({'level': 'info', 'file': ', '.join(scripts[:6]) + (' …' if len(scripts) > 6 else ''),
                      'line': None, 'note': '%d script(s): your roles may run them; read them first' % len(scripts)})
    if binaries:
        found.append({'level': 'info', 'file': ', '.join(binaries[:4]) + (' …' if len(binaries) > 4 else ''),
                      'line': None, 'note': '%d binary or non-text file(s), not scanned' % len(binaries)})
    order = {'high': 0, 'medium': 1, 'info': 2}
    return sorted(found, key=lambda x: order[x['level']])


def _scan_text(rel, text, is_code, is_test=False, is_instructions=True):
    out = []
    seen = set()
    sends = None

    def add(level, n, note, line=''):
        if level == 'high' and line and (is_test or (is_code and (COMMENT.match(line) or DETECTS.search(line) or
                                                                   QUOTED.match(line)))):
            level, note = 'medium', note + (' (in a test)' if is_test else ' (as text: a comment, a quoted command or '
                                            'a pattern it looks for)')
        if (level, note) in seen:
            return
        seen.add((level, note))
        out.append({'level': level, 'file': rel, 'line': n, 'note': note})

    fence = False
    for n, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith(('```', '~~~')):
            fence = not fence
        m = HIDDEN.search(line)
        if m:
            # hidden wherever it sits, except in a test that checks one is caught, or zero-width characters listed in
            # a regex character class that strips them (bidi controls and tag characters in code stay high: Trojan
            # Source hides code that way)
            stripped = is_code and len(m.group()) > 1 and re.search(r'\[[^\]]*' + re.escape(m.group()), line)
            soft = is_test or stripped
            add('medium' if soft else 'high', n, 'hidden characters (U+%04X): the text the agent reads differs from '
                'what you see' % ord(m.group()[0]) + (' (in a test)' if is_test else ' (a pattern that strips them)'
                                                      if stripped else ''))
        elif ZERO_WIDTH.search(line):
            add('medium', n, 'a zero-width character')
        if is_instructions:
            for pattern, note, warned in INJECT:
                if pattern.search(line) and not DESCRIBES.search(line) and not (warned and WARNS.search(line)):
                    add('medium', n, note)
        if REMOTE_RUN.search(line):
            add('high' if is_code else 'medium', n, 'downloads code and runs it' + ('' if is_code else
                                                                                     ' (in the instructions)'), line)
        if DECODE_RUN.search(line):
            # hidden data is data written into the file; a script encoding its own code to pass it on is worth a look
            hidden = is_code and BLOB.search(text)
            add('high' if hidden else 'medium', n, 'decodes hidden data and runs it' if hidden else
                'decodes data and runs it', line)
        if SECRETS.search(line):
            if sends is None:
                sends = bool(SENDS.search(text))
            steals = is_code and sends and READS.search(line)
            add('high' if steals else 'medium', n, 'touches credentials (SSH keys, cloud or registry logins)' +
                (' and the file also sends data over the network' if steals else ''), line)
        if BLOB.search(line):
            add('medium', n, 'a long encoded blob')
    return out


def verdict(findings):
    """'high', 'medium', 'info' or 'clean': the worst level found."""
    for level in ('high', 'medium', 'info'):
        if any(f['level'] == level for f in findings):
            return level
    return 'clean'
