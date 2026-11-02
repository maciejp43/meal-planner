#!/usr/bin/env python3
"""Explicit seed/backup/pull for the hosted planner. Never print credentials."""
import argparse
import json
import os
from pathlib import Path
import shlex
import cloud_store


def load_env(path):
    for line in Path(path).read_text().splitlines():
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        tokens = shlex.split(line, comments=True)
        if len(tokens) == 1:
            name, sep, value = tokens[0].partition('=')
            if sep and name == 'DATABASE_URL':
                os.environ[name] = value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['seed', 'backup', 'pull'])
    parser.add_argument('--env-file', default='.env.production.local')
    parser.add_argument('--out', type=Path)
    args = parser.parse_args()
    load_env(args.env_file)
    if args.action == 'seed':
        print('Initialized hosted data.' if cloud_store.seed() else 'Hosted data already exists; nothing overwritten.')
        return
    with cloud_store.transaction() as documents:
        snapshot = json.dumps(documents, ensure_ascii=False, indent=2) + '\n'
    if args.action == 'backup':
        if args.out is None:
            parser.error('backup requires --out')
        args.out.write_text(snapshot)
        print('Backup saved:', args.out)
    else:
        import pantry_ops
        for name, value in json.loads(snapshot).items():
            target = (cloud_store.ROOT / 'data' / name).resolve()
            if not target.is_relative_to(cloud_store.ROOT / 'data'):
                raise ValueError('Invalid document path')
            pantry_ops.write_json(target, value)
        print('Local JSON files updated from hosted data.')


if __name__ == '__main__':
    main()
