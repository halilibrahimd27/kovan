"""A PreToolUse hook for crew roles: a Read of a whole large document is refused with the document's outline (its
headings with line numbers), so the role reads only the part it needs instead of carrying a 40 KB file through
every later step of its session. Source files are never refused (they are read to be edited).

Claude Code runs it as ``python3 readguard.py`` with the tool call as JSON on stdin. It fails open: on any error,
or for anything but a whole-file Read of a large document, it prints nothing and the Read goes ahead."""
import json
import os
import re
import sys

LIMIT = 30000           # bytes: larger documents are read in parts
HEADINGS = 80           # outline lines shown at most
DOCUMENTS = ('.md', '.markdown', '.mdx', '.txt', '.rst', '.adoc', '.asciidoc', '.org', '.log', '.csv', '.tsv', '.html',
             '.htm', '.xml', '.json', '.jsonl', '.ndjson')
HEADING = re.compile(r'^(#{1,4} \S.*|=+ \S.*|\*{1,3} \S.*)$')


def outline(path):
    heads, lines = [], 0
    with open(path, encoding='utf-8', errors='replace') as f:
        for lines, line in enumerate(f, 1):
            line = line.rstrip('\n')
            if HEADING.match(line) and len(heads) < HEADINGS:
                heads.append('%d: %s' % (lines, line[:120]))
    return heads, lines


def decide(event):
    """The hook's answer for one PreToolUse event, or None to let it through."""
    if event.get('tool_name') != 'Read':
        return None
    args = event.get('tool_input') or {}
    path = str(args.get('file_path') or '')
    if args.get('offset') or args.get('limit') or not path.lower().endswith(DOCUMENTS):
        return None
    if not os.path.isfile(path) or os.path.getsize(path) <= LIMIT:
        return None
    heads, lines = outline(path)
    reason = ('%s is a large document (%d lines, %d KB); reading all of it would stay in your context for every later '
              'step. Read only the part you need: Grep for the term you are after, then Read with offset and limit.'
              % (os.path.basename(path), lines, os.path.getsize(path) // 1024))
    if heads:
        reason += ' Its outline (line: heading):\n' + '\n'.join(heads)
    return {'hookSpecificOutput': {'hookEventName': 'PreToolUse', 'permissionDecision': 'deny',
                                   'permissionDecisionReason': reason}}


def main():
    try:
        answer = decide(json.load(sys.stdin))
    except Exception:   # noqa: BLE001 - a broken guard must never stop the role
        return
    if answer:
        sys.stdout.write(json.dumps(answer))


if __name__ == '__main__':
    main()
