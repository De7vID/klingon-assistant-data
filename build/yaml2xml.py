#!/usr/bin/env python3
"""
yaml2xml.py - Reverse migration: Convert YAML entries back to XML format.

This script reads YAML entry files and generates XML output compatible
with the original mem-*.xml format. It uses the section field to output
entries to the correct files.

Usage:
    python3 yaml2xml.py [--output-dir DIR]

If --output-dir is not specified, outputs to current directory.
"""

import argparse
import html
import re
import sys
import yaml
from pathlib import Path
from typing import Dict, List, Any, Optional
from collections import defaultdict

sys.path.insert(0, str(Path(__file__).resolve().parent))
from index_loader import load_index, slug_to_id, slug_to_file, entry_sort_key, entry_file


# ==============================================================================
# Constants
# ==============================================================================

# Languages in XML column order
LANGUAGES = ['de', 'fa', 'sv', 'ru', 'zh_HK', 'pt', 'fi', 'fr', 'it']

# Klingon letter to file mapping
LETTER_TO_FILE = {
    'b': 'mem-01-b.xml',
    'ch': 'mem-02-ch.xml',
    'D': 'mem-03-D.xml',
    'gh': 'mem-04-gh.xml',
    'H': 'mem-05-H.xml',
    'j': 'mem-06-j.xml',
    'l': 'mem-07-l.xml',
    'm': 'mem-08-m.xml',
    'n': 'mem-09-n.xml',
    'ng': 'mem-10-ng.xml',
    'p': 'mem-11-p.xml',
    'q': 'mem-12-q.xml',
    'Q': 'mem-13-Q.xml',
    'r': 'mem-14-r.xml',
    'S': 'mem-15-S.xml',
    't': 'mem-16-t.xml',
    'tlh': 'mem-17-tlh.xml',
    'v': 'mem-18-v.xml',
    'w': 'mem-19-w.xml',
    'y': 'mem-20-y.xml',
    'a': 'mem-21-a.xml',
    'e': 'mem-22-e.xml',
    'I': 'mem-23-I.xml',
    'o': 'mem-24-o.xml',
    'u': 'mem-25-u.xml',
}

# Suffixes file
SUFFIXES_FILE = 'mem-26-suffixes.xml'

# Section to file mapping
SECTION_TO_FILE = {
    'extra': 'mem-27-extra.xml',
    'examples': 'mem-28-examples.xml',
}


# ==============================================================================
# YAML Loading
# ==============================================================================

def load_yaml_entries(data_dir: Path, id_map: Dict[str, int]) -> List[Dict]:
    """Load all YAML entries from the entries directory."""
    entries = []
    entries_dir = data_dir / 'entries'

    for yaml_file in entries_dir.rglob('*.yaml'):
        if yaml_file.name == '_index.yaml':
            continue
        try:
            with open(yaml_file, 'r', encoding='utf-8') as f:
                content = yaml.safe_load(f)
        except yaml.YAMLError as e:
            print(f"Error loading {yaml_file}: {e}", file=sys.stderr)
            continue

        if not content:
            continue

        if 'entry' in content:
            entries.append(content['entry'])
        elif 'entries' in content:
            entries.extend(content['entries'])

    entries.sort(key=lambda e: entry_sort_key(e, id_map))

    return entries


# ==============================================================================
# XML Generation
# ==============================================================================

def escape_xml(text: str) -> str:
    """Escape special characters for XML."""
    if not text:
        return ''
    # Use html.escape but preserve already-escaped entities
    # Only escape &, <, > (not quotes since we use them in attributes only)
    result = text.replace('&', '&amp;')
    result = result.replace('<', '&lt;')
    result = result.replace('>', '&gt;')
    return result


def get_definition_text(entry: Dict) -> str:
    """Extract definition text from entry (handles both string and structured)."""
    definition = entry.get('definition', '')
    if isinstance(definition, dict):
        return definition.get('text', '')
    return definition


def get_source_text(entry: Dict) -> str:
    """Extract source text from entry (handles both string and structured)."""
    sources = entry.get('sources', entry.get('source', ''))
    if isinstance(sources, dict):
        return sources.get('raw', '')
    return sources


def entry_to_xml(entry: Dict, table_indent: str = '    ') -> str:
    """Convert a single entry to XML table format.

    `table_indent` is the leading whitespace for `<table>`/`</table>`;
    `<column>` lines are indented two more spaces.
    """
    column_indent = table_indent + '  '
    lines = [f'{table_indent}<table name="mem">']

    # Get translations
    translations = entry.get('translations', {})

    # Build columns in the exact order of the original XML
    columns = []

    # Core fields
    columns.append(('_id', ''))  # Empty - renumber.py fills this
    columns.append(('entry_name', entry.get('entry_name', '')))
    columns.append(('part_of_speech', entry.get('part_of_speech', '')))

    # Definition (English + translations)
    columns.append(('definition', get_definition_text(entry)))
    for lang in LANGUAGES:
        trans = translations.get(lang, {})
        columns.append((f'definition_{lang}', trans.get('definition', '')))

    # Simple fields
    columns.append(('synonyms', entry.get('synonyms', '')))
    columns.append(('antonyms', entry.get('antonyms', '')))
    columns.append(('see_also', entry.get('see_also', '')))

    # Notes (English + translations)
    columns.append(('notes', entry.get('notes', '')))
    for lang in LANGUAGES:
        trans = translations.get(lang, {})
        columns.append((f'notes_{lang}', trans.get('notes', '')))

    # Hidden notes
    columns.append(('hidden_notes', entry.get('hidden_notes', '')))

    # Components
    columns.append(('components', entry.get('components', '')))

    # Examples (English + translations)
    columns.append(('examples', entry.get('examples', '')))
    for lang in LANGUAGES:
        trans = translations.get(lang, {})
        columns.append((f'examples_{lang}', trans.get('examples', '')))

    # Search tags (English + translations)
    columns.append(('search_tags', entry.get('search_tags', '')))
    for lang in LANGUAGES:
        trans = translations.get(lang, {})
        columns.append((f'search_tags_{lang}', trans.get('search_tags', '')))

    # Source
    columns.append(('source', get_source_text(entry)))

    # Generate XML lines
    for name, value in columns:
        escaped_value = escape_xml(str(value) if value else '')
        lines.append(f'{column_indent}<column name="{name}">{escaped_value}</column>')

    lines.append(f'{table_indent}</table>')
    return '\n'.join(lines)


def get_klingon_first_letter(entry_name: str) -> str:
    """Get the first Klingon letter of an entry name.

    In Klingon, words beginning with vowels are written with a leading
    apostrophe (glottal stop). For file assignment purposes, the vowel
    determines the file (e.g., 'eb -> e -> mem-22-e.xml).
    """
    if not entry_name:
        return ''

    # Handle special prefixes
    name = entry_name.lstrip('-')  # Remove suffix indicator

    # Check for multi-character letters first
    if name.startswith('tlh'):
        return 'tlh'
    elif name.startswith('ch'):
        return 'ch'
    elif name.startswith('gh'):
        return 'gh'
    elif name.startswith('ng'):
        return 'ng'
    elif name.startswith("'"):
        # Entries starting with apostrophe: use the vowel that follows
        # e.g., 'eb -> e, 'Iw -> I, 'oH -> o
        if len(name) > 1 and name[1] in 'aeIou':
            return name[1]
        return 'a'  # Fallback for bare apostrophe
    elif name and name[0] in LETTER_TO_FILE:
        return name[0]

    # Default to first character
    return name[0] if name else ''


def is_suffix(entry: Dict) -> bool:
    """Check if entry is a suffix."""
    pos = entry.get('pos', entry.get('part_of_speech', ''))
    if ':suff' in pos or pos.endswith(':suff'):
        return True
    # Also check entry_name
    entry_name = entry.get('entry_name', '')
    return entry_name.startswith('-')


def get_file_for_entry(entry: Dict, file_map: Dict[str, str]) -> str:
    """Determine which XML file an entry belongs to.

    Uses the index override if available for exact round-trip fidelity.
    Otherwise, infers the file based on section, suffix status, and first letter.
    """
    original_file = entry_file(entry, file_map)
    if original_file:
        return original_file

    section = entry.get('section', 'main')

    # Extra and examples sections have dedicated files
    if section in SECTION_TO_FILE:
        return SECTION_TO_FILE[section]

    # Suffixes go to mem-26-suffixes.xml
    if is_suffix(entry):
        return SUFFIXES_FILE

    # Main entries go to letter-based files
    entry_name = entry.get('entry_name', '')
    first_letter = get_klingon_first_letter(entry_name)

    return LETTER_TO_FILE.get(first_letter, 'mem-21-a.xml')


def group_entries_by_file(entries: List[Dict], file_map: Dict[str, str]) -> Dict[str, List[Dict]]:
    """Group entries by their target XML file."""
    groups = defaultdict(list)

    for entry in entries:
        filename = get_file_for_entry(entry, file_map)
        groups[filename].append(entry)

    return dict(groups)


_TABLE_RE = re.compile(
    r'^(?P<indent>[ \t]*)<table name="mem">.*?</table>',
    re.DOTALL | re.MULTILINE,
)
_ENTRY_NAME_RE = re.compile(r'<column name="entry_name">([^<]*)</column>')
_POS_RE = re.compile(r'<column name="part_of_speech">([^<]*)</column>')


def _indent_key(entry_name: str, part_of_speech: str) -> str:
    """Compose the lookup key used by the indent map (disambiguates homonyms)."""
    return f'{entry_name}\x00{part_of_speech}'


def load_indent_map(path: Path) -> Dict[str, str]:
    """Return a `(entry_name, part_of_speech)` -> `<table>`-indent map read from `path`.

    Used to preserve the original per-entry indentation of an existing XML file
    when regenerating it, so the emitter does not flatten hand-authored
    indentation on every run. Historically these files mix 4-space and 8-space
    indented `<table>` blocks; keying by name plus part of speech disambiguates
    homonyms. Returns an empty map if the file does not exist.
    """
    try:
        content = path.read_text(encoding='utf-8')
    except FileNotFoundError:
        return {}
    indent_map: Dict[str, str] = {}
    for m in _TABLE_RE.finditer(content):
        name_match = _ENTRY_NAME_RE.search(m.group(0))
        pos_match = _POS_RE.search(m.group(0))
        if name_match:
            key = _indent_key(name_match.group(1), pos_match.group(1) if pos_match else '')
            indent_map.setdefault(key, m.group('indent'))
    return indent_map


def write_xml_file(
    entries: List[Dict],
    output_path: Path,
    id_map: Dict[str, int],
    indent_map: Optional[Dict[str, str]] = None,
    default_indent: str = '    ',
):
    """Write entries to an XML file, preserving per-entry indent when known."""
    entries_sorted = sorted(entries, key=lambda e: entry_sort_key(e, id_map))

    with open(output_path, 'w', encoding='utf-8') as f:
        for entry in entries_sorted:
            indent = default_indent
            if indent_map is not None:
                key = _indent_key(
                    entry.get('entry_name', ''),
                    entry.get('part_of_speech', ''),
                )
                indent = indent_map.get(key, default_indent)
            f.write(entry_to_xml(entry, table_indent=indent))
            f.write('\n')


# ==============================================================================
# Main
# ==============================================================================

def main():
    parser = argparse.ArgumentParser(
        description='Convert YAML entries back to XML format'
    )
    parser.add_argument(
        '--output-dir',
        type=Path,
        default=Path('.'),
        help='Output directory for XML files (default: current directory)'
    )
    args = parser.parse_args()

    # Get data directory (parent of build/)
    script_dir = Path(__file__).parent
    data_dir = script_dir.parent

    print(f"Loading entries from {data_dir}/entries/...", file=sys.stderr)

    index = load_index(data_dir)
    id_map = slug_to_id(index)
    file_map = slug_to_file(index)

    # Load all entries
    entries = load_yaml_entries(data_dir, id_map)
    print(f"Loaded {len(entries)} entries", file=sys.stderr)

    # Group by target file
    groups = group_entries_by_file(entries, file_map)
    print(f"Grouped into {len(groups)} files", file=sys.stderr)

    # Create output directory
    args.output_dir.mkdir(parents=True, exist_ok=True)

    # Write each file
    for filename, file_entries in sorted(groups.items()):
        output_path = args.output_dir / filename
        indent_map = load_indent_map(output_path)
        write_xml_file(file_entries, output_path, id_map, indent_map=indent_map)
        print(f"Wrote {len(file_entries)} entries to {filename}", file=sys.stderr)

    print(f"Done! Generated {len(groups)} XML files", file=sys.stderr)


if __name__ == '__main__':
    main()
