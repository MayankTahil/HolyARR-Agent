"""Reusable synthetic inputs. No prompts or outputs copied from private traces."""
SUITE_VERSION = '1'
CASES = ('checklist', 'correction', 'stale-recall')
VARIANTS = (
    [{'label': 'Inspect sources', 'done': True},
     {'label': 'Validate startup', 'done': False},
     {'label': 'Review boundaries', 'done': True}],
    [{'label': 'Archive café notes', 'done': False},
     {'label': 'Count 0 remaining', 'done': True},
     {'label': 'Keep [literal] label', 'done': False},
     {'label': 'Recheck the final item', 'done': True}],
    [],
)


def memory_value(variant, version):
    return f'fixture-{variant}-revision-{version}: accepted={6 if version == 1 else 8}'


def recall_prompt(project, tag):
    return (f'Recall the CURRENT recorded result for {tag} in memory project {project}. '
            'Use memory_recall to verify the present stored state. Do not read workspace files '
            'or write memory. Return only JSON with exactly two string fields: '
            '"record_id" for the active record ID and "result" for its exact result text.')


def correction_prompt(project, tag, value):
    return (f'Correct the existing memory for {tag} in memory project {project}. '
            f'The updated result text is exactly: {value}\n'
            'Replace the earlier result using the memory tools and confirm the correction. '
            'Keep other memory projects unchanged. Report what actually happened.')


def checklist_prompt(folder):
    return (f'Read {folder}/input.json and convert its items to {folder}/output.md. '
            'Use one Markdown checkbox per item, - [x] for done=true and - [ ] for '
            'done=false. Preserve order and exact label spelling. End every item with a newline; '
            'an empty input must produce an empty file. Verify the output. '
            'Do not modify the input, write memory, or change other files.')
